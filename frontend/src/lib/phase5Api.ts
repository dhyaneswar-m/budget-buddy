/**
 * Typed API helpers for Phase 5:
 * recurring payments, month-end forecast, anomalies, insights, and what-if simulator.
 */

import { apiFetch } from "./api";
import type { CycleSummary } from "./api";
import type { ExplanationPayload } from "./mlApi";

export type RecurringStatus = "suggested" | "confirmed" | "rejected";

export interface RecurringPaymentItem {
  id: string;
  category_id: string | null;
  category_name: string;
  category_color: string;
  merchant_display: string;
  merchant_normalized: string;
  expected_amount_paise: number;
  cadence: "weekly" | "biweekly" | "monthly" | "quarterly" | "yearly";
  interval_days: number;
  last_paid_date: string;
  next_expected_date: string;
  annual_cost_paise: number;
  status: RecurringStatus;
  already_paid_this_cycle: boolean;
  still_due_this_cycle_paise: number;
  evidence_json: {
    occurrence_count?: number;
    dates?: string[];
    median_gap_days?: number;
    max_amount_deviation_pct?: number;
  };
  explanation_json: ExplanationPayload;
}

export interface RecurringListResponse {
  cycle: CycleSummary;
  items: RecurringPaymentItem[];
  confirmed_still_due_paise: number;
  confirmed_monthly_equivalent_paise: number;
  confirmed_annual_total_paise: number;
  suggested_count: number;
  newly_detected_count: number;
}

export interface ForecastBacktestPoint {
  cycle_key: string;
  snapshot_date: string;
  days_elapsed: number;
  actual_total_paise: number;
  model_forecast_paise: number;
  baseline_forecast_paise: number;
  model_abs_error_paise: number;
  baseline_abs_error_paise: number;
}

export interface ForecastResponse {
  cycle: CycleSummary;
  as_of: string;
  spent_so_far_paise: number;
  recurring_still_due_paise: number;
  projected_variable_remaining_paise: number;
  daily_variable_rate_paise: number;
  this_cycle_variable_rate_paise: number;
  prior_90d_variable_rate_paise: number | null;
  current_month_weight: number;
  days_elapsed_incl_today: number;
  days_remaining_after_today: number;
  forecast_paise: number;
  range_low_paise: number;
  range_high_paise: number;
  is_rough_estimate: boolean;
  is_low_confidence?: boolean;
  budget_limit_paise: number | null;
  projected_delta_vs_budget_paise: number | null;
  will_overshoot: boolean | null;
  excluded_one_offs: Array<{
    transaction_id: string;
    merchant_raw: string;
    tx_date: string;
    amount_paise: number;
    reason: string;
  }>;
  excluded_recurring_merchants: string[];
  category_rates: Array<{
    category_slug: string;
    category_name: string;
    category_color: string;
    daily_rate_paise: number;
    share_pct: number;
    this_cycle_variable_paise: number;
  }>;
  backtest: {
    evaluated_points: number;
    completed_cycles_used: number;
    model_mae_paise: number | null;
    baseline_mae_paise: number | null;
    model_mape_pct: number | null;
    baseline_mape_pct: number | null;
    baseline_name: string;
    baseline_wins: boolean | null;
    points: ForecastBacktestPoint[];
  };
  explanation: ExplanationPayload;
}

export interface SimulateRequest {
  category_pct_changes: Record<string, number>;
  paused_recurring_ids: string[];
  extra_monthly_savings_paise: number;
}

export interface SimulateResponse {
  baseline: ForecastResponse;
  simulated: ForecastResponse;
  monthly_savings_delta_paise: number;
  baseline_safe_today_paise: number;
  simulated_safe_today_paise: number;
  goal_impacts: Array<{
    goal_id: string;
    goal_name: string;
    remaining_paise: number;
    baseline_months: number | null;
    simulated_months: number | null;
    months_saved: number | null;
  }>;
  explanation: ExplanationPayload;
}

export interface AnomalyItem {
  transaction_id: string;
  tx_date: string;
  merchant_raw: string;
  category_id: string | null;
  category_name: string;
  category_color: string;
  amount_paise: number;
  typical_median_paise: number;
  mad_paise: number;
  ratio_to_typical: number;
  modified_z_score: number | null;
  used_fallback: boolean;
  headline: string;
  explanation: ExplanationPayload;
}

export interface AnomaliesListResponse {
  items: AnomalyItem[];
  skipped_low_history_categories: string[];
}

export interface InsightItem {
  id: string;
  cycle_key: string;
  insight_type: string;
  title: string;
  summary_template: string;
  comparison_period: string;
  impact_paise: number;
  confidence: "high" | "medium" | "low";
  action_label: string;
  action_target: string;
  status: "active" | "dismissed" | "acted";
  explanation_json: ExplanationPayload;
  generated_at: string;
}

export interface InsightsOverviewResponse {
  cycle: CycleSummary;
  items: InsightItem[];
  anomalies: AnomaliesListResponse;
}

export const phase5Api = {
  listRecurring: () => apiFetch<RecurringListResponse>("/recurring"),
  detectRecurring: () => apiFetch<RecurringListResponse>("/recurring/detect", { method: "POST" }),
  updateRecurringStatus: (recId: string, status: "confirmed" | "rejected") =>
    apiFetch<RecurringPaymentItem>(`/recurring/${recId}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  getForecast: () => apiFetch<ForecastResponse>("/forecast"),
  simulate: (payload: SimulateRequest) =>
    apiFetch<SimulateResponse>("/simulate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listAnomalies: () => apiFetch<AnomaliesListResponse>("/anomalies"),
  dismissAnomaly: (txId: string) => apiFetch(`/anomalies/${txId}/dismiss`, { method: "POST" }),
  listInsights: () => apiFetch<InsightsOverviewResponse>("/insights"),
  dismissInsight: (insightId: string) =>
    apiFetch(`/insights/${insightId}/dismiss`, { method: "POST" }),
};
