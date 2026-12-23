"""Unit tests for Phase 5 math invariants (recurring dedup, forecast, MAD anomalies, what-if)."""

from __future__ import annotations

from datetime import date

from app.core.time import get_budget_cycle
from app.models.entities import Category, RecurringPayment, Transaction
from app.schemas.phase5 import ForecastBacktestSummary
from app.services.anomaly_service import detect_anomalies_pure
from app.services.forecast_service import _bills_known_as_of, compute_forecast_pure
from app.services.recurring_service import evaluate_recurring_due_for_cycle


def _make_rec(
    *,
    rec_id: str = "rec-1",
    merchant: str = "netflix india",
    amount_paise: int = 64_900,
    cadence: str = "monthly",
    last_paid: date,
    next_due: date,
) -> RecurringPayment:
    return RecurringPayment(
        id=rec_id,
        user_id="u1",
        merchant_display="NETFLIX INDIA",
        merchant_normalized=merchant,
        expected_amount_paise=amount_paise,
        amount_tolerance_pct=0.10,
        cadence=cadence,
        interval_days=30,
        last_paid_date=last_paid,
        next_expected_date=next_due,
        annual_cost_paise=amount_paise * 12,
        status="confirmed",
        evidence_json={"occurrence_count": 4, "dates": []},
    )


def _make_tx(
    tx_id: str,
    tx_date: date,
    amount_paise: int,
    merchant_norm: str = "netflix india",
    cat_id: str = "cat-food",
    tx_kind: str = "expense",
) -> Transaction:
    return Transaction(
        id=tx_id,
        user_id="u1",
        account_id="a1",
        category_id=cat_id,
        tx_date=tx_date,
        amount_paise=amount_paise,
        direction="debit",
        tx_kind=tx_kind,
        merchant_raw=merchant_norm.upper(),
        merchant_normalized=merchant_norm,
        source="manual",
        categorization_source="user_manual",
        needs_review=False,
    )


def test_recurring_paid_early_or_on_time_is_zero_still_due() -> None:
    cycle = get_budget_cycle(date(2026, 12, 15), mode="calendar")
    # Case A: due Dec 25, NOT paid yet -> counted once.
    rec_unpaid = _make_rec(
        rec_id="r-unpaid",
        merchant="act fibernet",
        amount_paise=79_900,
        last_paid=date(2026, 11, 25),
        next_due=date(2026, 12, 25),
    )
    # Case B: due Dec 25, paid EARLY on Dec 10 -> ₹0 still due!
    rec_paid_early = _make_rec(
        rec_id="r-early",
        merchant="netflix india",
        amount_paise=64_900,
        last_paid=date(2026, 11, 25),
        next_due=date(2026, 12, 25),
    )
    # Case C: already advanced last_paid_date inside cycle (Dec 2) -> ₹0 still due!
    rec_paid_on_time = _make_rec(
        rec_id="r-ontime",
        merchant="house rent owner",
        amount_paise=12_00_000,
        last_paid=date(2026, 12, 2),
        next_due=date(2027, 1, 2),
    )
    # Case D: yearly bill due next year -> ₹0 still due!
    rec_next_year = _make_rec(
        rec_id="r-yr",
        merchant="amazon prime",
        amount_paise=1_499_00,
        cadence="yearly",
        last_paid=date(2026, 2, 10),
        next_due=date(2027, 2, 10),
    )

    debits = [_make_tx("t1", date(2026, 12, 10), 64_900, "netflix india")]
    statuses, total_due = evaluate_recurring_due_for_cycle(
        [rec_unpaid, rec_paid_early, rec_paid_on_time, rec_next_year], debits, cycle
    )
    by_id = {s.recurring.id: s for s in statuses}
    assert by_id["r-unpaid"].still_due_paise == 79_900
    assert by_id["r-unpaid"].already_paid_this_cycle is False
    assert by_id["r-early"].still_due_paise == 0
    assert by_id["r-early"].already_paid_this_cycle is True
    assert by_id["r-ontime"].still_due_paise == 0
    assert by_id["r-ontime"].already_paid_this_cycle is True
    assert by_id["r-yr"].still_due_paise == 0
    assert total_due == 79_900


