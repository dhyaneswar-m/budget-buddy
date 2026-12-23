"""Merchant text normalizer shared by training, inference, and span highlighting.

Why normalize before TF-IDF?
Raw UPI strings contain random numbers/reference IDs like `UPI-SWIGGY-8842@ybl`.
Collapsing 4+ digit runs to `<num>` stops the model from memorizing random digits
and keeps explanations readable.
"""

from __future__ import annotations

import re

_DIGIT_RUN_RE = re.compile(r"\d{4,}")
_MULTI_SPACE_RE = re.compile(r"\s+")
_MASK_TOKEN_RE = re.compile(r"\*{2,}[a-z0-9]*", re.IGNORECASE)


def normalize_for_ml(raw_text: str) -> str:
    """Clean a merchant/narration string into lowercase text for char n-gram TF-IDF."""
    text = raw_text.lower()
    text = _MASK_TOKEN_RE.sub(" ", text)
    text = _DIGIT_RUN_RE.sub(" ", text)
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
