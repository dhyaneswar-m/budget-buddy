"""Pydantic v2 schemas for Phase 4 (dashboard, safe-to-spend, budgets, goals, demo)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.auth import CycleSummary
from app.schemas.finance import TransactionResponse
from app.schemas.phase5 import ForecastResponse, InsightResponse

AlertLevel = Literal["ok", "watch_80", "over_100"]
SafeToSpendStatus = Literal["ok", "zero", "shortfall", "income_unset"]
GoalStatus = Literal["active", "achieved", "paused"]


# --- Safe to Spend ---


class SafeToSpendResponse(BaseModel):
    status: SafeToSpendStatus
    safe_today_paise: int
    available_paise: int
    shortfall_paise: int
    monthly_income_paise: int
    monthly_savings_target_paise: int
    spent_so_far_paise: int
    recurring_still_due_paise: int
    saved_this_cycle_paise: int
    income_received_this_cycle_paise: int
    days_remaining_incl_today: int
    cycle: CycleSummary
    explanation: dict[str, Any]


# --- Budgets ---


class BudgetItemInput(BaseModel):
    category_id: str
    limit_paise: int = Field(gt=0)


class BudgetsUpsertRequest(BaseModel):
    period_month: str = Field(default="default", pattern=r"^(default|\d{4}-\d{2})$")
    monthly_total_budget_paise: int | None = Field(default=None, ge=0)
    items: list[BudgetItemInput] = Field(default_factory=list)


class BudgetRowResponse(BaseModel):
    id: str
    category_id: str
    category_slug: str
    category_name: str
    category_color: str
    period_month: str
    limit_paise: int
    spent_paise: int
    remaining_paise: int
    percent_used: float
    alert_level: AlertLevel
    alert_80_dismissed: bool
    alert_100_dismissed: bool


class BudgetsOverviewResponse(BaseModel):
    cycle: CycleSummary
    monthly_total_budget_paise: int | None
    total_spent_paise: int
    total_remaining_paise: int | None
    total_percent_used: float | None
    total_alert_level: AlertLevel
    categories: list[BudgetRowResponse]
    active_alerts: list[BudgetRowResponse]


class DismissAlertRequest(BaseModel):
    level: Literal["80", "100"]


# --- Goals ---


class GoalCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    target_paise: int = Field(gt=0)
    current_paise: int = Field(default=0, ge=0)
    target_date: date | None = None
    priority: int = Field(default=1, ge=1, le=5)


class GoalUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    target_paise: int | None = Field(default=None, gt=0)
    current_paise: int | None = Field(default=None, ge=0)
    target_date: date | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    status: GoalStatus | None = None


class GoalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    target_paise: int
    current_paise: int
    remaining_paise: int
    progress_pct: float
    target_date: date | None
    months_remaining: int | None
    required_monthly_paise: int | None
    priority: int
    status: GoalStatus
    created_at: datetime
    updated_at: datetime


class GoalsSummaryResponse(BaseModel):
    items: list[GoalResponse]
    monthly_savings_target_paise: int
    total_required_monthly_paise: int
    monthly_gap_paise: int  # >0 means active goals need more than monthly savings target


# --- Dashboard ---


class CategoryBreakdownItem(BaseModel):
    category_id: str
    category_slug: str
    category_name: str
    category_color: str
    category_icon: str
    spent_paise: int
    share_pct: float
    budget_limit_paise: int | None = None
    alert_level: AlertLevel = "ok"


class DailyTrendPoint(BaseModel):
    date: str
    day_label: str
    spent_paise: int
    cumulative_spent_paise: int


class DashboardResponse(BaseModel):
    cycle: CycleSummary
    safe_to_spend: SafeToSpendResponse
    spent_vs_budget: BudgetsOverviewResponse
    category_breakdown: list[CategoryBreakdownItem]
    daily_trend: list[DailyTrendPoint]
    goals_summary: GoalsSummaryResponse
    recent_transactions: list[TransactionResponse]
    needs_review_count: int
    total_transactions_count: int
    forecast_summary: ForecastResponse | None = None
    top_insights: list[InsightResponse] = Field(default_factory=list)