def test_forecast_additive_sum_and_rough_estimate_flag() -> None:
    cycle = get_budget_cycle(date(2026, 12, 10), mode="calendar")
    cat_food = Category(
        id="cat-food",
        user_id="u1",
        slug="food_dining",
        name="Food & Dining",
        category_type="expense",
        color_hex="#EA580C",
    )
    empty_bt = ForecastBacktestSummary(
        evaluated_points=0,
        completed_cycles_used=0,
        model_mae_paise=None,
        baseline_mae_paise=None,
        model_mape_pct=None,
        baseline_mape_pct=None,
        baseline_name="Naive linear run-rate",
        baseline_wins=None,
        points=[],
    )
    fc = compute_forecast_pure(
        cycle=cycle,
        as_of=date(2026, 12, 10),
        spent_so_far_paise=5_000_00,
        recurring_still_due_paise=1_000_00,
        this_cycle_var_by_cat={"cat-food": 3_000_00},
        prior_90d_var_by_cat={},
        prior_90d_span_days=0,
        cats_by_id={"cat-food": cat_food},
        budget_limit_paise=20_000_00,
        excluded_one_offs=[],
        excluded_recurring_merchants=["NETFLIX"],
        backtest=empty_bt,
    )
    # 10 days elapsed incl. today, 21 days remaining after Dec 10; rate = ₹300/day -> ₹6,300
    assert fc.days_elapsed_incl_today == 10
    assert fc.days_remaining_after_today == 21
    assert fc.daily_variable_rate_paise == 30_000
    assert fc.projected_variable_remaining_paise == 630_000
    assert fc.forecast_paise == 500_000 + 100_000 + 630_000
    assert fc.is_rough_estimate is True
    assert fc.explanation["confidence"] == "low"
    assert "rough estimate" in fc.explanation["headline"].lower()

    comp_sum = sum(c["value"] for c in fc.explanation["components"])
    assert abs(comp_sum - fc.explanation["total_value"]) < 0.01

    # Same function handles -30% What-If cut cleanly!
    fc_cut = compute_forecast_pure(
        cycle=cycle,
        as_of=date(2026, 12, 10),
        spent_so_far_paise=5_000_00,
        recurring_still_due_paise=1_000_00,
        this_cycle_var_by_cat={"cat-food": 3_000_00},
        prior_90d_var_by_cat={},
        prior_90d_span_days=0,
        cats_by_id={"cat-food": cat_food},
        budget_limit_paise=20_000_00,
        excluded_one_offs=[],
        excluded_recurring_merchants=["NETFLIX"],
        backtest=empty_bt,
        category_pct_changes={"food_dining": -30.0},
    )
    assert fc_cut.daily_variable_rate_paise == 21_000  # ₹210/day
    assert fc_cut.forecast_paise == 500_000 + 100_000 + 21_000 * 21


def test_mad_anomaly_normal_and_zero_mad_fallback_and_low_history() -> None:
    cats = {"cat-food": ("Food & Dining", "#EA580C"), "cat-rare": ("Education", "#0D9488")}
    # Normal varied history around ₹600 + ₹2,400 spike (4.0x).
    peers = [
        _make_tx(f"p{i}", date(2026, 11, i + 1), amt)
        for i, amt in enumerate([55_000, 60_000, 60_000, 65_000, 58_000, 62_000])
    ]
    spike = _make_tx("spike-1", date(2026, 12, 5), 240_000)
    # Zero-MAD history (all identical ₹500) + ₹2,000 spike.
    zero_mad_peers = [
        _make_tx(f"z{i}", date(2026, 11, i + 1), 50_000, cat_id="cat-zero") for i in range(5)
    ]
    zero_mad_spike = _make_tx("z-spike", date(2026, 12, 6), 200_000, cat_id="cat-zero")
    # Too little history (< 4 rows).
    rare_tx = _make_tx("r1", date(2026, 12, 7), 500_000, cat_id="cat-rare")

    cats["cat-zero"] = ("Shopping", "#DB2777")
    res = detect_anomalies_pure(
        cycle_txs=[spike, zero_mad_spike, rare_tx],
        history_txs=[*peers, spike, *zero_mad_peers, zero_mad_spike, rare_tx],
        cats_by_id=cats,
    )
    by_id = {it.transaction_id: it for it in res.items}
    assert "spike-1" in by_id
    assert by_id["spike-1"].ratio_to_typical == 4.0
    assert by_id["spike-1"].used_fallback is False
    assert (
        abs(
            sum(c["value"] for c in by_id["spike-1"].explanation["components"])
            - by_id["spike-1"].explanation["total_value"]
        )
        < 0.01
    )
    assert "z-spike" in by_id
    assert by_id["z-spike"].used_fallback is True
    assert "Education" in res.skipped_low_history_categories


def test_backtest_bills_known_as_of_prevents_lookahead_leakage() -> None:
    rec = _make_rec(
        rec_id="r-rent",
        merchant="house rent owner",
        amount_paise=15_000_00,  # Future median must NOT leak into earlier snapshots!
        last_paid=date(2026, 12, 2),
        next_due=date(2027, 1, 2),
    )
    # Only 2 payments observed so far -> NOT yet detectable at snapshot.
    two_obs = [
        _make_tx("t1", date(2026, 7, 2), 12_000_00, "house rent owner", cat_id="cat-rent"),
        _make_tx("t2", date(2026, 8, 2), 12_000_00, "house rent owner", cat_id="cat-rent"),
    ]
    assert _bills_known_as_of([rec], two_obs) == []

    # 3 payments observed -> detectable, and uses past median (₹12,000), NOT future ₹15,000!
    three_obs = [
        *two_obs,
        _make_tx("t3", date(2026, 9, 2), 12_000_00, "house rent owner", cat_id="cat-rent"),
    ]
    known = _bills_known_as_of([rec], three_obs)
    assert len(known) == 1
    assert known[0].expected_amount_paise == 12_000_00
    assert known[0].last_paid_date == date(2026, 9, 2)
