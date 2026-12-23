import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  CalendarDays,
  CheckCircle2,
  HelpCircle,
  Lightbulb,
  Sparkles,
  Target,
  TrendingUp,
} from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";
import {
  Area,
  AreaChart,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { WhySheet } from "@/components/explain/WhySheet";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/primitives";
import { useAuth } from "@/features/auth/AuthProvider";
import { financeApi, type TransactionItem } from "@/lib/financeApi";
import { formatInr, formatShortDate } from "@/lib/format";
import { mlApi, type ExplanationPayload } from "@/lib/mlApi";
import { phase4Api } from "@/lib/phase4Api";

export function HomePage() {
  const { session } = useAuth();
  const queryClient = useQueryClient();
  const dashQuery = useQuery({
    queryKey: ["dashboard"],
    queryFn: phase4Api.getDashboard,
  });
  const catsQuery = useQuery({
    queryKey: ["categories"],
    queryFn: financeApi.listCategories,
  });

  const [whyState, setWhyState] = React.useState<{
    open: boolean;
    title: string;
    merchantText?: string;
    explanation: ExplanationPayload | null;
    tx?: TransactionItem;
  }>({ open: false, title: "", explanation: null });

  if (!session) return null;

  if (dashQuery.isLoading) {
    return (
      <div className="space-y-4">
        <Card className="h-40 animate-pulse bg-[var(--surface-muted)]" />
        <div className="grid gap-4 md:grid-cols-2">
          <Card className="h-64 animate-pulse bg-[var(--surface-muted)]" />
          <Card className="h-64 animate-pulse bg-[var(--surface-muted)]" />
        </div>
      </div>
    );
  }
  if (dashQuery.isError || !dashQuery.data) {
    return (
      <Card className="py-10 text-center space-y-3 text-sm text-[var(--danger)]">
        <div>Could not load your dashboard.</div>
        <Button variant="outline" size="sm" onClick={() => void dashQuery.refetch()}>
          Retry
        </Button>
      </Card>
    );
  }

  const d = dashQuery.data;
  const sts = d.safe_to_spend;
  const svb = d.spent_vs_budget;
  const isShortfall = sts.status === "shortfall";
  const incomeUnset = sts.status === "income_unset";

  const donutData = d.category_breakdown.map((item) => ({
    name: item.category_name,
    value: item.spent_paise / 100,
    spentPaise: item.spent_paise,
    sharePct: item.share_pct,
    color: item.category_color,
  }));

  const trendData = d.daily_trend.map((pt) => ({
    day: formatShortDate(pt.date),
    spent: pt.spent_paise / 100,
    spentPaise: pt.spent_paise,
  }));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Hi, {session.user.display_name}</h1>
          <p className="text-xs sm:text-sm text-[var(--text-muted)] flex items-center gap-1.5 tabular-nums">
            <CalendarDays className="h-3.5 w-3.5 text-[var(--accent)]" aria-hidden="true" />
            {d.cycle.label} · {d.cycle.days_remaining_incl_today} day(s) left (incl. today)
          </p>
        </div>
        {d.needs_review_count > 0 && (
          <Link
            to="/transactions"
            className="inline-flex items-center gap-1.5 rounded-full bg-[var(--warning-soft)] px-3 py-1.5 text-xs font-medium text-[var(--warning)]"
          >
            <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
            {d.needs_review_count} low-confidence item(s) to review
          </Link>
        )}
      </div>

      {/* HERO: Safe to Spend Today (largest element on dashboard) */}
      <Card
        className={`space-y-3 ${
          isShortfall
            ? "border-[var(--danger)]/40 bg-[var(--danger-soft)]/70"
            : "border-[var(--accent)]/35 bg-[var(--accent-soft)]/55"
        }`}
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
              Safe to spend today
            </div>
            <div
              className={`text-4xl sm:text-5xl font-bold font-mono tabular-nums tracking-tight ${
                isShortfall ? "text-[var(--danger)]" : "text-[var(--text)]"
              }`}
            >
              {incomeUnset ? "—" : formatInr(sts.safe_today_paise)}
            </div>
            <p className="text-xs sm:text-sm text-[var(--text-muted)] max-w-xl">
              {incomeUnset
                ? "Set your monthly income so Budget Buddy can compute your daily allowance."
                : isShortfall
                  ? `Overallocated by ${formatInr(sts.shortfall_paise)} this cycle.`
                  : `${formatInr(sts.available_paise)} left after savings goal & bills across ${sts.days_remaining_incl_today} day(s).`}
            </p>
          </div>
          <div className="flex gap-2">
            {incomeUnset ? (
              <Link
                to="/onboarding"
                className="inline-flex h-10 items-center justify-center rounded-lg bg-[var(--accent)] px-4 text-sm font-medium text-[var(--accent-fg)]"
              >
                Finish setup
              </Link>
            ) : (
              <Button
                variant="outline"
                onClick={() =>
                  setWhyState({
                    open: true,
                    title: `Why ${formatInr(sts.safe_today_paise)} safe today?`,
                    explanation: sts.explanation,
                  })
                }
              >
                <Sparkles className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
                Why {formatInr(sts.safe_today_paise)}?
              </Button>
            )}
          </div>
        </div>
        {!incomeUnset && sts.saved_this_cycle_paise > 0 && (
          <div className="text-xs text-[var(--text-muted)] tabular-nums">
            Savings moved this cycle: <strong>{formatInr(sts.saved_this_cycle_paise)}</strong>{" "}
            (excluded from spending) · Income received:{" "}
            <strong>{formatInr(sts.income_received_this_cycle_paise)}</strong>
          </div>
        )}
      </Card>

      {/* Spent vs Budget */}
      <Card className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-sm font-semibold">Spent vs Budget</div>
          <Link to="/budgets" className="text-xs font-medium text-[var(--accent)] hover:underline">
            Manage budgets →
          </Link>
        </div>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="text-2xl font-semibold font-mono tabular-nums">
            {formatInr(svb.total_spent_paise)}
            {svb.monthly_total_budget_paise ? (
              <span className="text-sm font-normal text-[var(--text-muted)]">
                {" "}
                / {formatInr(svb.monthly_total_budget_paise)}
              </span>
            ) : null}
          </div>
          {svb.monthly_total_budget_paise && svb.total_percent_used !== null && (
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ${
                svb.total_alert_level === "over_100"
                  ? "bg-[var(--danger-soft)] text-[var(--danger)]"
                  : svb.total_alert_level === "watch_80"
                    ? "bg-[var(--warning-soft)] text-[var(--warning)]"
                    : "bg-[var(--success-soft)] text-[var(--success)]"
              }`}
            >
              {svb.total_alert_level === "over_100" ? (
                <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
              ) : svb.total_alert_level === "watch_80" ? (
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              {svb.total_percent_used}% used
            </span>
          )}
        </div>
        {svb.monthly_total_budget_paise && svb.total_percent_used !== null && (
          <div className="h-3 rounded-full bg-[var(--surface-muted)] overflow-hidden">
            <div
              className={`h-full rounded-full ${
                svb.total_alert_level === "over_100"
                  ? "bg-[var(--danger)]"
                  : svb.total_alert_level === "watch_80"
                    ? "bg-[var(--warning)]"
                    : "bg-[var(--accent)]"
              }`}
              style={{ width: `${Math.min(100, svb.total_percent_used)}%` }}
            />
          </div>
        )}
        {svb.active_alerts.length > 0 && (
          <div className="flex flex-wrap gap-2 pt-1">
            {svb.active_alerts.slice(0, 3).map((a) => (
              <span
                key={a.id}
                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium ${
                  a.alert_level === "over_100"
                    ? "bg-[var(--danger-soft)] text-[var(--danger)]"
                    : "bg-[var(--warning-soft)] text-[var(--warning)]"
                }`}
              >
                {a.alert_level === "over_100" ? (
                  <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
                ) : (
                  <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                {a.category_name}: {a.percent_used}%
              </span>
            ))}
          </div>
        )}
      </Card>

      {/* Month-end Forecast & Top 3 Insights (answers Q3 & Q4 within 10s!) */}
      {(d.forecast_summary || (d.top_insights && d.top_insights.length > 0)) && (
        <div className="grid gap-4 lg:grid-cols-2">
          {d.forecast_summary && (
            <Card
              className={`space-y-3 ${
                d.forecast_summary.will_overshoot
                  ? "border-[var(--danger)]/40 bg-[var(--danger-soft)]/35"
                  : ""
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-base font-semibold flex items-center gap-1.5">
                  <TrendingUp className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
                  Month-end forecast
                </h2>
                <div className="flex flex-wrap gap-1.5">
                  {d.forecast_summary.is_rough_estimate && (
                    <span className="rounded-full bg-[var(--warning-soft)] px-2 py-0.5 text-[10px] font-medium text-[var(--warning)]">
                      Rough estimate
                    </span>
                  )}
                  {!d.forecast_summary.is_rough_estimate &&
                    d.forecast_summary.is_low_confidence && (
                      <span className="rounded-full bg-[var(--warning-soft)] px-2 py-0.5 text-[10px] font-medium text-[var(--warning)]">
                        Low confidence
                      </span>
                    )}
                </div>
              </div>
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <div className="text-2xl sm:text-3xl font-bold font-mono tabular-nums">
                  {formatInr(d.forecast_summary.forecast_paise)}
                </div>
                {d.forecast_summary.will_overshoot !== null &&
                  d.forecast_summary.projected_delta_vs_budget_paise !== null && (
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-medium tabular-nums ${
                        d.forecast_summary.will_overshoot
                          ? "bg-[var(--danger-soft)] text-[var(--danger)]"
                          : "bg-[var(--success-soft)] text-[var(--success)]"
                      }`}
                    >
                      {d.forecast_summary.will_overshoot
                        ? `+${formatInr(d.forecast_summary.projected_delta_vs_budget_paise)} over budget`
                        : `${formatInr(-d.forecast_summary.projected_delta_vs_budget_paise)} under budget`}
                    </span>
                  )}
              </div>
              <p className="text-xs text-[var(--text-muted)] tabular-nums">
                Likely range: {formatInr(d.forecast_summary.range_low_paise)} –{" "}
                {formatInr(d.forecast_summary.range_high_paise)}
              </p>
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    setWhyState({
                      open: true,
                      title: `Why ${formatInr(d.forecast_summary?.forecast_paise ?? 0)} forecast?`,
                      explanation: d.forecast_summary?.explanation ?? null,
                    })
                  }
                >
                  <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" aria-hidden="true" />
                  Why forecast?
                </Button>
                <Link
                  to="/insights?tab=whatif"
                  className="inline-flex h-8 items-center rounded-lg bg-[var(--surface-muted)] px-3 text-xs font-medium hover:text-[var(--accent)]"
                >
                  Try what-if →
                </Link>
              </div>
            </Card>
          )}

          {d.top_insights && d.top_insights.length > 0 && (
            <Card className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-base font-semibold flex items-center gap-1.5">
                  <Lightbulb className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
                  Top insights
                </h2>
                <Link to="/insights" className="text-xs text-[var(--accent)] hover:underline">
                  See all →
                </Link>
              </div>
              <div className="space-y-2.5">
                {d.top_insights.map((ins) => (
                  <div
                    key={ins.id}
                    className="rounded-xl bg-[var(--surface-muted)]/70 p-2.5 space-y-1 text-xs"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="font-semibold text-[var(--text)]">{ins.title}</span>
                      <button
                        type="button"
                        onClick={() =>
                          setWhyState({
                            open: true,
                            title: `Why: ${ins.title}`,
                            explanation: ins.explanation_json,
                          })
                        }
                        className="underline text-[11px] text-[var(--accent)] shrink-0 cursor-pointer"
                      >
                        Why?
                      </button>
                    </div>
                    <p className="text-[var(--text-muted)] leading-snug">{ins.summary_template}</p>
                  </div>
                ))}
              </div>
            </Card>
          )}
        </div>
      )}

      {/* Charts: Category Breakdown & Daily Trend */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="space-y-3">
          <h2 className="text-base font-semibold">Where your money went</h2>
          {donutData.length === 0 ? (
            <div className="py-12 text-center text-sm text-[var(--text-muted)]">
              No spending recorded yet in this cycle.{" "}
              <Link to="/add" className="text-[var(--accent)] underline">
                Add a transaction
              </Link>
              .
            </div>
          ) : (
            <div className="flex flex-col gap-3">
              <div
                className="h-48 w-full"
                role="img"
                aria-label={`Category spending donut chart: ${d.category_breakdown
                  .slice(0, 5)
                  .map((i) => `${i.category_name} ${i.share_pct}%`)
                  .join(", ")}`}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={donutData}
                      dataKey="value"
                      nameKey="name"
                      innerRadius={48}
                      outerRadius={78}
                      paddingAngle={2}
                      stroke="var(--surface)"
                      strokeWidth={2}
                      isAnimationActive={false}
                    >
                      {donutData.map((entry) => (
                        <Cell key={entry.name} fill={entry.color} />
                      ))}
                    </Pie>
                    <Tooltip
                      formatter={(_v, _n, item) => [
                        formatInr((item.payload as { spentPaise: number }).spentPaise),
                        (item.payload as { name: string }).name,
                      ]}
                    />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <ul className="space-y-1.5 text-xs">
                {d.category_breakdown.slice(0, 6).map((item) => (
                  <li key={item.category_id} className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 min-w-0">
                      <span
                        className="h-2.5 w-2.5 rounded-full shrink-0"
                        style={{ backgroundColor: item.category_color }}
                        aria-hidden="true"
                      />
                      <span>{item.category_name}</span>
                    </span>
                    <span className="font-mono tabular-nums shrink-0">
                      {formatInr(item.spent_paise)} ({item.share_pct}%)
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>

        <Card className="space-y-3">
          <h2 className="text-base font-semibold">Daily spending trend</h2>
          {trendData.length === 0 ? (
            <div className="py-12 text-center text-sm text-[var(--text-muted)]">
              No daily trend data yet.
            </div>
          ) : (
            <div
              className="h-56 w-full"
              role="img"
              aria-label={`Daily spending trend chart across ${trendData.length} day(s) of ${d.cycle.label}`}
            >
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={trendData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                  <XAxis dataKey="day" tick={{ fontSize: 10 }} minTickGap={16} />
                  <YAxis tick={{ fontSize: 10 }} width={46} tickFormatter={(v) => `₹${v}`} />
                  <Tooltip
                    formatter={(_v, _n, item) => [
                      formatInr((item.payload as { spentPaise: number }).spentPaise),
                      "Spent",
                    ]}
                  />
                  <Area
                    type="monotone"
                    dataKey="spent"
                    stroke="var(--accent)"
                    fill="var(--accent)"
                    fillOpacity={0.18}
                    strokeWidth={2}
                    isAnimationActive={false}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>
      </div>

      {/* Goals snapshot & Recent transactions */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="space-y-3 lg:col-span-1">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold flex items-center gap-1.5">
              <Target className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
              Goals
            </h2>
            <Link to="/goals" className="text-xs text-[var(--accent)] hover:underline">
              View all →
            </Link>
          </div>
          {d.goals_summary.items.length === 0 ? (
            <p className="text-xs text-[var(--text-muted)]">
              No savings goals yet. Set one to calculate your required monthly pace.
            </p>
          ) : (
            <div className="space-y-3">
              {d.goals_summary.items.slice(0, 3).map((g) => (
                <div key={g.id} className="space-y-1 text-xs">
                  <div className="flex justify-between font-medium">
                    <span className="truncate">{g.name}</span>
                    <span className="font-mono tabular-nums">{g.progress_pct}%</span>
                  </div>
                  <div className="h-2 rounded-full bg-[var(--surface-muted)] overflow-hidden">
                    <div
                      className="h-full rounded-full bg-[var(--accent)]"
                      style={{ width: `${Math.min(100, g.progress_pct)}%` }}
                    />
                  </div>
                  <div className="text-[11px] text-[var(--text-muted)] tabular-nums">
                    {formatInr(g.current_paise)} / {formatInr(g.target_paise)}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card className="space-y-3 lg:col-span-2">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">Recent transactions</h2>
            <Link
              to="/transactions"
              className="text-xs text-[var(--accent)] hover:underline inline-flex items-center gap-1"
            >
              See all ({d.total_transactions_count})
              <ArrowRight className="h-3 w-3" aria-hidden="true" />
            </Link>
          </div>
          {d.recent_transactions.length === 0 ? (
            <p className="text-xs text-[var(--text-muted)]">
              No transactions yet. Use Add / Import to get started.
            </p>
          ) : (
            <div className="divide-y divide-[var(--border)]">
              {d.recent_transactions.map((tx) => {
                const isCredit = tx.direction === "credit";
                return (
                  <div
                    key={tx.id}
                    className="flex items-center justify-between gap-2 py-2.5 text-xs"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5 font-medium text-[var(--text)]">
                        <span
                          className="h-2 w-2 rounded-full shrink-0"
                          style={{ backgroundColor: tx.category_color }}
                          aria-hidden="true"
                        />
                        <span className="truncate">{tx.merchant_raw}</span>
                        {tx.needs_review && (
                          <span className="rounded bg-[var(--danger-soft)] px-1.5 py-0.5 text-[10px] text-[var(--danger)]">
                            Review
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-[var(--text-muted)] tabular-nums">
                        {formatShortDate(tx.tx_date)} · {tx.category_name}
                      </div>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      {tx.explanation_json && (
                        <button
                          type="button"
                          onClick={() =>
                            setWhyState({
                              open: true,
                              title: `Why "${tx.category_name}" for ${tx.merchant_raw}?`,
                              merchantText: tx.merchant_raw,
                              explanation: tx.explanation_json,
                              tx,
                            })
                          }
                          className="underline text-[11px] text-[var(--text-muted)] hover:text-[var(--text)] cursor-pointer"
                        >
                          Why?
                        </button>
                      )}
                      <span
                        className={`font-mono font-semibold tabular-nums ${
                          isCredit ? "text-[var(--success)]" : "text-[var(--text)]"
                        }`}
                      >
                        {isCredit ? "+" : "-"}
                        {formatInr(tx.amount_paise)}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Card>
      </div>

      <WhySheet
        open={whyState.open}
        title={whyState.title}
        merchantText={whyState.merchantText}
        explanation={whyState.explanation}
        categories={whyState.tx ? catsQuery.data : undefined}
        onClose={() => setWhyState((prev) => ({ ...prev, open: false }))}
        onCorrect={
          whyState.tx
            ? async (catId) => {
                if (!whyState.tx) return;
                await mlApi.submitFeedback({
                  transaction_id: whyState.tx.id,
                  merchant_raw: whyState.tx.merchant_raw,
                  corrected_category_id: catId,
                  apply_to_existing: true,
                });
                void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
                void queryClient.invalidateQueries({ queryKey: ["transactions"] });
              }
            : undefined
        }
      />
    </div>
  );
}
