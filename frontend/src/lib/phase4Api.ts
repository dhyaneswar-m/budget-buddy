/**
 * Typed API helpers for Phase 4 (Dashboard, Safe-to-Spend, Budgets, Goals, Demo).
 */

import { apiFetch, type AuthSessionResponse, type CycleSummary } from "./api";
import type { TransactionItem } from "./financeApi";
import type { ExplanationPayload } from "./mlApi";
import type { ForecastResponse, InsightItem } from "./phase5Api";

export type AlertLevel = "ok" | "watch_80" | "over_100";
export type SafeToSpendStatus = "ok" | "zero" | "shortfall" | "income_unset";
export type GoalStatus = "active" | "achieved" | "paused";

export interface SafeToSpendData {
  status: SafeToSpendStatus;
  safe_today_paise: number;
  available_paise: number;
  shortfall_paise: number;
  monthly_income_paise: number;
  monthly_savings_target_paise: number;
  spent_so_far_paise: number;
  recurring_still_due_paise: number;
  saved_this_cycle_paise: number;
  income_received_this_cycle_paise: number;
  days_remaining_incl_today: number;
  cycle: CycleSummary;
  explanation: ExplanationPayload;
}

export interface BudgetRow {
  id: string;
  category_id: string;
  category_slug: string;
  category_name: string;
  category_color: string;
  period_month: string;
  limit_paise: number;
  spent_paise: number;
  remaining_paise: number;
  percent_used: number;
  alert_level: AlertLevel;
  alert_80_dismissed: boolean;
  alert_100_dismissed: boolean;
}

export interface BudgetsOverview {
  cycle: CycleSummary;
  monthly_total_budget_paise: number | null;
  total_spent_paise: number;
  total_remaining_paise: number | null;
  total_percent_used: number | null;
  total_alert_level: AlertLevel;
  categories: BudgetRow[];
  active_alerts: BudgetRow[];
}

export interface GoalItem {
  id: string;
  name: string;
  target_paise: number;
  current_paise: number;
  remaining_paise: number;
  progress_pct: number;
  target_date: string | null;
  months_remaining: number | null;
  required_monthly_paise: number | null;
  priority: number;
  status: GoalStatus;
  created_at: string;
  updated_at: string;
}

export interface GoalsSummary {
  items: GoalItem[];
  monthly_savings_target_paise: number;
  total_required_monthly_paise: number;
  monthly_gap_paise: number;
}

export interface CategoryBreakdownItem {
  category_id: string;
  category_slug: string;
  category_name: string;
  category_color: string;
  category_icon: string;
  spent_paise: number;
  share_pct: number;
  budget_limit_paise: number | null;
  alert_level: AlertLevel;
}

export interface DailyTrendPoint {
  date: string;
  day_label: string;
  spent_paise: number;
  cumulative_spent_paise: number;
}

export interface DashboardData {
  cycle: CycleSummary;
  safe_to_spend: SafeToSpendData;
  spent_vs_budget: BudgetsOverview;
  category_breakdown: CategoryBreakdownItem[];
  daily_trend: DailyTrendPoint[];
  goals_summary: GoalsSummary;
  recent_transactions: TransactionItem[];
  needs_review_count: number;
  total_transactions_count: number;
  forecast_summary?: ForecastResponse | null;
  top_insights?: InsightItem[];
}

export const phase4Api = {
  startDemo: () => apiFetch<AuthSessionResponse>("/demo", { method: "POST" }),
  getDashboard: () => apiFetch<DashboardData>("/dashboard"),
  getBudgets: () => apiFetch<BudgetsOverview>("/budgets"),
  upsertBudgets: (payload: {
    period_month?: string;
    monthly_total_budget_paise?: number | null;
    items: Array<{ category_id: string; limit_paise: number }>;
  }) =>
    apiFetch<BudgetsOverview>("/budgets", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  dismissAlert: (budgetId: string, level: "80" | "100") =>
    apiFetch(`/budgets/${budgetId}/dismiss-alert`, {
      method: "POST",
      body: JSON.stringify({ level }),
    }),
  listGoals: () => apiFetch<GoalsSummary>("/goals"),
  createGoal: (payload: {
    name: string;
    target_paise: number;
    current_paise: number;
    target_date: string | null;
  }) =>
    apiFetch<GoalItem>("/goals", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateGoal: (id: string, payload: Record<string, unknown>) =>
    apiFetch<GoalItem>(`/goals/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteGoal: (id: string) => apiFetch(`/goals/${id}`, { method: "DELETE" }),
};
