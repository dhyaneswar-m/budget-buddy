"""Privacy masking, merchant normalization, and category/direction semantics.

Privacy rule (Spec §8): mask bank account numbers, card numbers, OTPs, CVVs,
and PINs *before* returning SMS previews or storing merchant/note strings in DB.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Matches 13–19 digit card numbers with optional spaces or hyphens.
_CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
# Matches account patterns like "A/c XX1234", "Ac No: 123456789012", "account 987654321".
_ACCT_LABEL_RE = re.compile(
    r"(?i)\b(a/?c(?:\s*no\.?)?|acct\.?|account(?:\s*no\.?)?)\s*[:#-]?\s*([x*\d-]{4,20})"
)
# Matches OTP/PIN/CVV numeric codes nearby sensitive keywords (generous window for bank wording).
_SECRET_CODE_RE = re.compile(
    r"(?i)\b(otp|one[- ]time[- ]password|cvv|cvc|mpin|pin|verification\s+code|passcode)\b"
    r"([^0-9\n]{0,60})(\d{3,8})"
)
# Matches long standalone numeric runs (likely bank/account/card numbers), excluding
# short dates/years or 12-digit UTR only when explicitly tagged by the parser first.
_LONG_DIGITS_RE = re.compile(r"\b\d{9,18}\b")

# Detects messages that are strictly OTP / auth / security codes and MUST NOT become transactions.
_OTP_MESSAGE_RE = re.compile(
    r"(?i)\b("
    r"otp|one[- ]time[- ]password|verification\s+code|security\s+code|"
    r"login\s+code|mpin|atm\s+pin|tpin|upi\s+pin|cvv|do\s+not\s+share\s+(?:this|your)|"
    r"password\s+reset|secret\s+code"
    r")\b"
)

_NON_WORD_RE = re.compile(r"[^a-z0-9@._/\s-]+")
_MULTI_SPACE_RE = re.compile(r"\s+")
_DIGIT_RUN_RE = re.compile(r"\d{4,}")


@dataclass(frozen=True, slots=True)
class MaskResult:
    masked_text: str
    redaction_count: int
    contained_secret_code: bool


def mask_sensitive_text(raw: str, *, preserve_ref_tokens: bool = True) -> MaskResult:
    """Redact card numbers, account numbers, and OTP/PIN/CVV codes from user text.

    Note: when `preserve_ref_tokens=True` for SMS parsing, explicit UTR/Ref tags
    should be extracted *before* calling this for storage, or passed already masked.
    """
    redactions = 0
    text = raw

    def _mask_secret(match: re.Match[str]) -> str:
        nonlocal redactions
        redactions += 1
        return f"{match.group(1)}{match.group(2)}[REDACTED]"

    text, secret_hits = _SECRET_CODE_RE.subn(_mask_secret, text)

    def _mask_acct(match: re.Match[str]) -> str:
        nonlocal redactions
        redactions += 1
        token = match.group(2)
        tail = token[-4:] if len(token) >= 4 else "XXXX"
        # Preserve only last 4 characters when masked (standard bank SMS UX)
        # or fully hide if user pasted an unmasked full account number.
        if token.lower().startswith(("x", "*")) and len(token) <= 8:
            return f"{match.group(1)} ****{tail.lstrip('xX*') or 'XXXX'}"
        return f"{match.group(1)} ****XXXX"

    text = _ACCT_LABEL_RE.sub(_mask_acct, text)

    def _mask_card(match: re.Match[str]) -> str:
        digits_only = re.sub(r"\D", "", match.group(0))
        if 13 <= len(digits_only) <= 19:
            nonlocal redactions
            redactions += 1
            return "****-****-****-XXXX"
        return match.group(0)

    text = _CARD_RE.sub(_mask_card, text)

    if not preserve_ref_tokens:

        def _mask_long(match: re.Match[str]) -> str:
            nonlocal redactions
            redactions += 1
            return "****XXXX"

        text = _LONG_DIGITS_RE.sub(_mask_long, text)

    return MaskResult(
        masked_text=text.strip(),
        redaction_count=redactions,
        contained_secret_code=secret_hits > 0,
    )


def is_otp_or_security_message(text: str) -> bool:
    """Return True if a pasted SMS looks like an OTP, PIN, CVV, or login code."""
    return bool(_OTP_MESSAGE_RE.search(text))


def normalize_merchant(raw: str) -> str:
    """Normalize messy merchant/UPI strings into a stable matching key.

    Examples:
    - "Chai Point" -> "chai point"
    - "  Chai  Point! " -> "chai point"
    - "UPI-SWIGGY-8842@ybl" -> "upi-swiggy-<num>@ybl"
    """
    cleaned = mask_sensitive_text(raw, preserve_ref_tokens=False).masked_text.lower()
    cleaned = _NON_WORD_RE.sub(" ", cleaned)
    cleaned = _DIGIT_RUN_RE.sub("<num>", cleaned)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip(" -/_.")
    if not cleaned:
        return "unknown"
    return cleaned[:120]


def derive_tx_kind(category_type: str, direction: str) -> str:
    """Derive exact accounting semantics from category type + debit/credit direction.

    Spec §3.3 rules:
    - Transfers between own accounts -> 'transfer' (NOT spending, NOT income)
    - Money moved to investments/savings -> 'savings' (NOT spending, NOT income)
    - Credit into an expense category -> 'refund' (reduces spending, NOT income)
    - Debit into an expense category -> 'expense'
    - Income category -> 'income'
    """
    if category_type == "transfer":
        return "transfer"
    if category_type == "savings":
        return "savings"
    if category_type == "income":
        return "income"
    if direction == "credit":
        return "refund"
    return "expense"
