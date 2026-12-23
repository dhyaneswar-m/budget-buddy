"""Hand-calculated unit tests for Safe-to-Spend, Budgets, Goals, and both cycle modes."""

from __future__ import annotations

from datetime import date

from app.core.time import get_budget_cycle
from app.services.budget_service import compute_alert_level, compute_safe_to_spend


def test_safe_to_spend_calendar_mode_matches_hand_calculation() -> None:
    # Ref date: 2026-12-23 in calendar mode -> cycle 2026-12-01..2026-12-31
    # Days remaining including today (Dec 23..Dec 31) = 9 days.
    # Income ₹50,000 - Savings ₹10,000 - Spent ₹22,000 - Recurring ₹4,000 = ₹14,000
    # ₹14,000 ÷ 9 = ₹1,555.55... -> floor integer paise = 155555 (₹1,555.55)
    cycle = get_budget_cycle(date(2026, 12, 23), income_day=1, mode="calendar")
    assert cycle.days_remaining_incl_today == 9

    res = compute_safe_to_spend(
        monthly_income_paise=50_00_000,
        monthly_savings_target_paise=10_00_000,
        spent_so_far_paise=22_00_000,
        recurring_still_due_paise=4_00_000,
        saved_this_cycle_paise=6_00_000,
        income_received_this_cycle_paise=50_00_000,
        cycle=cycle,
    )
    assert res.status == "ok"
    assert res.available_paise == 14_00_000
    assert res.safe_today_paise == 14_00_000 // 9  # 155555 paise
    assert res.shortfall_paise == 0
    # Exact explanation sum check!
    comp_sum = sum(c["value"] for c in res.explanation["components"])
    assert abs(comp_sum - res.explanation["total_value"]) < 1e-6
    assert abs(res.explanation["total_value"] - 14000.0) < 1e-6


def test_safe_to_spend_income_day_cycle_feb_clamped() -> None:
    # 2026 is NOT a leap year: income_day=31 in Feb anchors 2026-01-31 -> 2026-02-27 (28 days).
    # On 2026-02-24 -> days remaining including today (24,25,26,27) = 4 days.
    # Income ₹30,000 - Savings ₹6,000 - Spent ₹18,000 - Recurring ₹2,000 = ₹4,000
    # ₹4,000 ÷ 4 = ₹1,000/day exactly!
    cycle = get_budget_cycle(date(2026, 2, 24), income_day=31, mode="income_day")
    assert cycle.start == date(2026, 1, 31)
    assert cycle.end == date(2026, 2, 27)
    assert cycle.days_remaining_incl_today == 4

    res = compute_safe_to_spend(
        monthly_income_paise=30_00_000,
        monthly_savings_target_paise=6_00_000,
        spent_so_far_paise=18_00_000,
        recurring_still_due_paise=2_00_000,
        saved_this_cycle_paise=0,
        income_received_this_cycle_paise=30_00_000,
        cycle=cycle,
    )
    assert res.status == "ok"
    assert res.available_paise == 4_00_000
    assert res.safe_today_paise == 1_00_000


def test_safe_to_spend_negative_shows_zero_and_exact_shortfall() -> None:
    # Income ₹40,000 - Savings ₹10,000 - Spent ₹32,000 - Recurring ₹3,500 = -₹5,500
    cycle = get_budget_cycle(date(2026, 12, 20), mode="calendar")
    res = compute_safe_to_spend(
        monthly_income_paise=40_00_000,
        monthly_savings_target_paise=10_00_000,
        spent_so_far_paise=32_00_000,
        recurring_still_due_paise=3_50_000,
        saved_this_cycle_paise=0,
        income_received_this_cycle_paise=40_00_000,
        cycle=cycle,
    )
    assert res.status == "shortfall"
    assert res.safe_today_paise == 0
    assert res.available_paise == -5_50_000
    assert res.shortfall_paise == 5_50_000
    assert "₹5,500" in res.explanation["headline"]
    # Explanation components still sum EXACTLY to -5500.0!
    comp_sum = sum(c["value"] for c in res.explanation["components"])
    assert abs(comp_sum - (-5500.0)) < 1e-6


def test_safe_to_spend_unset_income() -> None:
    cycle = get_budget_cycle(date(2026, 12, 10), mode="calendar")
    res = compute_safe_to_spend(
        monthly_income_paise=None,
        monthly_savings_target_paise=5_00_000,
        spent_so_far_paise=2_00_000,
        recurring_still_due_paise=0,
        saved_this_cycle_paise=0,
        income_received_this_cycle_paise=0,
        cycle=cycle,
    )
    assert res.status == "income_unset"
    assert res.safe_today_paise == 0


def test_budget_alert_thresholds_exact() -> None:
    assert compute_alert_level(7999, 10000) == "ok"
    assert compute_alert_level(8000, 10000) == "watch_80"
    assert compute_alert_level(9999, 10000) == "watch_80"
    assert compute_alert_level(10000, 10000) == "over_100"
    assert compute_alert_level(15000, 10000) == "over_100"
