"""Unit tests for unified budget-cycle math (Decision #1).

Covers calendar mode, income_day mode, February non-leap (2026) and leap (2028),
months shorter than income_day (e.g. income_day=31 in Apr/Feb), Dec->Jan rollover,
and ensuring days_remaining_incl_today is never zero.
"""

from __future__ import annotations

from datetime import date

import pytest
from app.core.time import clamp_day_to_month, get_budget_cycle, today_ist


def test_calendar_mode_mid_month() -> None:
    cycle = get_budget_cycle(date(2026, 12, 23), income_day=25, mode="calendar")
    assert cycle.start == date(2026, 12, 1)
    assert cycle.end == date(2026, 12, 31)
    assert cycle.total_days == 31
    assert cycle.days_elapsed == 22
    assert cycle.days_remaining_incl_today == 9
    assert cycle.cycle_key == "2026-12"


def test_calendar_mode_last_day_never_zero_remaining() -> None:
    cycle = get_budget_cycle(date(2026, 12, 31), mode="calendar")
    assert cycle.days_remaining_incl_today == 1
    assert cycle.days_elapsed == 30


def test_calendar_mode_feb_non_leap_and_leap() -> None:
    non_leap = get_budget_cycle(date(2026, 2, 10), mode="calendar")
    assert non_leap.end == date(2026, 2, 28)
    assert non_leap.total_days == 28

    leap = get_budget_cycle(date(2028, 2, 10), mode="calendar")
    assert leap.end == date(2028, 2, 29)
    assert leap.total_days == 29


def test_income_day_mode_standard_25th_before_and_after_anchor() -> None:
    before = get_budget_cycle(date(2026, 12, 20), income_day=25, mode="income_day")
    assert before.start == date(2026, 11, 25)
    assert before.end == date(2026, 12, 24)
    assert before.total_days == 30
    assert before.days_remaining_incl_today == 5

    on_anchor = get_budget_cycle(date(2026, 12, 25), income_day=25, mode="income_day")
    assert on_anchor.start == date(2026, 12, 25)
    assert on_anchor.end == date(2027, 1, 24)
    assert on_anchor.total_days == 31
    assert on_anchor.days_elapsed == 0
    assert on_anchor.days_remaining_incl_today == 31


def test_income_day_mode_clamps_31_in_feb_non_leap_and_apr() -> None:
    # 2026 is not a leap year: Feb anchor clamps to Feb 28, Mar anchor is Mar 31.
    in_feb = get_budget_cycle(date(2026, 2, 15), income_day=31, mode="income_day")
    assert in_feb.start == date(2026, 1, 31)
    assert in_feb.end == date(2026, 2, 27)

    on_clamped_feb = get_budget_cycle(date(2026, 2, 28), income_day=31, mode="income_day")
    assert on_clamped_feb.start == date(2026, 2, 28)
    assert on_clamped_feb.end == date(2026, 3, 30)

    # April has 30 days: income_day=31 clamps to Apr 30.
    on_clamped_apr = get_budget_cycle(date(2026, 4, 30), income_day=31, mode="income_day")
    assert on_clamped_apr.start == date(2026, 4, 30)
    assert on_clamped_apr.end == date(2026, 5, 30)


def test_income_day_mode_clamps_31_in_feb_leap_year() -> None:
    on_leap_anchor = get_budget_cycle(date(2028, 2, 29), income_day=31, mode="income_day")
    assert on_leap_anchor.start == date(2028, 2, 29)
    assert on_leap_anchor.end == date(2028, 3, 30)
    assert clamp_day_to_month(2028, 2, 31) == date(2028, 2, 29)


def test_income_day_1_matches_calendar_month() -> None:
    cal = get_budget_cycle(date(2026, 6, 15), income_day=1, mode="calendar")
    inc = get_budget_cycle(date(2026, 6, 15), income_day=1, mode="income_day")
    assert cal.start == inc.start
    assert cal.end == inc.end


def test_invalid_income_day_rejected() -> None:
    with pytest.raises(ValueError):
        get_budget_cycle(date(2026, 6, 15), income_day=0, mode="income_day")
    with pytest.raises(ValueError):
        get_budget_cycle(date(2026, 6, 15), income_day=32, mode="income_day")


def test_today_ist_returns_date() -> None:
    assert isinstance(today_ist(), date)
