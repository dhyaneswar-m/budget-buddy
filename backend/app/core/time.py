"""Timezone (Asia/Kolkata) and unified budget-cycle math.

Decision #1: Default budget cycle is calendar month (1st -> end of month).
Users can optionally switch to an `income_day` pay cycle (e.g., 25th -> 24th).
Safe-to-spend, budgets, and forecast ALL call `get_budget_cycle()` so every
screen agrees on the exact start/end dates and days remaining.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
BudgetCycleMode = Literal["calendar", "income_day"]


@dataclass(frozen=True, slots=True)
class BudgetCycle:
    """Immutable description of one active budget window in IST."""

    start: date
    end: date
    mode: BudgetCycleMode
    income_day: int
    total_days: int
    days_elapsed: int
    days_remaining_incl_today: int
    cycle_key: str  # YYYY-MM key anchored to the cycle's end month (for display & grouping)

    @property
    def label(self) -> str:
        if self.mode == "calendar":
            return self.start.strftime("%b %Y")
        return f"{self.start.strftime('%d %b')} – {self.end.strftime('%d %b %Y')}"


def now_utc() -> datetime:
    """Return timezone-aware UTC timestamp for DB storage."""
    return datetime.now(UTC)


def today_ist() -> date:
    """Return today's calendar date in Asia/Kolkata, never server UTC."""
    return datetime.now(IST).date()


def clamp_day_to_month(year: int, month: int, day: int) -> date:
    """Clamp e.g. income_day=31 to Feb 28 (non-leap), Feb 29 (leap), or Apr 30."""
    if not 1 <= day <= 31:
        raise ValueError("income_day must be between 1 and 31.")
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day, last_day))


def _shift_month(year: int, month: int, delta_months: int) -> tuple[int, int]:
    """Shift (year, month) by an integer number of months cleanly."""
    total = (year * 12 + (month - 1)) + delta_months
    new_year, zero_based_month = divmod(total, 12)
    return new_year, zero_based_month + 1


def get_budget_cycle(
    ref_date: date,
    *,
    income_day: int = 1,
    mode: BudgetCycleMode = "calendar",
) -> BudgetCycle:
    """Return the single authoritative budget cycle containing `ref_date`.

    Rules:
    - `mode == "calendar"` (default): 1st of `ref_date`'s month through its last day.
    - `mode == "income_day"`: starts on the clamped `income_day` on or before `ref_date`
      and ends the day before the next month's clamped `income_day`.
      If `income_day == 1`, both modes naturally match the calendar month.
    """
    if not 1 <= income_day <= 31:
        raise ValueError("income_day must be between 1 and 31.")

    if mode == "calendar" or income_day == 1:
        start = date(ref_date.year, ref_date.month, 1)
        last_day = calendar.monthrange(ref_date.year, ref_date.month)[1]
        end = date(ref_date.year, ref_date.month, last_day)
    else:
        this_month_anchor = clamp_day_to_month(ref_date.year, ref_date.month, income_day)
        if ref_date >= this_month_anchor:
            start = this_month_anchor
            next_y, next_m = _shift_month(ref_date.year, ref_date.month, 1)
            next_anchor = clamp_day_to_month(next_y, next_m, income_day)
            end = next_anchor - timedelta(days=1)
        else:
            prev_y, prev_m = _shift_month(ref_date.year, ref_date.month, -1)
            start = clamp_day_to_month(prev_y, prev_m, income_day)
            end = this_month_anchor - timedelta(days=1)

    total_days = (end - start).days + 1
    days_elapsed = max(0, (ref_date - start).days)
    days_remaining_incl_today = max(1, (end - ref_date).days + 1)

    # For calendar mode, key is YYYY-MM of the month.
    # For income_day mode, key is the start date's YYYY-MM so adjacent cycles stay unique.
    cycle_key = f"{start.year:04d}-{start.month:02d}"

    return BudgetCycle(
        start=start,
        end=end,
        mode=mode,
        income_day=income_day,
        total_days=total_days,
        days_elapsed=days_elapsed,
        days_remaining_incl_today=days_remaining_incl_today,
        cycle_key=cycle_key,
    )
