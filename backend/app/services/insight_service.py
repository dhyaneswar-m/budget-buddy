"""Fact-based templated insights ranked by rupee impact (NO LLM — Spec §4.5).

Every insight stores the computed facts, exact additive `explanation_json`,
comparison period, confidence, and one practical non-shaming action.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.money import format_inr
from app.core.time import BudgetCycle, BudgetCycleMode, get_budget_cycle, today_ist
from app.models.entities import Insight, User
from app.repositories.category_repository import CategoryRepository
from app.schemas.phase5 import ForecastResponse, InsightResponse, InsightsOverviewResponse
from app.services.anomaly_service import AnomalyService
from app.services.budget_service import (
    GoalService,
    compute_safe_to_spend,
    cycle_to_summary,
    get_cycle_totals,
    resolve_user_cycle,
)
from app.services.forecast_service import ForecastService
from app.services.recurring_service import RecurringService


def _upsert_insight(
    db: Session,
    existing_map: dict[str, Insight],
    *,
    user_id: str,
    cycle_key: str,
    dedup_key: str,
    insight_type: str,
    title: str,
    summary_template: str,
    comparison_period: str,
    impact_paise: int,
    confidence: str,
    action_label: str,
    action_target: str,
    explanation_json: dict[str, Any],
) -> None:
    row = existing_map.get(dedup_key)
    if row is not None:
        # Preserve dismissed/acted status chosen by the user.
        row.title = title
        row.summary_template = summary_template
        row.comparison_period = comparison_period
        row.impact_paise = impact_paise
        row.confidence = confidence
        row.action_label = action_label
        row.action_target = action_target
        row.explanation_json = explanation_json
        db.add(row)
        return
    created = Insight(
        user_id=user_id,
        cycle_key=cycle_key,
        insight_type=insight_type,
        dedup_key=dedup_key,
        title=title,
        summary_template=summary_template,
        comparison_period=comparison_period,
        impact_paise=impact_paise,
        confidence=confidence,
        action_label=action_label,
        action_target=action_target,
        explanation_json=explanation_json,
        status="active",
    )
    db.add(created)
    existing_map[dedup_key] = created


class InsightService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.categories = CategoryRepository(db)

    def refresh_and_list(
        self,
        user: User,
        *,
        cycle: BudgetCycle | None = None,
        precomputed_forecast: ForecastResponse | None = None,
    ) -> InsightsOverviewResponse:
        as_of = today_ist()
        active_cycle = cycle or resolve_user_cycle(user, as_of)
        mode: BudgetCycleMode = (
            "income_day" if user.budget_cycle_mode == "income_day" else "calendar"
        )
        prev_cycle = get_budget_cycle(
            active_cycle.start - timedelta(days=1), income_day=user.income_day, mode=mode
        )

        curr_totals = get_cycle_totals(self.db, user.id, active_cycle, as_of)
        prev_totals = get_cycle_totals(self.db, user.id, prev_cycle, prev_cycle.end)
        safe = compute_safe_to_spend(
            monthly_income_paise=user.monthly_income_paise,
            monthly_savings_target_paise=user.monthly_savings_target_paise,
            spent_so_far_paise=curr_totals.net_spent_paise,
            recurring_still_due_paise=curr_totals.recurring_still_due_paise,
            saved_this_cycle_paise=curr_totals.saved_paise,
            income_received_this_cycle_paise=curr_totals.income_received_paise,
            cycle=active_cycle,
        )
        forecast = precomputed_forecast or ForecastService(self.db).get_forecast(
            user, ref_date=as_of
        )
        anomalies = AnomalyService(self.db).detect_for_user(
            user, cycle=active_cycle, ref_date=as_of
        )
        recurring = RecurringService(self.db).list_overview(
            user, cycle=active_cycle, ref_date=as_of
        )
        goals = GoalService(self.db).get_summary(user, ref_date=as_of)
        cats_by_id = {c.id: c for c in self.categories.list_for_user(user.id)}

        existing = list(
            self.db.scalars(
                select(Insight).where(
                    Insight.user_id == user.id,
                    Insight.cycle_key == active_cycle.cycle_key,
                )
            ).all()
        )
        existing_map = {row.dedup_key: row for row in existing}

        # 1. Forecast vs budget (calm, non-shaming tone).
        if forecast.budget_limit_paise and forecast.projected_delta_vs_budget_paise is not None:
            delta = forecast.projected_delta_vs_budget_paise
            if delta > 0:
                _upsert_insight(
                    self.db,
                    existing_map,
                    user_id=user.id,
                    cycle_key=active_cycle.cycle_key,
                    dedup_key="forecast_overshoot",
                    insight_type="forecast",
                    title="Budget pace is slightly ahead of plan",
                    summary_template=(
                        f"At the current pace, cycle-end spend projects to "
                        f"{format_inr(forecast.forecast_paise)}, about {format_inr(delta)} "
                        f"above your {format_inr(forecast.budget_limit_paise)} budget."
                    ),
                    comparison_period=active_cycle.label,
                    impact_paise=delta,
                    confidence=forecast.explanation["confidence"],
                    action_label="Try what-if cuts",
                    action_target="/insights?tab=whatif",
                    explanation_json=forecast.explanation,
                )
            else:
                _upsert_insight(
                    self.db,
                    existing_map,
                    user_id=user.id,
                    cycle_key=active_cycle.cycle_key,
                    dedup_key="forecast_buffer",
                    insight_type="forecast",
                    title="On track to finish under budget",
                    summary_template=(
                        f"At the current pace, you may finish {format_inr(-delta)} below "
                        f"your {format_inr(forecast.budget_limit_paise)} budget."
                    ),
                    comparison_period=active_cycle.label,
                    impact_paise=abs(delta),
                    confidence=forecast.explanation["confidence"],
                    action_label="Review goals",
                    action_target="/goals",
                    explanation_json=forecast.explanation,
                )

        # 2. Safe-to-spend shortfall warning.
        if safe.status == "shortfall" and safe.shortfall_paise > 0:
            _upsert_insight(
                self.db,
                existing_map,
                user_id=user.id,
                cycle_key=active_cycle.cycle_key,
                dedup_key="safe_shortfall",
                insight_type="safe_to_spend",
                title="Remaining allocations exceed income",
                summary_template=(
                    f"Spending, savings goal, and confirmed bills are currently "
                    f"{format_inr(safe.shortfall_paise)} above monthly income."
                ),
                comparison_period=active_cycle.label,
                impact_paise=safe.shortfall_paise,
                confidence="high",
                action_label="Adjust budgets",
                action_target="/budgets",
                explanation_json=safe.explanation,
            )

        # 3. Biggest category jump vs previous cycle (scaled only if full cycle / actual totals).
        best_cat_jump: tuple[int, str, int, int] | None = None
        for cat_id, curr_spent in curr_totals.spent_by_category.items():
            prev_spent = prev_totals.spent_by_category.get(cat_id, 0)
            diff = curr_spent - prev_spent
            if diff >= 50_000 and prev_spent > 0 and diff * 100 >= prev_spent * 20:
                cat = cats_by_id.get(cat_id)
                if (
                    cat
                    and cat.category_type == "expense"
                    and (best_cat_jump is None or diff > best_cat_jump[0])
                ):
                    best_cat_jump = (diff, cat.name, curr_spent, prev_spent)
        if best_cat_jump is not None:
            diff, cat_name, curr_s, prev_s = best_cat_jump
            _upsert_insight(
                self.db,
                existing_map,
                user_id=user.id,
                cycle_key=active_cycle.cycle_key,
                dedup_key=f"cat_shift_{cat_name.lower().replace(' ', '_')}",
                insight_type="category_trend",
                title=f"{cat_name} is higher than last cycle",
                summary_template=(
                    f"You have spent {format_inr(curr_s)} on {cat_name} so far, "
                    f"{format_inr(diff)} more than {prev_cycle.label} ({format_inr(prev_s)})."
                ),
                comparison_period=f"{active_cycle.label} vs {prev_cycle.label}",
                impact_paise=diff,
                confidence="high",
                action_label="Try what-if slider",
                action_target="/insights?tab=whatif",
                explanation_json={
                    "method": "cycle_over_cycle_diff",
                    "headline": (
                        f"{cat_name} moved from {format_inr(prev_s)} to {format_inr(curr_s)}."
                    ),
                    "formula": f"{format_inr(prev_s)} + {format_inr(diff)} = {format_inr(curr_s)}",
                    "confidence": "high",
                    "confidence_score": 1.0,
                    "data_sufficiency": "sufficient",
                    "unit": "INR",
                    "total_value": round(curr_s / 100, 2),
                    "components": [
                        {
                            "label": f"{prev_cycle.label} {cat_name}",
                            "value": round(prev_s / 100, 2),
                            "direction": "positive",
                            "highlight_span": None,
                        },
                        {
                            "label": "Change this cycle",
                            "value": round(diff / 100, 2),
                            "direction": "negative",
                            "highlight_span": None,
                        },
                    ],
                    "evidence": [],
                    "caveats": ["Compares net spending after refunds."],
                },
            )

        # 4. Top unusual spending anomaly.
        if anomalies.items:
            top = anomalies.items[0]
            _upsert_insight(
                self.db,
                existing_map,
                user_id=user.id,
                cycle_key=active_cycle.cycle_key,
                dedup_key=f"anomaly_{top.transaction_id[:12]}",
                insight_type="anomaly",
                title=f"Unusual {top.category_name} purchase",
                summary_template=top.headline,
                comparison_period=f"vs typical {top.category_name} orders",
                impact_paise=top.amount_paise - top.typical_median_paise,
                confidence=top.explanation["confidence"],
                action_label="Review spending",
                action_target="/insights?tab=anomalies",
                explanation_json=top.explanation,
            )

        # 5. Recurring bills awaiting confirmation.
        if recurring.suggested_count > 0:
            suggested_annual = sum(
                it.annual_cost_paise for it in recurring.items if it.status == "suggested"
            )
            _upsert_insight(
                self.db,
                existing_map,
                user_id=user.id,
                cycle_key=active_cycle.cycle_key,
                dedup_key="recurring_confirm_prompt",
                insight_type="recurring",
                title=f"{recurring.suggested_count} possible recurring bill(s) found",
                summary_template=(
                    f"Confirming detected subscriptions and bills (approx. "
                    f"{format_inr(suggested_annual)}/yr) improves your forecast and safe-to-spend."
                ),
                comparison_period="Historical cadence",
                impact_paise=suggested_annual // 12,
                confidence="medium",
                action_label="Review recurring",
                action_target="/insights?tab=recurring",
                explanation_json={
                    "method": "recurring_prompt",
                    "headline": (
                        f"{recurring.suggested_count} detected merchant(s) awaiting confirmation."
                    ),
                    "formula": f"sum(annual_cost) ÷ 12 = {format_inr(suggested_annual // 12)}/mo",
                    "confidence": "medium",
                    "confidence_score": 0.72,
                    "data_sufficiency": "sufficient",
                    "unit": "INR",
                    "total_value": round(suggested_annual / 100, 2),
                    "components": [
                        {
                            "label": it.merchant_display,
                            "value": round(it.annual_cost_paise / 100, 2),
                            "direction": "positive",
                            "highlight_span": None,
                        }
                        for it in recurring.items
                        if it.status == "suggested"
                    ],
                    "evidence": [],
                    "caveats": [
                        "Unconfirmed bills are NOT subtracted from safe-to-spend or forecast."
                    ],
                },
            )

        # 6. Goals monthly pace gap.
        if goals.monthly_gap_paise > 0:
            _upsert_insight(
                self.db,
                existing_map,
                user_id=user.id,
                cycle_key=active_cycle.cycle_key,
                dedup_key="goals_pace_gap",
                insight_type="goals",
                title="Goals need more per month than current target",
                summary_template=(
                    f"Your active goals need {format_inr(goals.total_required_monthly_paise)}/mo, "
                    f"which is {format_inr(goals.monthly_gap_paise)} above your "
                    f"{format_inr(goals.monthly_savings_target_paise)} savings target."
                ),
                comparison_period="Active goal deadlines",
                impact_paise=goals.monthly_gap_paise,
                confidence="high",
                action_label="Open goals",
                action_target="/goals",
                explanation_json={
                    "method": "goal_pace_comparison",
                    "headline": "Gap between active goal requirements and monthly savings target.",
                    "formula": (
                        f"{format_inr(goals.monthly_savings_target_paise)} + "
                        f"{format_inr(goals.monthly_gap_paise)} = "
                        f"{format_inr(goals.total_required_monthly_paise)}"
                    ),
                    "confidence": "high",
                    "confidence_score": 1.0,
                    "data_sufficiency": "sufficient",
                    "unit": "INR",
                    "total_value": round(goals.total_required_monthly_paise / 100, 2),
                    "components": [
                        {
                            "label": "Current monthly savings target",
                            "value": round(goals.monthly_savings_target_paise / 100, 2),
                            "direction": "positive",
                            "highlight_span": None,
                        },
                        {
                            "label": "Additional monthly amount needed",
                            "value": round(goals.monthly_gap_paise / 100, 2),
                            "direction": "negative",
                            "highlight_span": None,
                        },
                    ],
                    "evidence": [],
                    "caveats": ["Try the What-If simulator to see how small cuts close this gap."],
                },
            )

        self.db.commit()

        active_items = sorted(
            [r for r in existing_map.values() if r.status == "active"],
            key=lambda r: r.impact_paise,
            reverse=True,
        )
        return InsightsOverviewResponse(
            cycle=cycle_to_summary(active_cycle),
            items=[
                InsightResponse(
                    id=r.id,
                    cycle_key=r.cycle_key,
                    insight_type=r.insight_type,
                    title=r.title,
                    summary_template=r.summary_template,
                    comparison_period=r.comparison_period,
                    impact_paise=r.impact_paise,
                    confidence=(
                        "high"
                        if r.confidence == "high"
                        else ("medium" if r.confidence == "medium" else "low")
                    ),
                    action_label=r.action_label,
                    action_target=r.action_target,
                    status=(
                        "dismissed"
                        if r.status == "dismissed"
                        else ("acted" if r.status == "acted" else "active")
                    ),
                    explanation_json=r.explanation_json,
                    generated_at=r.generated_at,
                )
                for r in active_items
            ],
            anomalies=anomalies,
        )

    def dismiss_insight(self, user_id: str, insight_id: str) -> None:
        row = self.db.scalar(
            select(Insight).where(Insight.user_id == user_id, Insight.id == insight_id)
        )
        if row is None:
            raise NotFoundError("Insight not found.")
        row.status = "dismissed"
        self.db.add(row)
        self.db.commit()
