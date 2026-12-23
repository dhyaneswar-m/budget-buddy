"""Deduplication engine (UTR+direction+amount & occurrence-indexed matching).

Simple mental model (explained in plain language for users & evaluators):
1. If a transaction has a bank reference number (UTR/RRN), we compare
   (reference, direction, amount_paise) together — NOT reference alone!
   Why? A debit and its refund/reversal (or partial refund) often share the
   exact same UTR/RRN. With the composite key, BOTH are saved, while re-importing
   the exact same debit (or exact same refund) is skipped as a duplicate.
2. When there is NO bank reference number, we group payments that share the same
   (date, amount, debit/credit direction, normalized merchant) and count them
   1, 2, 3... inside the file:
   - File has TWO ₹50 Chai Point payments on 2026-12-01, DB has 0:
     1st (1 > 0) -> NEW, 2nd (2 > 0) -> NEW. Both genuine coffees are kept!
   - User re-imports that exact same CSV, DB now has 2:
     1st (1 <= 2) -> SUSPECTED DUPLICATE, 2nd (2 <= 2) -> SUSPECTED DUPLICATE.
     Nothing new is added!
   - Later file has THREE ₹50 coffees (2 old + 1 new), DB has 2:
     1st (1 <= 2) -> dup, 2nd (2 <= 2) -> dup, 3rd (3 > 2) -> NEW!
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date
from typing import Literal

DedupStatus = Literal["new", "suspected_duplicate", "exact_duplicate"]
DedupKey = tuple[date, int, str, str]  # (tx_date, amount_paise, direction, merchant_normalized)
RefKey = tuple[str, str, int]  # (bank_ref, direction, amount_paise)


@dataclass(frozen=True, slots=True)
class DedupCandidate:
    row_index: int
    tx_date: date
    amount_paise: int
    direction: str
    merchant_normalized: str
    bank_ref: str | None


@dataclass(frozen=True, slots=True)
class DedupDecision:
    row_index: int
    status: DedupStatus
    occurrence_index: int
    reason: str


def clean_bank_ref(raw: str | None) -> str | None:
    """Normalize UTR/RRN string for reliable exact duplicate matching."""
    if raw is None:
        return None
    cleaned = raw.strip().upper()
    return cleaned[:80] if cleaned else None


def make_ref_key(bank_ref: str, direction: str, amount_paise: int) -> RefKey:
    return (bank_ref, direction, amount_paise)


def make_dedup_key(
    *,
    tx_date: date,
    amount_paise: int,
    direction: str,
    merchant_normalized: str,
) -> DedupKey:
    return (tx_date, amount_paise, direction, merchant_normalized)


def classify_batch_duplicates(
    candidates: list[DedupCandidate],
    *,
    existing_ref_keys: set[RefKey],
    existing_counts: dict[DedupKey, int],
) -> list[DedupDecision]:
    """Classify each candidate row in order against DB state and earlier rows in batch."""
    seen_ref_keys: set[RefKey] = set(existing_ref_keys)
    batch_counts: Counter[DedupKey] = Counter()
    decisions: list[DedupDecision] = []

    for item in candidates:
        ref = clean_bank_ref(item.bank_ref)
        if ref is not None:
            ref_key = make_ref_key(ref, item.direction, item.amount_paise)
            if ref_key in seen_ref_keys:
                source = "database" if ref_key in existing_ref_keys else "same file"
                decisions.append(
                    DedupDecision(
                        row_index=item.row_index,
                        status="exact_duplicate",
                        occurrence_index=1,
                        reason=(
                            f"Bank reference {ref} with same {item.direction} direction "
                            f"and amount already exists in {source}."
                        ),
                    )
                )
                continue
            seen_ref_keys.add(ref_key)
            # Even with a ref, track key count so a later ref-less CSV sees it accurately.
            key = make_dedup_key(
                tx_date=item.tx_date,
                amount_paise=item.amount_paise,
                direction=item.direction,
                merchant_normalized=item.merchant_normalized,
            )
            batch_counts[key] += 1
            occ = existing_counts.get(key, 0) + batch_counts[key]
            decisions.append(
                DedupDecision(
                    row_index=item.row_index,
                    status="new",
                    occurrence_index=occ,
                    reason="New unique (bank reference, direction, amount).",
                )
            )
            continue

        key = make_dedup_key(
            tx_date=item.tx_date,
            amount_paise=item.amount_paise,
            direction=item.direction,
            merchant_normalized=item.merchant_normalized,
        )
        batch_counts[key] += 1
        batch_occ = batch_counts[key]
        already_in_db = existing_counts.get(key, 0)

        if batch_occ <= already_in_db:
            decisions.append(
                DedupDecision(
                    row_index=item.row_index,
                    status="suspected_duplicate",
                    occurrence_index=batch_occ,
                    reason=(
                        f"Matches existing payment #{batch_occ} of {already_in_db} "
                        f"on {item.tx_date.isoformat()} (same amount, type, and merchant)."
                    ),
                )
            )
        else:
            decisions.append(
                DedupDecision(
                    row_index=item.row_index,
                    status="new",
                    occurrence_index=batch_occ,
                    reason="No matching occurrence found in your history.",
                )
            )

    return decisions
