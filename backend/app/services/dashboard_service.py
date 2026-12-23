"""Dashboard service — fast SQL-aggregated home view (target < 2s on 10k rows)."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import today_ist
from app.models.entities import Transaction, User
from app.repositories.category_repository import CategoryRepository
from app.schemas.phase4 import (
    CategoryBreakdownItem,
    DailyTrendPoint,
    DashboardResponse,
)
from app.services.budget_service import (
    BudgetService,
    GoalService,
    compute_safe_to_spend,
    cycle_to_summary,
    get_cycle_totals,
    resolve_user_cycle,
)
from app.services.forecast_service import ForecastService
from app.services.insight_service import InsightService
from app.services.transaction_service import to_transaction_response


class DashboardService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.categories = CategoryRepository(db)

    def build_dashboard(
        self,
        user: User,
        *,
        ref_date: date | None = None,
    ) -> DashboardResponse:
        as_of = ref_date or today_ist()
        cycle = resolve_user_cycle(user, as_of)
        totals = get_cycle_totals(self.db, user.id, cycle, as_of)

        safe = compute_safe_to_spend(
            monthly_income_paise=user.monthly_income_paise,
            monthly_savings_target_paise=user.monthly_savings_target_paise,
            spent_so_far_paise=totals.net_spent_paise,
            recurring_still_due_paise=totals.recurring_still_due_paise,
            saved_this_cycle_paise=totals.saved_paise,
            income_received_this_cycle_paise=totals.income_received_paise,
            cycle=cycle,
        )
        budgets_overview = BudgetService(self.db).get_overview(user, ref_date=as_of, totals=totals)
        budget_by_cat = {b.category_id: b for b in budgets_overview.categories}
        goals_summary = GoalService(self.db).get_summary(user, ref_date=as_of)

        cats = self.categories.list_for_user(user.id)
        cats_by_id = {c.id: c for c in cats}
        other_cat = next((c for c in cats if c.slug == "other"), None)

        # Category breakdown (net expense spending only — refunds deducted, transfers/savings out).
        breakdown: list[CategoryBreakdownItem] = []
        denom = max(1, sum(totals.spent_by_category.values()))
        for cat_id, spent in totals.spent_by_category.items():
            if spent <= 0:
                continue
            cat = cats_by_id.get(cat_id) or other_cat
            if cat is None or cat.category_type != "expense":
                continue
            b_row = budget_by_cat.get(cat.id)
            breakdown.append(
                CategoryBreakdownItem(
                    category_id=cat.id,
                    category_slug=cat.slug,
                    category_name=cat.name,
                    category_color=cat.color_hex,
                    category_icon=cat.icon_name,
                    spent_paise=spent,
                    share_pct=round((spent / denom) * 100, 1),
                    budget_limit_paise=b_row.limit_paise if b_row else None,
                    alert_level=b_row.alert_level if b_row else "ok",
                )
            )
        breakdown.sort(key=lambda item: item.spent_paise, reverse=True)

        # Daily trend via SQL GROUP BY (never loads 10k rows into Python).
        end_bound = min(as_of, cycle.end)
        daily_rows = self.db.execute(
            select(
                Transaction.tx_date,
                Transaction.tx_kind,
                func.coalesce(func.sum(Transaction.amount_paise), 0),
            )
            .where(
                Transaction.user_id == user.id,
                Transaction.deleted_at.is_(None),
                Transaction.tx_date >= cycle.start,
                Transaction.tx_date <= end_bound,
                Transaction.tx_kind.in_(["expense", "refund"]),
            )
            .group_by(Transaction.tx_date, Transaction.tx_kind)
        ).all()

        net_by_day: dict[date, int] = {}
        for day, tx_kind, raw_sum in daily_rows:
            amt = int(raw_sum or 0)
            net_by_day[day] = net_by_day.get(day, 0) + (amt if tx_kind == "expense" else -amt)

        trend: list[DailyTrendPoint] = []
        running = 0
        cursor = cycle.start
        while cursor <= end_bound:
            day_spent = max(0, net_by_day.get(cursor, 0))
            running += day_spent
            trend.append(
                DailyTrendPoint(
                    date=cursor.isoformat(),
                    day_label=cursor.strftime("%d %b"),
                    spent_paise=day_spent,
                    cumulative_spent_paise=running,
                )
            )
            cursor += timedelta(days=1)

        recent_rows = list(
            self.db.scalars(
                select(Transaction)
                .where(Transaction.user_id == user.id, Transaction.deleted_at.is_(None))
                .order_by(
                    Transaction.tx_date.desc(),
                    Transaction.created_at.desc(),
                    Transaction.id.desc(),
                )
                .limit(8)
            ).all()
        )
        recent = [to_transaction_response(r, cats_by_id, other_cat) for r in recent_rows]

        needs_review_count = int(
            self.db.scalar(
                select(func.count(Transaction.id)).where(
                    Transaction.user_id == user.id,
                    Transaction.deleted_at.is_(None),
                    Transaction.needs_review.is_(True),
                )
            )
            or 0
        )
        total_tx_count = int(
            self.db.scalar(
                select(func.count(Transaction.id)).where(
                    Transaction.user_id == user.id,
                    Transaction.deleted_at.is_(None),
                )
            )
            or 0
        )

        forecast_summary = ForecastService(self.db).get_forecast(user, ref_date=as_of)
        insights_overview = InsightService(self.db).refresh_and_list(
            user, cycle=cycle, precomputed_forecast=forecast_summary
        )

        return DashboardResponse(
            cycle=cycle_to_summary(cycle),
            safe_to_spend=safe,
            spent_vs_budget=budgets_overview,
            category_breakdown=breakdown,
            daily_trend=trend,
            goals_summary=goals_summary,
            recent_transactions=recent,
            needs_review_count=needs_review_count,
            total_transactions_count=total_tx_count,
            forecast_summary=forecast_summary,
            top_insights=insights_overview.items[:3],
        )
