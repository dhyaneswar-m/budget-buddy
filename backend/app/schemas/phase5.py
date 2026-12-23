"""Pydantic v2 schemas for Phase 5 (recurring, forecast, anomalies, insights, what-if)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.auth import CycleSummary

RecurringStatus = Literal["suggested", "confirmed", "rejected"]
RecurringCadence = Literal["weekly", "biweekly", "monthly", "quarterly", "yearly"]


# --- Recurring payments ---


class RecurringPaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    category_id: str | None
    category_name: str
    category_color: str
    merchant_display: str
    merchant_normalized: str
    expected_amount_paise: int
    cadence: RecurringCadence
    interval_days: int
    last_paid_date: date
    next_expected_date: date
    annual_cost_paise: int
    status: RecurringStatus
    already_paid_this_cycle: bool
    still_due_this_cycle_paise: int
    evidence_json: dict[str, Any]
    explanation_json: dict[str, Any]


class RecurringListResponse(BaseModel):
    cycle: CycleSummary
    items: list[RecurringPaymentResponse]
    confirmed_still_due_paise: int
    confirmed_monthly_equivalent_paise: int
    confirmed_annual_total_paise: int
    suggested_count: int
    newly_detected_count: int = 0


class RecurringStatusUpdateRequest(BaseModel):
    status: Literal["confirmed", "rejected"]


# --- Forecast & Backtest ---


class ForecastBacktestPoint(BaseModel):
    cycle_key: str
    snapshot_date: date
    days_elapsed: int
    actual_total_paise: int
    model_forecast_paise: int
    baseline_forecast_paise: int
    model_abs_error_paise: int
    baseline_abs_error_paise: int


class ForecastBacktestSummary(BaseModel):
    evaluated_points: int
    completed_cycles_used: int
    model_mae_paise: int | None
    baseline_mae_paise: int | None
    model_mape_pct: float | None
    baseline_mape_pct: float | None
    baseline_name: str
    baseline_wins: bool | None
    points: list[ForecastBacktestPoint]


class OneOffExcludedItem(BaseModel):
    transaction_id: str
    merchant_raw: str
    tx_date: date
    amount_paise: int
    reason: str


class ForecastCategoryRate(BaseModel):
    category_slug: str
    category_name: str
    category_color: str
    daily_rate_paise: int
    share_pct: float
    this_cycle_variable_paise: int


class ForecastResponse(BaseModel):
    cycle: CycleSummary
    as_of: date
    spent_so_far_paise: int
    recurring_still_due_paise: int
    projected_variable_remaining_paise: int
    daily_variable_rate_paise: int
    this_cycle_variable_rate_paise: int
    prior_90d_variable_rate_paise: int | None
    current_month_weight: float
    days_elapsed_incl_today: int
    days_remaining_after_today: int
    forecast_paise: int
    range_low_paise: int
    range_high_paise: int
    is_rough_estimate: bool
    is_low_confidence: bool = False
    budget_limit_paise: int | None
    projected_delta_vs_budget_paise: int | None
    will_overshoot: bool | None
    excluded_one_offs: list[OneOffExcludedItem]
    excluded_recurring_merchants: list[str]
    category_rates: list[ForecastCategoryRate]
    backtest: ForecastBacktestSummary
    explanation: dict[str, Any]


# --- What-If Simulator ---


class SimulateRequest(BaseModel):
    # Mapping category_slug -> percent change (-100 to +100). E.g. -30 cuts Food by 30%.
    category_pct_changes: dict[str, float] = Field(default_factory=dict)
    paused_recurring_ids: list[str] = Field(default_factory=list)
    extra_monthly_savings_paise: int = Field(default=0, ge=0)


class SimulatedGoalImpact(BaseModel):
    goal_id: str
    goal_name: str
    remaining_paise: int
    baseline_months: int | None
    simulated_months: int | None
    months_saved: int | None


class SimulateResponse(BaseModel):
    baseline: ForecastResponse
    simulated: ForecastResponse
    monthly_savings_delta_paise: int
    baseline_safe_today_paise: int
    simulated_safe_today_paise: int
    goal_impacts: list[SimulatedGoalImpact]
    explanation: dict[str, Any]


# --- Anomalies ---


class AnomalyItemResponse(BaseModel):
    transaction_id: str
    tx_date: date
    merchant_raw: str
    category_id: str | None
    category_name: str
    category_color: str
    amount_paise: int
    typical_median_paise: int
    mad_paise: int
    ratio_to_typical: float
    modified_z_score: float | None
    used_fallback: bool
    headline: str
    explanation: dict[str, Any]


class AnomaliesListResponse(BaseModel):
    items: list[AnomalyItemResponse]
    skipped_low_history_categories: list[str]


# --- Insights ---


class InsightResponse(BaseModel):
    id: str
    cycle_key: str
    insight_type: str
    title: str
    summary_template: str
    comparison_period: str
    impact_paise: int
    confidence: Literal["high", "medium", "low"]
    action_label: str
    action_target: str
    status: Literal["active", "dismissed", "acted"]
    explanation_json: dict[str, Any]
    generated_at: datetime


class InsightsOverviewResponse(BaseModel):
    cycle: CycleSummary
    items: list[InsightResponse]
    anomalies: AnomaliesListResponse
