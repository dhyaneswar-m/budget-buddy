"""Month-end forecast, historical backtest vs simple baseline, and What-If engine.

SINGLE SOURCE OF TRUTH:
Both the Dashboard/Forecast endpoints AND the What-If simulator call
`compute_forecast_pure()` — zero duplicated forecast logic!

Formula (Spec §4.2):
  forecast = spent_so_far
           + confirmed_recurring_still_due
           + (blended_daily_variable_rate × days_remaining_after_today)

Note on day counting (zero double-counting of today):
  - `spent_so_far` includes transactions dated <= `as_of` (today).
  - `days_elapsed_incl_today = (as_of - cycle.start).days + 1`.
  - `days_remaining_after_today = max(0, (cycle.end - as_of).days)`.
  - On the last day of the cycle, `days_remaining_after_today == 0`.
"""

from __future__ import annotations

import math
import statistics
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.money import format_inr
from app.core.time import BudgetCycle, BudgetCycleMode, get_budget_cycle, today_ist
from app.models.entities import Category, Goal, RecurringPayment, Transaction, User
from app.repositories.category_repository import CategoryRepository
from app.schemas.phase5 import (
    ForecastBacktestPoint,
    ForecastBacktestSummary,
    ForecastCategoryRate,
    ForecastResponse,
    OneOffExcludedItem,
    SimulatedGoalImpact,
    SimulateRequest,
    SimulateResponse,
)
from app.services.budget_service import compute_safe_to_spend, cycle_to_summary, resolve_user_cycle
from app.services.recurring_service import (
    _tx_matches_recurring,
    advance_due_date,
    evaluate_recurring_due_for_cycle,
    get_confirmed_recurring_for_user,
)


def _is_auto_one_off(tx: Transaction, cat_medians: dict[str, int]) -> str | None:
    """Exclude flagged one-offs and huge isolated spikes from the variable daily rate."""
    if tx.is_one_off:
        return "Marked as one-off purchase"
    cat_key = tx.category_id or "uncategorized"
    med = cat_medians.get(cat_key)
    if med and med > 0 and tx.amount_paise >= 500_000 and tx.amount_paise >= med * 4:
        return f"4x+ larger than typical {format_inr(med)} purchase"
    return None


def _compute_category_medians(txs: list[Transaction]) -> dict[str, int]:
    by_cat: dict[str, list[int]] = {}
    for tx in txs:
        if tx.tx_kind == "expense" and not tx.is_one_off:
            by_cat.setdefault(tx.category_id or "uncategorized", []).append(tx.amount_paise)
    return {
        cat_id: int(statistics.median(vals)) for cat_id, vals in by_cat.items() if len(vals) >= 4
    }


def _net_spend_for_window(txs: list[Transaction], start: date, end: date) -> int:
    total = 0
    for tx in txs:
        if start <= tx.tx_date <= end:
            if tx.tx_kind == "expense":
                total += tx.amount_paise
            elif tx.tx_kind == "refund":
                total -= tx.amount_paise
    return max(0, total)


def _variable_spend_by_category(
    txs: list[Transaction],
    start: date,
    end: date,
    confirmed_recurring: list[RecurringPayment],
    cat_medians: dict[str, int],
) -> tuple[dict[str, int], list[OneOffExcludedItem]]:
    by_cat: dict[str, int] = {}
    excluded: list[OneOffExcludedItem] = []

    for tx in txs:
        if not (start <= tx.tx_date <= end):
            continue
        if tx.tx_kind == "refund":
            key = tx.category_id or "uncategorized"
            by_cat[key] = by_cat.get(key, 0) - tx.amount_paise
            continue
        if tx.tx_kind != "expense":
            continue
        if any(_tx_matches_recurring(tx, rec) for rec in confirmed_recurring):
            continue
        one_off_reason = _is_auto_one_off(tx, cat_medians)
        if one_off_reason is not None:
            excluded.append(
                OneOffExcludedItem(
                    transaction_id=tx.id,
                    merchant_raw=tx.merchant_raw,
                    tx_date=tx.tx_date,
                    amount_paise=tx.amount_paise,
                    reason=one_off_reason,
                )
            )
            continue
        key = tx.category_id or "uncategorized"
        by_cat[key] = by_cat.get(key, 0) + tx.amount_paise

    return {k: max(0, v) for k, v in by_cat.items()}, excluded


