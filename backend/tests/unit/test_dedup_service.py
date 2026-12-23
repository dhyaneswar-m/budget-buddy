"""Unit tests for composite (UTR, direction, amount) and occurrence-count dedup."""

from __future__ import annotations

from datetime import date

from app.services.dedup_service import (
    DedupCandidate,
    classify_batch_duplicates,
    make_dedup_key,
    make_ref_key,
)


def test_two_genuine_identical_same_day_payments_are_both_kept() -> None:
    day = date(2026, 12, 3)
    candidates = [
        DedupCandidate(2, day, 5000, "debit", "chai point", None),
        DedupCandidate(3, day, 5000, "debit", "chai point", None),
    ]
    decisions = classify_batch_duplicates(candidates, existing_ref_keys=set(), existing_counts={})
    assert [d.status for d in decisions] == ["new", "new"]
    assert [d.occurrence_index for d in decisions] == [1, 2]


def test_reimport_identical_payments_flags_both_as_suspected_duplicate() -> None:
    day = date(2026, 12, 3)
    key = make_dedup_key(
        tx_date=day, amount_paise=5000, direction="debit", merchant_normalized="chai point"
    )
    candidates = [
        DedupCandidate(2, day, 5000, "debit", "chai point", None),
        DedupCandidate(3, day, 5000, "debit", "chai point", None),
        DedupCandidate(4, day, 5000, "debit", "chai point", None),  # 3rd genuine coffee!
    ]
    decisions = classify_batch_duplicates(
        candidates, existing_ref_keys=set(), existing_counts={key: 2}
    )
    assert [d.status for d in decisions] == [
        "suspected_duplicate",
        "suspected_duplicate",
        "new",
    ]


def test_bank_ref_dedup_catches_exact_tuple_and_allows_refund_or_partial_same_utr() -> None:
    day = date(2026, 12, 4)
    candidates = [
        # Exact match on (ref, debit, 38900) already in DB -> duplicate.
        DedupCandidate(2, day, 38900, "debit", "swiggy", "UTR_SHARED"),
        # Full refund/reversal sharing SAME UTR, opposite direction -> MUST BE KEPT!
        DedupCandidate(3, day, 38900, "credit", "swiggy refund", "UTR_SHARED"),
        # Partial refund sharing SAME UTR, opposite direction & different amount -> MUST BE KEPT!
        DedupCandidate(4, day, 15000, "credit", "swiggy partial refund", "UTR_SHARED"),
        # Re-appearance of the exact same full refund -> duplicate.
        DedupCandidate(5, day, 38900, "credit", "swiggy refund", "UTR_SHARED"),
    ]
    decisions = classify_batch_duplicates(
        candidates,
        existing_ref_keys={make_ref_key("UTR_SHARED", "debit", 38900)},
        existing_counts={},
    )
    assert [d.status for d in decisions] == [
        "exact_duplicate",
        "new",
        "new",
        "exact_duplicate",
    ]
