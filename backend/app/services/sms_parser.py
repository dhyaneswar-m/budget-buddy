"""Bank & UPI SMS parser with strict OTP/unrelated rejection and PII masking.

Rule: NEVER save unconfirmed SMS parses automatically. This module is pure
(zero DB or HTTP imports) and always masks account/card numbers and OTPs before
returning preview text to the caller.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

from app.core.money import parse_rupees_to_paise
from app.core.text_masking import (
    is_otp_or_security_message,
    mask_sensitive_text,
    normalize_merchant,
)
from app.core.time import today_ist

SmsParseStatus = Literal["parsed", "ignored_otp", "ignored_unrelated", "parse_error"]

_AMOUNT_RE = re.compile(
    r"(?i)(?:rs\.?|inr|₹)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)"
    r"|([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*(?:inr|rs\.?)"
)

_REF_RE = re.compile(
    r"(?i)(?:upi\s*ref(?:\s*no\.?)?|utr(?:\s*no\.?)?|rrn|ref(?:\s*no\.?)?|txn\s*id)"
    r"\s*[:#-]?\s*([A-Za-z0-9]{6,32})"
)

_REFUND_WORDS_RE = re.compile(r"(?i)\b(refund(?:ed)?|reversal|reversed|cashback|chargeback)\b")
_DEBIT_WORDS_RE = re.compile(
    r"(?i)\b(debited|spent|paid|sent|withdrawn|purchase(?:d)?|auto[- ]?debit(?:ed)?|txn\s+of)\b"
)
_CREDIT_WORDS_RE = re.compile(r"(?i)\b(credited|received|deposited|salary)\b")
_BALANCE_ONLY_RE = re.compile(
    r"(?i)\b(avl\.?\s*bal|available\s+balance|clear\s+balance|closing\s+balance|balance\s+is)\b"
)

# Date formats commonly used by Indian banks & UPI apps.
_DATE_PATTERNS: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (re.compile(r"\b(\d{4}-\d{2}-\d{2})\b"), ("%Y-%m-%d",)),
    (
        re.compile(r"\b(\d{1,2}[-/](?:[A-Za-z]{3})[-/]\d{2,4})\b"),
        ("%d-%b-%Y", "%d-%b-%y", "%d/%b/%Y", "%d/%b/%y"),
    ),
    (
        re.compile(r"\b(\d{1,2}\s+[A-Za-z]{3}\s+\d{2,4})\b"),
        ("%d %b %Y", "%d %b %y"),
    ),
    (
        re.compile(r"\b(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})\b"),
        ("%d-%m-%Y", "%d/%m/%Y", "%d-%m-%y", "%d/%m/%y"),
    ),
)

_MERCHANT_PATTERNS: tuple[re.Pattern[str], ...] = (
    # e.g., "VPA swiggy@ybl", "to VPA zomato@okaxis"
    re.compile(r"(?i)\b(?:to\s+)?vpa\s+([A-Za-z0-9._-]+@[A-Za-z0-9._-]+)"),
    # e.g., "Info: UPI/SWIGGY/..." or "Info- Swiggy Order"
    re.compile(
        r"(?i)\binfo\s*[:/-]\s*([A-Za-z0-9@._&\s-]{2,45}?)(?=\s*(?:\.|,|;|\bon\b|\bref\b|$))"
    ),
    # e.g., "at DMART BLR on 12-12-26", "to Swiggy on 20/12", "from Acme Corp."
    re.compile(
        r"(?i)\b(?:to|at|towards|for|from|by)\s+"
        r"([A-Za-z][A-Za-z0-9@._&'\s-]{1,45}?)"
        r"(?=\s*(?:\bon\b|\bref\b|\bupi\b|\bavl\b|\bbal\b|\bnot\s+you\b|\bvia\b|\.|,|;|\(|$))"
    ),
)

_STOP_MERCHANTS = {"a/c", "ac", "acct", "account", "your", "rs", "inr", "bank", "upi"}


@dataclass(frozen=True, slots=True)
class ParsedSmsItem:
    index: int
    status: SmsParseStatus
    reason: str
    masked_text: str
    redaction_count: int
    tx_date: date | None = None
    date_assumed: bool = False
    amount_paise: int | None = None
    direction: Literal["debit", "credit"] | None = None
    is_refund: bool = False
    merchant_raw: str | None = None
    merchant_normalized: str | None = None
    bank_ref: str | None = None
    warnings: list[str] = field(default_factory=list)


def split_sms_messages(raw_blob: str) -> list[str]:
    """Split pasted text into individual SMS messages (blank-line separated)."""
    normalized = raw_blob.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return []
    blocks = re.split(r"\n\s*\n+", normalized)
    return [block.strip() for block in blocks if block.strip()]


def _extract_date(text: str) -> tuple[date | None, bool]:
    for pattern, formats in _DATE_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        candidate = match.group(1)
        for fmt in formats:
            try:
                parsed = datetime.strptime(candidate, fmt).date()
                # Guard against wildly invalid years in typos.
                if 2000 <= parsed.year <= 2100:
                    return parsed, False
            except ValueError:
                continue
    return today_ist(), True


def _extract_merchant(text: str, *, is_refund: bool, direction: str) -> tuple[str, bool]:
    for pattern in _MERCHANT_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        candidate = re.sub(r"\s+", " ", match.group(1)).strip(" -:,.;")
        first_word = candidate.lower().split()[0] if candidate else ""
        if (
            len(candidate) >= 2
            and first_word not in _STOP_MERCHANTS
            and not candidate.lower().startswith("****")
        ):
            return candidate[:120], False

    if is_refund:
        return "Refund", True
    return ("Credit Received" if direction == "credit" else "Unknown Merchant"), True


def parse_single_sms(index: int, raw_text: str) -> ParsedSmsItem:
    """Parse one SMS message safely without saving anything."""
    # Extract UTR/Ref BEFORE masking long digits so the ref stays usable for dedup.
    ref_match = _REF_RE.search(raw_text)
    bank_ref = ref_match.group(1).upper() if ref_match else None

    masked = mask_sensitive_text(raw_text, preserve_ref_tokens=True)

    # Guard 1: OTP / PIN / CVV / login code messages must NEVER become transactions.
    if is_otp_or_security_message(raw_text):
        return ParsedSmsItem(
            index=index,
            status="ignored_otp",
            reason="Ignored: looks like an OTP, PIN, CVV, or security code message.",
            masked_text=masked.masked_text,
            redaction_count=masked.redaction_count,
        )

    is_refund = bool(_REFUND_WORDS_RE.search(raw_text))
    has_debit = bool(_DEBIT_WORDS_RE.search(raw_text))
    has_credit = bool(_CREDIT_WORDS_RE.search(raw_text))

    # Guard 2: Unrelated promo, delivery, or balance-only messages must NOT become transactions.
    if not (is_refund or has_debit or has_credit):
        reason = (
            "Ignored: balance alert only (no debit, credit, or refund detected)."
            if _BALANCE_ONLY_RE.search(raw_text)
            else "Ignored: no bank debit, credit, or refund keywords detected."
        )
        return ParsedSmsItem(
            index=index,
            status="ignored_unrelated",
            reason=reason,
            masked_text=masked.masked_text,
            redaction_count=masked.redaction_count,
        )

    # Guard 3: Must contain a valid positive INR amount.
    amt_match = _AMOUNT_RE.search(raw_text)
    if not amt_match:
        return ParsedSmsItem(
            index=index,
            status="ignored_unrelated",
            reason="Ignored: no INR amount found in this message.",
            masked_text=masked.masked_text,
            redaction_count=masked.redaction_count,
        )

    amount_token = amt_match.group(1) or amt_match.group(2)
    try:
        amount_paise = parse_rupees_to_paise(amount_token)
    except ValueError:
        return ParsedSmsItem(
            index=index,
            status="parse_error",
            reason="Could not read a valid amount from this message.",
            masked_text=masked.masked_text,
            redaction_count=masked.redaction_count,
        )
    if amount_paise <= 0:
        return ParsedSmsItem(
            index=index,
            status="ignored_unrelated",
            reason="Ignored: amount must be greater than ₹0.",
            masked_text=masked.masked_text,
            redaction_count=masked.redaction_count,
        )

    # Refunds and reversals always credit money back into the account.
    direction: Literal["debit", "credit"] = (
        "credit" if is_refund or (has_credit and not has_debit) else "debit"
    )

    tx_date, date_assumed = _extract_date(raw_text)
    merchant_raw, merchant_assumed = _extract_merchant(
        masked.masked_text, is_refund=is_refund, direction=direction
    )

    warnings: list[str] = []
    if date_assumed:
        warnings.append("No date found in SMS — defaulted to today (IST). Please verify.")
    if merchant_assumed:
        warnings.append("Could not detect merchant name clearly — please edit before saving.")
    if masked.redaction_count > 0:
        warnings.append("Account or card details were masked automatically for privacy.")

    return ParsedSmsItem(
        index=index,
        status="parsed",
        reason="Refund detected."
        if is_refund
        else f"{direction.capitalize()} transaction detected.",
        masked_text=masked.masked_text,
        redaction_count=masked.redaction_count,
        tx_date=tx_date,
        date_assumed=date_assumed,
        amount_paise=amount_paise,
        direction=direction,
        is_refund=is_refund,
        merchant_raw=merchant_raw,
        merchant_normalized=normalize_merchant(merchant_raw),
        bank_ref=bank_ref,
        warnings=warnings,
    )


def parse_sms_batch(raw_blob: str) -> list[ParsedSmsItem]:
    """Parse one or more pasted SMS blocks separated by blank lines."""
    messages = split_sms_messages(raw_blob)
    return [parse_single_sms(idx, msg) for idx, msg in enumerate(messages, start=1)]
