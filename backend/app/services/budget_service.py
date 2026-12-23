"""Safe-to-spend, budget aggregation, and goals services (exact integer paise).

Every calculation uses the single authoritative `get_budget_cycle()` helper
(Decision #1) and SQL aggregation so dashboards stay fast even at 10,000 rows.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.money import format_inr
from app.core.time import BudgetCycle, BudgetCycleMode, get_budget_cycle, today_ist
from app.models.entities import Goal, Transaction, User
from app.repositories.budget_goal_repository import BudgetRepository, GoalRepository
from app.repositories.category_repository import CategoryRepository
from app.schemas.auth import CycleSummary
from app.schemas.phase4 import (
    AlertLevel,
    BudgetRowResponse,
    BudgetsOverviewResponse,
    BudgetsUpsertRequest,
    GoalCreateRequest,
    GoalResponse,
    GoalsSummaryResponse,
    GoalStatus,
    GoalUpdateRequest,
    SafeToSpendResponse,
    SafeToSpendStatus,
)


def cycle_to_summary(cycle: BudgetCycle) -> CycleSummary:
    return CycleSummary(
        start=cycle.start.isoformat(),
        end=cycle.end.isoformat(),
        mode=cycle.mode,
        income_day=cycle.income_day,
        total_days=cycle.total_days,
        days_elapsed=cycle.days_elapsed,
        days_remaining_incl_today=cycle.days_remaining_incl_today,
        cycle_key=cycle.cycle_key,
        label=cycle.label,
    )


def resolve_user_cycle(user: User, ref_date: date | None = None) -> BudgetCycle:
    mode: BudgetCycleMode = "income_day" if user.budget_cycle_mode == "income_day" else "calendar"
    return get_budget_cycle(ref_date or today_ist(), income_day=user.income_day, mode=mode)


@dataclass(frozen=True, slots=True)
class CycleTotals:
    net_spent_paise: int
    spent_by_category: dict[str, int]
    income_received_paise: int
    saved_paise: int
    recurring_still_due_paise: int


def compute_alert_level(spent_paise: int, limit_paise: int) -> AlertLevel:
    if limit_paise <= 0:
        return "ok"
    if spent_paise >= limit_paise:
        return "over_100"
    if spent_paise * 100 >= limit_paise * 80:
        return "watch_80"
    return "ok"


def get_cycle_totals(db: Session, user_id: str, cycle: BudgetCycle, as_of: date) -> CycleTotals:
    """Aggregate cycle spending, refunds, savings, income, and recurring due in SQL."""
    end_bound = min(as_of, cycle.end)
    rows = db.execute(
        select(
            Transaction.category_id,
            Transaction.tx_kind,
            func.coalesce(func.sum(Transaction.amount_paise), 0),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.deleted_at.is_(None),
            Transaction.tx_date >= cycle.start,
            Transaction.tx_date <= end_bound,
        )
        .group_by(Transaction.category_id, Transaction.tx_kind)
    ).all()

    spent_by_cat: dict[str, int] = {}
    income_received = 0
    saved = 0

    for cat_id, tx_kind, total_raw in rows:
        amt = int(total_raw or 0)
        key = str(cat_id) if cat_id else "uncategorized"
        if tx_kind == "expense":
            spent_by_cat[key] = spent_by_cat.get(key, 0) + amt
        elif tx_kind == "refund":
            # Spec §3.3: refunds reduce spending in their category and are NOT income.
            spent_by_cat[key] = spent_by_cat.get(key, 0) - amt
        elif tx_kind == "income":
            income_received += amt
        elif tx_kind == "savings":
            saved += amt
        # 'transfer' is excluded from both spending and income.

    # Clamp each category's net spending display at 0 (refunds from prior month don't go negative),
    # while net total uses clamped sum consistently so breakdown == total.
    net_by_cat = {k: max(0, v) for k, v in spent_by_cat.items()}
    net_spent = max(0, sum(spent_by_cat.values()))

    # Authoritative shared check: confirmed recurring payments ALREADY paid this cycle
    # MUST return ₹0 still due (same helper used by Forecast & What-If!).
    from app.services.recurring_service import (
        evaluate_recurring_due_for_cycle,
        get_confirmed_recurring_for_user,
        load_cycle_debits_for_recurring,
    )

    confirmed_rec = get_confirmed_recurring_for_user(db, user_id)
    if confirmed_rec:
        cycle_debits = load_cycle_debits_for_recurring(db, user_id, cycle, as_of)
        _, recurring_due = evaluate_recurring_due_for_cycle(confirmed_rec, cycle_debits, cycle)
    else:
        recurring_due = 0

    return CycleTotals(
        net_spent_paise=net_spent,
        spent_by_category=net_by_cat,
        income_received_paise=income_received,
        saved_paise=saved,
        recurring_still_due_paise=recurring_due,
    )


def compute_safe_to_spend(
    *,
    monthly_income_paise: int | None,
    monthly_savings_target_paise: int,
    spent_so_far_paise: int,
    recurring_still_due_paise: int,
    saved_this_cycle_paise: int,
    income_received_this_cycle_paise: int,
    cycle: BudgetCycle,
) -> SafeToSpendResponse:
    """Pure Safe-to-Spend calculation with exact additive explanation (Spec §4.3).

    Formula:
      available = income - savings_goal - spent_so_far - recurring_still_due
      safe_today = max(0, available // days_remaining_incl_today)

    Components in `explanation.components` ALWAYS sum EXACTLY to `available_paise` (in paise).
    """
    summary = cycle_to_summary(cycle)
    if monthly_income_paise is None or monthly_income_paise <= 0:
        explanation: dict[str, Any] = {
            "method": "safe_to_spend_formula",
            "headline": "Set your monthly income to unlock Safe to Spend Today.",
            "formula": "(income - savings_goal - spent_so_far - recurring_due) ÷ days_remaining",
            "confidence": "low",
            "confidence_score": 0.0,
            "data_sufficiency": "insufficient",
            "unit": "INR",
            "total_value": 0.0,
            "components": [],
            "evidence": [],
            "caveats": ["Go to Profile & Cycle or Onboarding to enter your monthly income."],
        }
        return SafeToSpendResponse(
            status="income_unset",
            safe_today_paise=0,
            available_paise=0,
            shortfall_paise=0,
            monthly_income_paise=0,
            monthly_savings_target_paise=monthly_savings_target_paise,
            spent_so_far_paise=spent_so_far_paise,
            recurring_still_due_paise=recurring_still_due_paise,
            saved_this_cycle_paise=saved_this_cycle_paise,
            income_received_this_cycle_paise=income_received_this_cycle_paise,
            days_remaining_incl_today=cycle.days_remaining_incl_today,
            cycle=summary,
            explanation=explanation,
        )

    days = max(1, cycle.days_remaining_incl_today)
    available = (
        monthly_income_paise
        - monthly_savings_target_paise
        - spent_so_far_paise
        - recurring_still_due_paise
    )
    if available < 0:
        status: SafeToSpendStatus = "shortfall"
        safe_today = 0
        shortfall = -available
        headline = (
            f"Safe to spend is ₹0 today — spending, savings goal, and upcoming bills "
            f"exceed your income by {format_inr(shortfall)}."
        )
    elif available == 0:
        status = "zero"
        safe_today = 0
        shortfall = 0
        headline = "Safe to spend is ₹0 today — your remaining budget is fully allocated."
    else:
        status = "ok"
        safe_today = available // days
        shortfall = 0
        headline = (
            f"You can safely spend {format_inr(safe_today)} per day for the remaining "
            f"{days} day(s) of this cycle."
        )

    components = [
        {
            "label": "Monthly income",
            "value": round(monthly_income_paise / 100, 2),
            "direction": "positive",
            "highlight_span": None,
        },
        {
            "label": "Savings goal reserved",
            "value": round(-monthly_savings_target_paise / 100, 2),
            "direction": "negative",
            "highlight_span": None,
        },
        {
            "label": "Net spent so far (after refunds)",
            "value": round(-spent_so_far_paise / 100, 2),
            "direction": "negative",
            "highlight_span": None,
        },
        {
            "label": "Confirmed recurring still due",
            "value": round(-recurring_still_due_paise / 100, 2),
            "direction": "negative",
            "highlight_span": None,
        },
    ]

    caveats = [
        f"Calculated over {cycle.label} ({cycle.start.isoformat()} to {cycle.end.isoformat()}).",
        "Transfers between own accounts and savings/SIP contributions are NOT counted as spending.",
    ]
    if saved_this_cycle_paise > 0:
        caveats.append(
            f"You have already moved {format_inr(saved_this_cycle_paise)} toward savings "
            f"this cycle (target: {format_inr(monthly_savings_target_paise)})."
        )

    formula = (
        f"({format_inr(monthly_income_paise)} - {format_inr(monthly_savings_target_paise)} "
        f"- {format_inr(spent_so_far_paise)} - {format_inr(recurring_still_due_paise)}) "
        f"= {format_inr(available)} ÷ {days} day(s) → {format_inr(safe_today)}/day"
    )

    explanation = {
        "method": "safe_to_spend_formula",
        "headline": headline,
        "formula": formula,
        "confidence": "high",
        "confidence_score": 1.0,
        "data_sufficiency": "sufficient",
        "unit": "INR",
        "total_value": round(available / 100, 2),
        "components": components,
        "evidence": [
            {"type": "cycle", "label": cycle.label, "ref_id": cycle.cycle_key},
        ],
        "caveats": caveats,
    }

    return SafeToSpendResponse(
        status=status,
        safe_today_paise=safe_today,
        available_paise=available,
        shortfall_paise=shortfall,
        monthly_income_paise=monthly_income_paise,
        monthly_savings_target_paise=monthly_savings_target_paise,
        spent_so_far_paise=spent_so_far_paise,
        recurring_still_due_paise=recurring_still_due_paise,
        saved_this_cycle_paise=saved_this_cycle_paise,
        income_received_this_cycle_paise=income_received_this_cycle_paise,
        days_remaining_incl_today=days,
        cycle=summary,
        explanation=explanation,
    )


class BudgetService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = BudgetRepository(db)
        self.categories = CategoryRepository(db)

    def get_overview(
        self,
        user: User,
        *,
        ref_date: date | None = None,
        totals: CycleTotals | None = None,
    ) -> BudgetsOverviewResponse:
        as_of = ref_date or today_ist()
        cycle = resolve_user_cycle(user, as_of)
        active_totals = totals or get_cycle_totals(self.db, user.id, cycle, as_of)

        cats_by_id = {c.id: c for c in self.categories.list_for_user(user.id)}
        all_budgets = self.repo.list_for_user(user.id)

        # Month-specific budget overrides 'default' template budget for the same category.
        chosen: dict[str, Any] = {}
        for row in all_budgets:
            if row.period_month == "default" and row.category_id not in chosen:
                chosen[row.category_id] = row
        for row in all_budgets:
            if row.period_month == cycle.cycle_key:
                chosen[row.category_id] = row

        cat_rows: list[BudgetRowResponse] = []
        active_alerts: list[BudgetRowResponse] = []
        for cat_id, row in chosen.items():
            cat = cats_by_id.get(cat_id)
            if cat is None or cat.category_type != "expense":
                continue
            spent = active_totals.spent_by_category.get(cat_id, 0)
            pct = round((spent / row.limit_paise) * 100, 1)
            alert = compute_alert_level(spent, row.limit_paise)
            item = BudgetRowResponse(
                id=row.id,
                category_id=cat.id,
                category_slug=cat.slug,
                category_name=cat.name,
                category_color=cat.color_hex,
                period_month=row.period_month,
                limit_paise=row.limit_paise,
                spent_paise=spent,
                remaining_paise=row.limit_paise - spent,
                percent_used=pct,
                alert_level=alert,
                alert_80_dismissed=row.alert_80_dismissed,
                alert_100_dismissed=row.alert_100_dismissed,
            )
            cat_rows.append(item)
            if (alert == "over_100" and not row.alert_100_dismissed) or (
                alert == "watch_80" and not row.alert_80_dismissed
            ):
                active_alerts.append(item)

        cat_rows.sort(key=lambda r: r.percent_used, reverse=True)
        active_alerts.sort(key=lambda r: r.percent_used, reverse=True)

        total_limit = user.monthly_total_budget_paise
        if total_limit and total_limit > 0:
            total_rem: int | None = total_limit - active_totals.net_spent_paise
            total_pct: float | None = round((active_totals.net_spent_paise / total_limit) * 100, 1)
            total_alert = compute_alert_level(active_totals.net_spent_paise, total_limit)
        else:
            total_rem = None
            total_pct = None
            total_alert = "ok"

        return BudgetsOverviewResponse(
            cycle=cycle_to_summary(cycle),
            monthly_total_budget_paise=total_limit,
            total_spent_paise=active_totals.net_spent_paise,
            total_remaining_paise=total_rem,
            total_percent_used=total_pct,
            total_alert_level=total_alert,
            categories=cat_rows,
            active_alerts=active_alerts,
        )

    def upsert_budgets(self, user: User, payload: BudgetsUpsertRequest) -> BudgetsOverviewResponse:
        if payload.monthly_total_budget_paise is not None:
            user.monthly_total_budget_paise = payload.monthly_total_budget_paise
            self.db.add(user)

        for item in payload.items:
            cat = self.categories.get_for_user(user.id, item.category_id)
            if cat is None:
                raise NotFoundError("Budget category not found.")
            self.repo.upsert(
                user.id,
                category_id=cat.id,
                period_month=payload.period_month,
                limit_paise=item.limit_paise,
            )
        self.db.commit()
        return self.get_overview(user)

    def dismiss_alert(self, user_id: str, budget_id: str, level: str) -> None:
        row = self.repo.get_for_user(user_id, budget_id)
        if row is None:
            raise NotFoundError("Budget not found.")
        if level == "80":
            row.alert_80_dismissed = True
        else:
            row.alert_100_dismissed = True
        self.repo.save(row)
        self.db.commit()


def _months_until(as_of: date, target: date) -> int:
    diff = (target.year - as_of.year) * 12 + (target.month - as_of.month)
    if target.day > as_of.day:
        diff += 0
    return max(1, diff)


def _goal_to_response(goal: Goal, as_of: date) -> GoalResponse:
    remaining = max(0, goal.target_paise - goal.current_paise)
    pct = min(100.0, round((goal.current_paise / goal.target_paise) * 100, 1))
    months_rem: int | None = None
    req_monthly: int | None = None
    if remaining > 0 and goal.target_date is not None:
        months_rem = _months_until(as_of, goal.target_date)
        req_monthly = math.ceil(remaining / months_rem)
    status: GoalStatus = (
        "achieved"
        if goal.status == "achieved"
        else ("paused" if goal.status == "paused" else "active")
    )
    return GoalResponse(
        id=goal.id,
        name=goal.name,
        target_paise=goal.target_paise,
        current_paise=goal.current_paise,
        remaining_paise=remaining,
        progress_pct=pct,
        target_date=goal.target_date,
        months_remaining=months_rem,
        required_monthly_paise=req_monthly,
        priority=goal.priority,
        status=status,
        created_at=goal.created_at,
        updated_at=goal.updated_at,
    )


class GoalService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = GoalRepository(db)

    def get_summary(self, user: User, *, ref_date: date | None = None) -> GoalsSummaryResponse:
        as_of = ref_date or today_ist()
        rows = self.repo.list_for_user(user.id)
        items = [_goal_to_response(g, as_of) for g in rows]
        total_req = sum(
            item.required_monthly_paise or 0 for item in items if item.status == "active"
        )
        gap = max(0, total_req - user.monthly_savings_target_paise)
        return GoalsSummaryResponse(
            items=items,
            monthly_savings_target_paise=user.monthly_savings_target_paise,
            total_required_monthly_paise=total_req,
            monthly_gap_paise=gap,
        )

    def create_goal(self, user_id: str, payload: GoalCreateRequest) -> GoalResponse:
        status_val = "achieved" if payload.current_paise >= payload.target_paise else "active"
        goal = Goal(
            user_id=user_id,
            name=payload.name.strip(),
            target_paise=payload.target_paise,
            current_paise=payload.current_paise,
            target_date=payload.target_date,
            priority=payload.priority,
            status=status_val,
        )
        self.repo.create(goal)
        self.db.commit()
        return _goal_to_response(goal, today_ist())

    def update_goal(self, user_id: str, goal_id: str, payload: GoalUpdateRequest) -> GoalResponse:
        goal = self.repo.get_for_user(user_id, goal_id)
        if goal is None:
            raise NotFoundError("Goal not found.")
        updates = payload.model_dump(exclude_unset=True)
        for key, value in updates.items():
            setattr(goal, key, value)
        if goal.current_paise >= goal.target_paise and "status" not in updates:
            goal.status = "achieved"
        self.repo.save(goal)
        self.db.commit()
        return _goal_to_response(goal, today_ist())

    def delete_goal(self, user_id: str, goal_id: str) -> None:
        goal = self.repo.get_for_user(user_id, goal_id)
        if goal is None:
            raise NotFoundError("Goal not found.")
        self.repo.delete(goal)
        self.db.commit()