def compute_forecast_pure(
    *,
    cycle: BudgetCycle,
    as_of: date,
    spent_so_far_paise: int,
    recurring_still_due_paise: int,
    this_cycle_var_by_cat: dict[str, int],
    prior_90d_var_by_cat: dict[str, int],
    prior_90d_span_days: int,
    cats_by_id: dict[str, Category],
    budget_limit_paise: int | None,
    excluded_one_offs: list[OneOffExcludedItem],
    excluded_recurring_merchants: list[str],
    backtest: ForecastBacktestSummary,
    category_pct_changes: dict[str, float] | None = None,
) -> ForecastResponse:
    """Pure, deterministic month-end forecast with exact additive explanation.

    Both the Dashboard and What-If Simulator call this exact function.
    """
    elapsed_incl_today = max(1, min(cycle.total_days, (as_of - cycle.start).days + 1))
    remaining_after_today = max(0, (cycle.end - as_of).days)
    has_prior_history = prior_90d_span_days >= 14

    if has_prior_history:
        w_current = round(max(0.15, min(0.85, elapsed_incl_today / cycle.total_days)), 3)
    else:
        w_current = 1.0

    # Per-category daily variable rates (so What-If sliders adjust exact categories cleanly).
    all_cat_keys = set(this_cycle_var_by_cat.keys()) | set(prior_90d_var_by_cat.keys())
    pct_map = category_pct_changes or {}

    raw_this_var_total = sum(this_cycle_var_by_cat.values())
    this_cycle_var_rate = round(raw_this_var_total / elapsed_incl_today)
    prior_90d_rate = (
        round(sum(prior_90d_var_by_cat.values()) / max(1, prior_90d_span_days))
        if has_prior_history
        else None
    )

    cat_rates: list[ForecastCategoryRate] = []
    blended_daily_total = 0

    for cat_id in sorted(all_cat_keys):
        cat = cats_by_id.get(cat_id)
        slug = cat.slug if cat else "other"
        this_rate = this_cycle_var_by_cat.get(cat_id, 0) / elapsed_incl_today
        prior_rate = (
            prior_90d_var_by_cat.get(cat_id, 0) / max(1, prior_90d_span_days)
            if has_prior_history
            else this_rate
        )
        blended = w_current * this_rate + (1.0 - w_current) * prior_rate
        pct_change = max(-100.0, min(100.0, float(pct_map.get(slug, 0.0))))
        adjusted_daily = max(0, round(blended * (1.0 + pct_change / 100.0)))
        if adjusted_daily > 0 or this_cycle_var_by_cat.get(cat_id, 0) > 0:
            blended_daily_total += adjusted_daily
            cat_rates.append(
                ForecastCategoryRate(
                    category_slug=slug,
                    category_name=cat.name if cat else "Other",
                    category_color=cat.color_hex if cat else "#64748B",
                    daily_rate_paise=adjusted_daily,
                    share_pct=0.0,
                    this_cycle_variable_paise=this_cycle_var_by_cat.get(cat_id, 0),
                )
            )

    denom = max(1, blended_daily_total)
    for item in cat_rates:
        item.share_pct = round((item.daily_rate_paise / denom) * 100, 1)
    cat_rates.sort(key=lambda r: r.daily_rate_paise, reverse=True)

    projected_variable = blended_daily_total * remaining_after_today
    forecast_paise = spent_so_far_paise + recurring_still_due_paise + projected_variable

    is_rough = backtest.completed_cycles_used < 2 or not has_prior_history
    high_past_error = backtest.model_mape_pct is not None and backtest.model_mape_pct >= 25.0
    med_past_error = backtest.model_mape_pct is not None and backtest.model_mape_pct >= 12.0
    is_low_confidence = is_rough or high_past_error

    if not is_rough and backtest.points:
        abs_errors = sorted(p.model_abs_error_paise for p in backtest.points)
        idx = min(len(abs_errors) - 1, int(math.floor(len(abs_errors) * 0.8)))
        spread = max(abs_errors[idx], int(projected_variable * 0.08))
    else:
        spread = max(int(projected_variable * 0.25), 150_000) if remaining_after_today > 0 else 0

    range_low = max(spent_so_far_paise + recurring_still_due_paise, forecast_paise - spread)
    range_high = forecast_paise + spread

    delta_vs_budget: int | None = None
    will_overshoot: bool | None = None
    if budget_limit_paise and budget_limit_paise > 0:
        delta_vs_budget = forecast_paise - budget_limit_paise
        will_overshoot = delta_vs_budget > 0

    if is_rough:
        confidence = "low"
        conf_score = 0.42
    elif high_past_error:
        confidence = "low"
        conf_score = round(max(0.25, 0.65 - (backtest.model_mape_pct or 0.0) / 200.0), 2)
    elif med_past_error or backtest.evaluated_points < 4:
        confidence = "medium"
        conf_score = 0.65
    else:
        confidence = "high"
        conf_score = 0.82

    estimate_note = (
        "Rough estimate — less than 2 full months of history available for backtesting."
        if is_rough
        else (
            f"Low confidence — past backtest error was {backtest.model_mape_pct}% "
            f"(avg ±{format_inr(backtest.model_mae_paise or 0)}). "
            "Confirming fixed bills like rent keeps them from inflating the daily rate."
            if high_past_error
            else (
                f"Range ({format_inr(range_low)} to {format_inr(range_high)}) comes from "
                f"{backtest.evaluated_points} past backtest snapshot(s)."
            )
        )
    )

    if will_overshoot is True and delta_vs_budget is not None:
        headline = (
            f"Projected {format_inr(forecast_paise)} — {format_inr(delta_vs_budget)} over your "
            f"{format_inr(budget_limit_paise or 0)} budget."
        )
    elif will_overshoot is False and delta_vs_budget is not None:
        headline = (
            f"Projected {format_inr(forecast_paise)} — {format_inr(-delta_vs_budget)} under your "
            f"{format_inr(budget_limit_paise or 0)} budget."
        )
    else:
        headline = f"Projected month-end spending: {format_inr(forecast_paise)}."
    if is_rough:
        headline = f"Rough estimate: {headline}"

    components = [
        {
            "label": f"Spent so far ({elapsed_incl_today} day(s) incl. today)",
            "value": round(spent_so_far_paise / 100, 2),
            "direction": "positive",
            "highlight_span": None,
        },
        {
            "label": "Confirmed recurring still due",
            "value": round(recurring_still_due_paise / 100, 2),
            "direction": "positive",
            "highlight_span": None,
        },
        {
            "label": (
                f"Projected variable ({format_inr(blended_daily_total)}/day × "
                f"{remaining_after_today} day(s))"
            ),
            "value": round(projected_variable / 100, 2),
            "direction": "positive",
            "highlight_span": None,
        },
    ]

    caveats = [estimate_note]
    if excluded_recurring_merchants:
        caveats.append(
            "Confirmed recurring bills kept out of daily variable rate: "
            + ", ".join(excluded_recurring_merchants[:5])
            + "."
        )
    if excluded_one_offs:
        caveats.append(
            f"{len(excluded_one_offs)} one-off/large spike(s) excluded from daily variable rate."
        )
    if backtest.baseline_wins is True:
        caveats.append(
            "Honest note: on your historical backtest, the simple linear run-rate baseline "
            "had a lower average error than the blended model."
        )

    formula = (
        f"{format_inr(spent_so_far_paise)} + {format_inr(recurring_still_due_paise)} + "
        f"({format_inr(blended_daily_total)}/day × {remaining_after_today}) = "
        f"{format_inr(forecast_paise)}"
    )

    explanation: dict[str, Any] = {
        "method": "blended_variable_forecast",
        "headline": headline,
        "formula": formula,
        "confidence": confidence,
        "confidence_score": conf_score,
        "data_sufficiency": "limited" if is_rough else "sufficient",
        "unit": "INR",
        "total_value": round(forecast_paise / 100, 2),
        "components": components,
        "evidence": [
            {
                "type": "blend_weight",
                "label": (
                    f"{round(w_current * 100)}% this cycle / "
                    f"{round((1 - w_current) * 100)}% previous 90 days"
                ),
                "ref_id": cycle.cycle_key,
            }
        ],
        "caveats": caveats,
    }

    return ForecastResponse(
        cycle=cycle_to_summary(cycle),
        as_of=as_of,
        spent_so_far_paise=spent_so_far_paise,
        recurring_still_due_paise=recurring_still_due_paise,
        projected_variable_remaining_paise=projected_variable,
        daily_variable_rate_paise=blended_daily_total,
        this_cycle_variable_rate_paise=this_cycle_var_rate,
        prior_90d_variable_rate_paise=prior_90d_rate,
        current_month_weight=w_current,
        days_elapsed_incl_today=elapsed_incl_today,
        days_remaining_after_today=remaining_after_today,
        forecast_paise=forecast_paise,
        range_low_paise=range_low,
        range_high_paise=range_high,
        is_rough_estimate=is_rough,
        is_low_confidence=is_low_confidence,
        budget_limit_paise=budget_limit_paise,
        projected_delta_vs_budget_paise=delta_vs_budget,
        will_overshoot=will_overshoot,
        excluded_one_offs=excluded_one_offs,
        excluded_recurring_merchants=excluded_recurring_merchants,
        category_rates=cat_rates,
        backtest=backtest,
        explanation=explanation,
    )


