"""Merchant text normalizer shared by training, inference, and span highlighting.

v0.4.0 improvement (motivated by v0.3.0's exposed @paytm shortcut bias):
Strips UPI handles (`@paytm`, `@ybl`, `@okaxis`), payment rail/wrapper words
(`upi`, `imps`, `neft`, `rtgs`, `pos`, `ach`, `nach`, `ecs`, `txn`, `ref`,
`pay`, `payment`, `debited`, `credited`, `inr`, `rs`), city abbreviations, and
3+ digit noise numbers so the classifier learns from the MERCHANT & NOTE text
instead of which payment app or rail the user happened to use.
"""

from __future__ import annotations

import re

_MASK_TOKEN_RE = re.compile(r"\*{2,}[a-z0-9]*", re.IGNORECASE)
_UPI_HANDLE_RE = re.compile(r"@[a-z0-9._-]+", re.IGNORECASE)
_DIGIT_RUN_RE = re.compile(r"\d{3,}")
_PUNCT_RE = re.compile(r"[-_/|,.:;()]+")
_WRAPPER_WORDS_RE = re.compile(
    r"\b(?:upi|imps|neft|rtgs|pos|ach|nach|ecs|txn|ref|utr|rrn|pay|payment|"
    r"debited|credited|debit|credit|cr|dr|inr|rs|to|from|at|via|"
    r"blr|mum|del|hyd|chn|pun|kol|ahm|bengaluru|mumbai|delhi|hyderabad|chennai|pune)\b"
)
_MULTI_SPACE_RE = re.compile(r"\s+")

# Legacy v0.3.0 normalizer kept strictly for apples-to-apples benchmark comparison.
_LEGACY_DIGIT_RE = re.compile(r"\d{4,}")


def normalize_for_ml(raw_text: str) -> str:
    """Clean a merchant/note string by stripping UPI handles, wrappers, and noise digits."""
    text = raw_text.lower()
    text = _MASK_TOKEN_RE.sub(" ", text)
    text = _UPI_HANDLE_RE.sub(" ", text)
    text = _PUNCT_RE.sub(" ", text)
    text = _DIGIT_RUN_RE.sub(" ", text)
    text = _WRAPPER_WORDS_RE.sub(" ", text)
    text = _MULTI_SPACE_RE.sub(" ", text).strip()
    return text or "unknown"


def normalize_legacy_v030(raw_text: str) -> str:
    """Exact v0.3.0 normalizer used only to re-score old v0.3.0 artifacts fairly."""
    text = raw_text.lower()
    text = _MASK_TOKEN_RE.sub(" ", text)
    text = _LEGACY_DIGIT_RE.sub(" ", text)
    text = text.replace("_", " ")
    text = _MULTI_SPACE_RE.sub(" ", text).strip()
    return text or "unknown"


def find_ngram_span(text: str, ngram: str) -> tuple[int, int] | None:
    """Locate the readable character span of an n-gram inside normalized text."""
    token = ngram.strip()
    if not token:
        return None
    idx = text.find(token)
    if idx < 0:
        return None
    return (idx, idx + len(token))