def _bills_known_as_of(
    confirmed_recurring: list[RecurringPayment],
    hist_txs: list[Transaction],
) -> list[RecurringPayment]:
    """Return ONLY recurring bills already detectable strictly from `hist_txs <= snap`.

    Prevents look-ahead leakage in backtesting: a monthly bill cannot be known on
    month 1 or month 2, and its expected amount / last paid date must come purely
    from payments observed on or before the snapshot date.
    """
    known: list[RecurringPayment] = []
    for rec in confirmed_recurring:
        rec_norm = (rec.merchant_normalized or "").strip().lower()
        if not rec_norm:
            continue
        matched = [
            t
            for t in hist_txs
            if t.tx_kind == "expense"
            and t.direction == "debit"
            and (
                (t.merchant_normalized or "").strip().lower() == rec_norm
                or rec_norm in (t.merchant_normalized or "").strip().lower()
                or (t.merchant_normalized or "").strip().lower() in rec_norm
            )
        ]
        unique_dates = sorted({t.tx_date for t in matched})
        min_required = 2 if rec.cadence in {"quarterly", "yearly"} else 3
        if len(unique_dates) < min_required:
            continue
        past_median = int(statistics.median(t.amount_paise for t in matched))
        if past_median <= 0:
            continue
        last_seen = max(unique_dates)
        known.append(
            RecurringPayment(
                id=rec.id,
                user_id=rec.user_id,
                category_id=rec.category_id,
                merchant_display=rec.merchant_display,
                merchant_normalized=rec.merchant_normalized,
                expected_amount_paise=past_median,
                amount_tolerance_pct=rec.amount_tolerance_pct,
                cadence=rec.cadence,
                interval_days=rec.interval_days,
                last_paid_date=last_seen,
                next_expected_date=advance_due_date(last_seen, rec.cadence),
                annual_cost_paise=rec.annual_cost_paise,
                status="confirmed",
                evidence_json={},
            )
        )
    return known


def _run_historical_backtest(
    all_txs: list[Transaction],
    confirmed_recurring: list[RecurringPayment],
    current_cycle: BudgetCycle,
    *,
    income_day: int,
    mode: BudgetCycleMode,
) -> ForecastBacktestSummary:
    """Walk-forward backtest on up to 6 prior COMPLETED cycles (zero look-ahead)."""
    completed_cycles: list[BudgetCycle] = []
    probe = current_cycle.start - timedelta(days=1)
    for _ in range(6):
        c = get_budget_cycle(probe, income_day=income_day, mode=mode)
        has_txs = any(c.start <= t.tx_date <= c.end for t in all_txs if t.tx_kind == "expense")
        if has_txs:
            completed_cycles.append(c)
        probe = c.start - timedelta(days=1)

    points: list[ForecastBacktestPoint] = []
    for c in completed_cycles:
        actual_total = _net_spend_for_window(all_txs, c.start, c.end)
        if actual_total <= 0:
            continue
        for day_offset in (9, 19):  # Day 10 and Day 20 snapshots inside each past cycle
            snap = c.start + timedelta(days=day_offset)
            if snap >= c.end:
                continue
            hist_txs = [t for t in all_txs if t.tx_date <= snap]
            # Strictly point-in-time: ONLY use bills already observable <= snap!
            known_at_snap = _bills_known_as_of(confirmed_recurring, hist_txs)
            cat_meds = _compute_category_medians(hist_txs)
            spent_so_far = _net_spend_for_window(hist_txs, c.start, snap)
            snap_debits = [
                t
                for t in hist_txs
                if c.start <= t.tx_date <= snap
                and t.direction == "debit"
                and t.tx_kind == "expense"
            ]
            _, rec_due = evaluate_recurring_due_for_cycle(
                known_at_snap,
                snap_debits,
                c,
            )
            this_var, _ = _variable_spend_by_category(
                hist_txs, c.start, snap, known_at_snap, cat_meds
            )
            prior_start = c.start - timedelta(days=90)
            prior_end = c.start - timedelta(days=1)
            prior_txs = [t for t in hist_txs if prior_start <= t.tx_date <= prior_end]
            prior_span = (
                (prior_end - min(t.tx_date for t in prior_txs)).days + 1 if prior_txs else 0
            )
            prior_var, _ = _variable_spend_by_category(
                hist_txs, prior_start, prior_end, known_at_snap, cat_meds
            )

            elapsed_incl = (snap - c.start).days + 1
            rem_after = (c.end - snap).days
            w = max(0.15, min(0.85, elapsed_incl / c.total_days)) if prior_span >= 14 else 1.0
            this_rate = sum(this_var.values()) / max(1, elapsed_incl)
            prior_rate = (
                sum(prior_var.values()) / max(1, prior_span) if prior_span >= 14 else this_rate
            )
            blended_rate = round(w * this_rate + (1.0 - w) * prior_rate)
            model_fc = spent_so_far + rec_due + blended_rate * rem_after

            # Simple baseline: naive linear run-rate (spent_so_far / elapsed × total_days).
            baseline_fc = round((spent_so_far / max(1, elapsed_incl)) * c.total_days)

            points.append(
                ForecastBacktestPoint(
                    cycle_key=c.cycle_key,
                    snapshot_date=snap,
                    days_elapsed=elapsed_incl,
                    actual_total_paise=actual_total,
                    model_forecast_paise=model_fc,
                    baseline_forecast_paise=baseline_fc,
                    model_abs_error_paise=abs(model_fc - actual_total),
                    baseline_abs_error_paise=abs(baseline_fc - actual_total),
                )
            )

    if not points:
        return ForecastBacktestSummary(
            evaluated_points=0,
            completed_cycles_used=len(completed_cycles),
            model_mae_paise=None,
            baseline_mae_paise=None,
            model_mape_pct=None,
            baseline_mape_pct=None,
            baseline_name="Naive linear run-rate (spent ÷ elapsed × cycle days)",
            baseline_wins=None,
            points=[],
        )

    model_mae = round(sum(p.model_abs_error_paise for p in points) / len(points))
    base_mae = round(sum(p.baseline_abs_error_paise for p in points) / len(points))
    model_mape = round(
        sum(p.model_abs_error_paise / max(1, p.actual_total_paise) for p in points)
        / len(points)
        * 100,
        1,
    )
    base_mape = round(
        sum(p.baseline_abs_error_paise / max(1, p.actual_total_paise) for p in points)
        / len(points)
        * 100,
        1,
    )
    return ForecastBacktestSummary(
        evaluated_points=len(points),
        completed_cycles_used=len(completed_cycles),
        model_mae_paise=model_mae,
        baseline_mae_paise=base_mae,
        model_mape_pct=model_mape,
        baseline_mape_pct=base_mape,
        baseline_name="Naive linear run-rate (spent ÷ elapsed × cycle days)",
        baseline_wins=base_mae < model_mae,
        points=points,
    )


class ForecastService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.categories = CategoryRepository(db)

    def _load_context(
        self,
        user: User,
        *,
        ref_date: date | None = None,
        paused_recurring_ids: set[str] | None = None,
    ) -> dict[str, Any]:
        as_of = ref_date or today_ist()
        cycle = resolve_user_cycle(user, as_of)
        mode: BudgetCycleMode = (
            "income_day" if user.budget_cycle_mode == "income_day" else "calendar"
        )
        lookback_start = cycle.start - timedelta(days=200)

        all_txs = list(
            self.db.scalars(
                select(Transaction)
                .where(
                    Transaction.user_id == user.id,
                    Transaction.deleted_at.is_(None),
                    Transaction.tx_date >= lookback_start,
                    Transaction.tx_date <= min(as_of, cycle.end),
                )
                .order_by(Transaction.tx_date.asc())
            ).all()
        )
        confirmed_rec = get_confirmed_recurring_for_user(self.db, user.id)
        cycle_debits = [
            t
            for t in all_txs
            if cycle.start <= t.tx_date <= min(as_of, cycle.end)
            and t.direction == "debit"
            and t.tx_kind == "expense"
        ]
        _, rec_due = evaluate_recurring_due_for_cycle(
            confirmed_rec, cycle_debits, cycle, paused_ids=paused_recurring_ids
        )
        cat_meds = _compute_category_medians(all_txs)
        spent_so_far = _net_spend_for_window(all_txs, cycle.start, min(as_of, cycle.end))
        this_var, excluded_one_offs = _variable_spend_by_category(
            all_txs, cycle.start, min(as_of, cycle.end), confirmed_rec, cat_meds
        )
        prior_start = cycle.start - timedelta(days=90)
        prior_end = cycle.start - timedelta(days=1)
        prior_txs = [t for t in all_txs if prior_start <= t.tx_date <= prior_end]
        prior_span = (
            min(90, (prior_end - min(t.tx_date for t in prior_txs)).days + 1) if prior_txs else 0
        )
        prior_var, _ = _variable_spend_by_category(
            all_txs, prior_start, prior_end, confirmed_rec, cat_meds
        )
        cats_by_id = {c.id: c for c in self.categories.list_for_user(user.id)}
        backtest = _run_historical_backtest(
            all_txs, confirmed_rec, cycle, income_day=user.income_day, mode=mode
        )
        excluded_rec_names = [
            r.merchant_display
            for r in confirmed_rec
            if not paused_recurring_ids or r.id not in paused_recurring_ids
        ]

        return {
            "as_of": as_of,
            "cycle": cycle,
            "spent_so_far": spent_so_far,
            "rec_due": rec_due,
            "this_var": this_var,
            "prior_var": prior_var,
            "prior_span": prior_span,
            "cats_by_id": cats_by_id,
            "excluded_one_offs": excluded_one_offs,
            "excluded_rec_names": excluded_rec_names,
            "backtest": backtest,
            "all_txs": all_txs,
            "confirmed_rec": confirmed_rec,
        }

    def get_forecast(self, user: User, *, ref_date: date | None = None) -> ForecastResponse:
        ctx = self._load_context(user, ref_date=ref_date)
        return compute_forecast_pure(
            cycle=ctx["cycle"],
            as_of=ctx["as_of"],
            spent_so_far_paise=ctx["spent_so_far"],
            recurring_still_due_paise=ctx["rec_due"],
            this_cycle_var_by_cat=ctx["this_var"],
            prior_90d_var_by_cat=ctx["prior_var"],
            prior_90d_span_days=ctx["prior_span"],
            cats_by_id=ctx["cats_by_id"],
            budget_limit_paise=user.monthly_total_budget_paise,
            excluded_one_offs=ctx["excluded_one_offs"],
            excluded_recurring_merchants=ctx["excluded_rec_names"],
            backtest=ctx["backtest"],
        )

    def simulate(
        self,
        user: User,
        payload: SimulateRequest,
        *,
        ref_date: date | None = None,
    ) -> SimulateResponse:
        """What-If simulator calling the EXACT same `compute_forecast_pure()`."""
        base_ctx = self._load_context(user, ref_date=ref_date)
        baseline = compute_forecast_pure(
            cycle=base_ctx["cycle"],
            as_of=base_ctx["as_of"],
            spent_so_far_paise=base_ctx["spent_so_far"],
            recurring_still_due_paise=base_ctx["rec_due"],
            this_cycle_var_by_cat=base_ctx["this_var"],
            prior_90d_var_by_cat=base_ctx["prior_var"],
            prior_90d_span_days=base_ctx["prior_span"],
            cats_by_id=base_ctx["cats_by_id"],
            budget_limit_paise=user.monthly_total_budget_paise,
            excluded_one_offs=base_ctx["excluded_one_offs"],
            excluded_recurring_merchants=base_ctx["excluded_rec_names"],
            backtest=base_ctx["backtest"],
        )

        paused = set(payload.paused_recurring_ids)
        # Recompute recurring_still_due using the SAME cycle-aware helper with paused IDs.
        sim_ctx = self._load_context(user, ref_date=ref_date, paused_recurring_ids=paused)
        simulated = compute_forecast_pure(
            cycle=sim_ctx["cycle"],
            as_of=sim_ctx["as_of"],
            spent_so_far_paise=sim_ctx["spent_so_far"],
            recurring_still_due_paise=sim_ctx["rec_due"],
            this_cycle_var_by_cat=sim_ctx["this_var"],
            prior_90d_var_by_cat=sim_ctx["prior_var"],
            prior_90d_span_days=sim_ctx["prior_span"],
            cats_by_id=sim_ctx["cats_by_id"],
            budget_limit_paise=user.monthly_total_budget_paise,
            excluded_one_offs=sim_ctx["excluded_one_offs"],
            excluded_recurring_merchants=sim_ctx["excluded_rec_names"],
            backtest=sim_ctx["backtest"],
            category_pct_changes=payload.category_pct_changes,
        )

        forecast_savings = baseline.forecast_paise - simulated.forecast_paise
        # Also include recurring paused savings on full-month pace for goal timeline impact.
        paused_monthly = sum(
            r.annual_cost_paise // 12 for r in base_ctx["confirmed_rec"] if r.id in paused
        )
        monthly_var_cut = (
            baseline.daily_variable_rate_paise - simulated.daily_variable_rate_paise
        ) * base_ctx["cycle"].total_days
        total_monthly_pace_gain = max(
            0, monthly_var_cut + paused_monthly + payload.extra_monthly_savings_paise
        )

        base_safe = compute_safe_to_spend(
            monthly_income_paise=user.monthly_income_paise,
            monthly_savings_target_paise=user.monthly_savings_target_paise,
            spent_so_far_paise=base_ctx["spent_so_far"],
            recurring_still_due_paise=base_ctx["rec_due"],
            saved_this_cycle_paise=0,
            income_received_this_cycle_paise=0,
            cycle=base_ctx["cycle"],
        )
        sim_safe = compute_safe_to_spend(
            monthly_income_paise=user.monthly_income_paise,
            monthly_savings_target_paise=user.monthly_savings_target_paise
            + payload.extra_monthly_savings_paise,
            spent_so_far_paise=sim_ctx["spent_so_far"],
            recurring_still_due_paise=sim_ctx["rec_due"],
            saved_this_cycle_paise=0,
            income_received_this_cycle_paise=0,
            cycle=sim_ctx["cycle"],
        )

        goals = list(
            self.db.scalars(
                select(Goal).where(Goal.user_id == user.id, Goal.status == "active")
            ).all()
        )
        base_monthly_save = max(0, user.monthly_savings_target_paise)
        sim_monthly_save = base_monthly_save + total_monthly_pace_gain
        impacts: list[SimulatedGoalImpact] = []
        for g in goals:
            rem = max(0, g.target_paise - g.current_paise)
            if rem <= 0:
                continue
            b_mo = math.ceil(rem / base_monthly_save) if base_monthly_save > 0 else None
            s_mo = math.ceil(rem / sim_monthly_save) if sim_monthly_save > 0 else None
            saved_mo = (b_mo - s_mo) if (b_mo is not None and s_mo is not None) else None
            impacts.append(
                SimulatedGoalImpact(
                    goal_id=g.id,
                    goal_name=g.name,
                    remaining_paise=rem,
                    baseline_months=b_mo,
                    simulated_months=s_mo,
                    months_saved=saved_mo,
                )
            )

        rec_delta = base_ctx["rec_due"] - sim_ctx["rec_due"]
        var_delta = (
            baseline.projected_variable_remaining_paise
            - simulated.projected_variable_remaining_paise
        )
        explanation: dict[str, Any] = {
            "method": "what_if_shared_forecast",
            "headline": (
                f"This change saves {format_inr(forecast_savings)} by cycle end "
                f"({format_inr(baseline.forecast_paise)} → {format_inr(simulated.forecast_paise)})."
                if forecast_savings >= 0
                else f"This change increases projected spend by {format_inr(-forecast_savings)}."
            ),
            "formula": (
                f"variable_delta ({format_inr(var_delta)}) + "
                f"recurring_delta ({format_inr(rec_delta)}) "
                f"= {format_inr(forecast_savings)}"
            ),
            "confidence": simulated.explanation["confidence"],
            "confidence_score": simulated.explanation["confidence_score"],
            "data_sufficiency": simulated.explanation["data_sufficiency"],
            "unit": "INR",
            "total_value": round(forecast_savings / 100, 2),
            "components": [
                {
                    "label": "Variable spend change (remaining days)",
                    "value": round(var_delta / 100, 2),
                    "direction": "positive" if var_delta >= 0 else "negative",
                    "highlight_span": None,
                },
                {
                    "label": "Paused recurring bills still due",
                    "value": round(rec_delta / 100, 2),
                    "direction": "positive" if rec_delta >= 0 else "negative",
                    "highlight_span": None,
                },
            ],
            "evidence": [],
            "caveats": [
                "Uses the exact same forecast equation as Home & Forecast pages.",
                *simulated.explanation["caveats"][:1],
            ],
        }

        return SimulateResponse(
            baseline=baseline,
            simulated=simulated,
            monthly_savings_delta_paise=forecast_savings,
            baseline_safe_today_paise=base_safe.safe_today_paise,
            simulated_safe_today_paise=sim_safe.safe_today_paise,
            goal_impacts=impacts,
            explanation=explanation,
        )
