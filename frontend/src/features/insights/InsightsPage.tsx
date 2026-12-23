import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Lightbulb,
  RefreshCw,
  Repeat,
  SlidersHorizontal,
  Sparkles,
  TrendingUp,
  X,
} from "lucide-react";
import * as React from "react";
import { Link, useSearchParams } from "react-router-dom";
import { WhySheet } from "@/components/explain/WhySheet";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/primitives";
import { formatInr, formatShortDate } from "@/lib/format";
import type { ExplanationPayload } from "@/lib/mlApi";
import { phase5Api, type SimulateResponse } from "@/lib/phase5Api";

type TabId = "insights" | "forecast" | "recurring" | "whatif" | "anomalies";

const TABS: Array<{ id: TabId; label: string; Icon: typeof Lightbulb }> = [
  { id: "insights", label: "Insights", Icon: Lightbulb },
  { id: "forecast", label: "Forecast", Icon: TrendingUp },
  { id: "recurring", label: "Recurring", Icon: Repeat },
  { id: "whatif", label: "What-If", Icon: SlidersHorizontal },
  { id: "anomalies", label: "Unusual", Icon: AlertTriangle },
];

export function InsightsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const rawTab = searchParams.get("tab") as TabId | null;
  const activeTab: TabId = TABS.some((t) => t.id === rawTab) ? (rawTab as TabId) : "insights";
  const setTab = (tab: TabId) => setSearchParams(tab === "insights" ? {} : { tab });

  const queryClient = useQueryClient();
  const [whyState, setWhyState] = React.useState<{
    open: boolean;
    title: string;
    explanation: ExplanationPayload | null;
  }>({ open: false, title: "", explanation: null });
  const [banner, setBanner] = React.useState<string | null>(null);

  const insightsQuery = useQuery({ queryKey: ["insights"], queryFn: phase5Api.listInsights });
  const forecastQuery = useQuery({ queryKey: ["forecast"], queryFn: phase5Api.getForecast });
  const recurringQuery = useQuery({ queryKey: ["recurring"], queryFn: phase5Api.listRecurring });

  // What-If simulator state (live server calculation via same forecast engine!).
  const [catCuts, setCatCuts] = React.useState<Record<string, number>>({});
  const [pausedIds, setPausedIds] = React.useState<string[]>([]);
  const [extraSavingsRupees, setExtraSavingsRupees] = React.useState(0);
  const [simResult, setSimResult] = React.useState<SimulateResponse | null>(null);
  const [simBusy, setSimBusy] = React.useState(false);

  const refreshAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["insights"] });
    void queryClient.invalidateQueries({ queryKey: ["forecast"] });
    void queryClient.invalidateQueries({ queryKey: ["recurring"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

  React.useEffect(() => {
    if (activeTab !== "whatif") return;
    const handle = window.setTimeout(() => {
      setSimBusy(true);
      void phase5Api
        .simulate({
          category_pct_changes: catCuts,
          paused_recurring_ids: pausedIds,
          extra_monthly_savings_paise: extraSavingsRupees * 100,
        })
        .then((res) => setSimResult(res))
        .finally(() => setSimBusy(false));
    }, 180);
    return () => window.clearTimeout(handle);
  }, [activeTab, catCuts, pausedIds, extraSavingsRupees]);

  const handleDetectRecurring = async () => {
    setBanner(null);
    const res = await phase5Api.detectRecurring();
    setBanner(
      res.newly_detected_count > 0
        ? `Detected ${res.newly_detected_count} new recurring bill(s). Review and confirm them below.`
        : "Scan complete — existing recurring bills refreshed."
    );
    refreshAll();
  };

  const handleRecurringDecision = async (recId: string, status: "confirmed" | "rejected") => {
    setBanner(null);
    await phase5Api.updateRecurringStatus(recId, status);
    setBanner(
      status === "confirmed"
        ? "Confirmed! Unpaid bills this cycle now factor into Safe-to-Spend & Forecast."
        : "Marked as not recurring."
    );
    refreshAll();
  };

  const handleDismissAnomaly = async (txId: string) => {
    await phase5Api.dismissAnomaly(txId);
    setBanner("Marked transaction as expected.");
    refreshAll();
  };

  const handleDismissInsight = async (id: string) => {
    await phase5Api.dismissInsight(id);
    refreshAll();
  };

  const fc = forecastQuery.data;
  const ins = insightsQuery.data;
  const rec = recurringQuery.data;

  return (
    <div className="space-y-5">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">Insights &amp; Forecast</h1>
        <p className="text-sm text-[var(--text-muted)]">
          Fact-based forecasts, unusual spending, recurring bills, and what-if planning — every
          number has a real &ldquo;Why?&rdquo;.
        </p>
      </div>

      {/* Section tabs */}
      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Insights sections">
        {TABS.map(({ id, label, Icon }) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={activeTab === id}
            onClick={() => setTab(id)}
            className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-medium cursor-pointer transition-colors motion-reduce:transition-none ${
              activeTab === id
                ? "bg-[var(--accent)] text-[var(--accent-fg)]"
                : "bg-[var(--surface)] border border-[var(--border)] text-[var(--text-muted)] hover:text-[var(--text)]"
            }`}
          >
            <Icon className="h-3.5 w-3.5" aria-hidden="true" />
            {label}
            {id === "recurring" && rec && rec.suggested_count > 0 && (
              <span className="rounded-full bg-[var(--warning-soft)] px-1.5 text-[10px] text-[var(--warning)]">
                {rec.suggested_count}
              </span>
            )}
            {id === "anomalies" && ins && ins.anomalies.items.length > 0 && (
              <span className="rounded-full bg-[var(--danger-soft)] px-1.5 text-[10px] text-[var(--danger)]">
                {ins.anomalies.items.length}
              </span>
            )}
          </button>
        ))}
      </div>

      {banner && (
        <div
          role="status"
          className="flex items-center justify-between gap-2 rounded-xl bg-[var(--success-soft)] px-3 py-2 text-xs text-[var(--success)]"
        >
          <span className="flex items-center gap-1.5">
            <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
            {banner}
          </span>
          <button
            type="button"
            aria-label="Dismiss notice"
            onClick={() => setBanner(null)}
            className="cursor-pointer"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      )}

      {/* --- TAB 1: Ranked Insights --- */}
      {activeTab === "insights" && (
        <div className="space-y-3">
          {insightsQuery.isLoading ? (
            <Card className="py-10 text-center text-sm text-[var(--text-muted)]">
              Computing insights from your transactions…
            </Card>
          ) : !ins || ins.items.length === 0 ? (
            <Card className="py-10 text-center text-sm text-[var(--text-muted)]">
              No active insights yet. Add more transactions or click Try with demo data.
            </Card>
          ) : (
            ins.items.map((item) => (
              <Card key={item.id} className="space-y-2.5">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-0.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-semibold">{item.title}</span>
                      <span className="rounded-full bg-[var(--accent-soft)] px-2 py-0.5 text-[11px] font-mono tabular-nums text-[var(--accent)]">
                        Impact {formatInr(item.impact_paise)}
                      </span>
                      <span className="rounded-full bg-[var(--surface-muted)] px-2 py-0.5 text-[10px] capitalize text-[var(--text-muted)]">
                        {item.confidence} confidence
                      </span>
                    </div>
                    <p className="text-xs sm:text-sm text-[var(--text-muted)] leading-relaxed">
                      {item.summary_template}
                    </p>
                    <p className="text-[11px] text-[var(--text-muted)]">
                      Comparison: {item.comparison_period}
                    </p>
                  </div>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Dismiss ${item.title}`}
                    onClick={() => void handleDismissInsight(item.id)}
                  >
                    <X className="h-4 w-4" aria-hidden="true" />
                  </Button>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      setWhyState({
                        open: true,
                        title: `Why: ${item.title}`,
                        explanation: item.explanation_json,
                      })
                    }
                  >
                    <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" aria-hidden="true" />
                    Why?
                  </Button>
                  <Link
                    to={item.action_target}
                    className="inline-flex h-8 items-center justify-center rounded-lg bg-[var(--surface-muted)] px-3 text-xs font-medium hover:bg-[var(--accent-soft)] hover:text-[var(--accent)]"
                  >
                    {item.action_label} →
                  </Link>
                </div>
              </Card>
            ))
          )}
        </div>
      )}

      {/* --- TAB 2: Forecast & Backtest --- */}
      {activeTab === "forecast" && (
        <div className="space-y-4">
          {forecastQuery.isLoading || !fc ? (
            <Card className="py-10 text-center text-sm text-[var(--text-muted)]">
              Calculating month-end forecast…
            </Card>
          ) : (
            <>
              <Card
                className={`space-y-3 ${
                  fc.will_overshoot
                    ? "border-[var(--danger)]/40 bg-[var(--danger-soft)]/50"
                    : "border-[var(--accent)]/35 bg-[var(--accent-soft)]/40"
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                        Month-end forecast ({fc.cycle.label})
                      </span>
                      {fc.is_rough_estimate && (
                        <span className="rounded-full bg-[var(--warning-soft)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--warning)]">
                          Rough estimate
                        </span>
                      )}
                      {!fc.is_rough_estimate && fc.is_low_confidence && (
                        <span className="rounded-full bg-[var(--warning-soft)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--warning)]">
                          Low confidence · high past error
                        </span>
                      )}
                    </div>
                    <div className="text-3xl sm:text-4xl font-bold font-mono tabular-nums">
                      {formatInr(fc.forecast_paise)}
                    </div>
                    <p className="text-xs sm:text-sm text-[var(--text-muted)] tabular-nums">
                      Likely range: <strong>{formatInr(fc.range_low_paise)}</strong> to{" "}
                      <strong>{formatInr(fc.range_high_paise)}</strong>
                      {fc.budget_limit_paise
                        ? ` · Budget: ${formatInr(fc.budget_limit_paise)}`
                        : ""}
                    </p>
                  </div>
                  <Button
                    variant="outline"
                    onClick={() =>
                      setWhyState({
                        open: true,
                        title: `Why ${formatInr(fc.forecast_paise)} forecast?`,
                        explanation: fc.explanation,
                      })
                    }
                  >
                    <Sparkles className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
                    Why forecast?
                  </Button>
                </div>

                {/* Exact 3-part breakdown */}
                <div className="grid gap-3 sm:grid-cols-3 text-xs">
                  <div className="rounded-xl bg-[var(--surface)] p-3 border border-[var(--border)]">
                    <div className="text-[var(--text-muted)]">
                      1. Spent so far ({fc.days_elapsed_incl_today}d)
                    </div>
                    <div className="text-lg font-mono font-semibold tabular-nums">
                      {formatInr(fc.spent_so_far_paise)}
                    </div>
                  </div>
                  <div className="rounded-xl bg-[var(--surface)] p-3 border border-[var(--border)]">
                    <div className="text-[var(--text-muted)]">2. Recurring still due</div>
                    <div className="text-lg font-mono font-semibold tabular-nums">
                      {formatInr(fc.recurring_still_due_paise)}
                    </div>
                  </div>
                  <div className="rounded-xl bg-[var(--surface)] p-3 border border-[var(--border)]">
                    <div className="text-[var(--text-muted)]">
                      3. Variable ({formatInr(fc.daily_variable_rate_paise)}/d ×{" "}
                      {fc.days_remaining_after_today}d)
                    </div>
                    <div className="text-lg font-mono font-semibold tabular-nums">
                      {formatInr(fc.projected_variable_remaining_paise)}
                    </div>
                  </div>
                </div>
              </Card>

              <Card className="space-y-3">
                <h2 className="text-base font-semibold">
                  Forecast accuracy vs simple baseline (backtest)
                </h2>
                {fc.backtest.evaluated_points === 0 ? (
                  <p className="text-xs text-[var(--text-muted)]">
                    Too little completed cycle history to run a backtest yet — marked as a{" "}
                    <strong>rough estimate</strong>.
                  </p>
                ) : (
                  <div className="space-y-2 text-xs">
                    {fc.backtest.baseline_wins && (
                      <div className="rounded-xl bg-[var(--warning-soft)] p-2.5 text-[var(--warning)]">
                        Honest note: the simple linear run-rate baseline had lower average error on
                        your past {fc.backtest.evaluated_points} snapshot(s).
                      </div>
                    )}
                    <div className="overflow-x-auto">
                      <table className="w-full text-left">
                        <thead className="bg-[var(--surface-muted)] text-[var(--text-muted)]">
                          <tr>
                            <th className="px-3 py-2">Method</th>
                            <th className="px-3 py-2 text-right">Avg Error (MAE)</th>
                            <th className="px-3 py-2 text-right">Avg % Error (MAPE)</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[var(--border)] font-mono tabular-nums">
                          <tr>
                            <td className="px-3 py-2 font-sans font-medium">
                              Blended Variable Model
                            </td>
                            <td className="px-3 py-2 text-right">
                              {fc.backtest.model_mae_paise !== null
                                ? formatInr(fc.backtest.model_mae_paise)
                                : "—"}
                            </td>
                            <td className="px-3 py-2 text-right">
                              {fc.backtest.model_mape_pct !== null
                                ? `${fc.backtest.model_mape_pct}%`
                                : "—"}
                            </td>
                          </tr>
                          <tr>
                            <td className="px-3 py-2 font-sans">{fc.backtest.baseline_name}</td>
                            <td className="px-3 py-2 text-right">
                              {fc.backtest.baseline_mae_paise !== null
                                ? formatInr(fc.backtest.baseline_mae_paise)
                                : "—"}
                            </td>
                            <td className="px-3 py-2 text-right">
                              {fc.backtest.baseline_mape_pct !== null
                                ? `${fc.backtest.baseline_mape_pct}%`
                                : "—"}
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </Card>
            </>
          )}
        </div>
      )}

      {/* --- TAB 3: Recurring Payments --- */}
      {activeTab === "recurring" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs text-[var(--text-muted)] tabular-nums">
              {rec ? (
                <>
                  Confirmed still due this cycle:{" "}
                  <strong className="text-[var(--text)]">
                    {formatInr(rec.confirmed_still_due_paise)}
                  </strong>{" "}
                  · Yearly confirmed:{" "}
                  <strong className="text-[var(--text)]">
                    {formatInr(rec.confirmed_annual_total_paise)}
                  </strong>
                </>
              ) : (
                "Detect regular bills and subscriptions."
              )}
            </div>
            <Button variant="outline" size="sm" onClick={() => void handleDetectRecurring()}>
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Scan history
            </Button>
          </div>

          {recurringQuery.isLoading ? (
            <Card className="py-10 text-center text-sm text-[var(--text-muted)]">
              Loading recurring payments…
            </Card>
          ) : !rec || rec.items.length === 0 ? (
            <Card className="py-10 text-center text-sm text-[var(--text-muted)]">
              No recurring payments detected yet. Add 3+ months of regular bills or click Scan
              history.
            </Card>
          ) : (
            <div className="space-y-3">
              {rec.items.map((item) => (
                <Card key={item.id} className="space-y-2.5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-0.5 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className="h-2.5 w-2.5 rounded-full shrink-0"
                          style={{ backgroundColor: item.category_color }}
                          aria-hidden="true"
                        />
                        <span className="font-semibold text-sm">{item.merchant_display}</span>
                        <span className="rounded-md bg-[var(--surface-muted)] px-2 py-0.5 text-[10px] uppercase text-[var(--text-muted)]">
                          {item.cadence} · {item.status}
                        </span>
                        {item.already_paid_this_cycle && (
                          <span className="rounded-md bg-[var(--success-soft)] px-2 py-0.5 text-[10px] font-medium text-[var(--success)]">
                            Already paid this cycle (₹0 still due)
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-[var(--text-muted)] tabular-nums">
                        {formatInr(item.expected_amount_paise)} / {item.cadence} ·{" "}
                        {formatInr(item.annual_cost_paise)}/yr · Last paid{" "}
                        {formatShortDate(item.last_paid_date)} · Next{" "}
                        {formatShortDate(item.next_expected_date)}
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() =>
                          setWhyState({
                            open: true,
                            title: `Why recurring: ${item.merchant_display}?`,
                            explanation: item.explanation_json,
                          })
                        }
                      >
                        Why?
                      </Button>
                      {item.status !== "confirmed" && (
                        <Button
                          size="sm"
                          onClick={() => void handleRecurringDecision(item.id, "confirmed")}
                        >
                          Confirm
                        </Button>
                      )}
                      {item.status !== "rejected" && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => void handleRecurringDecision(item.id, "rejected")}
                        >
                          Reject
                        </Button>
                      )}
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          )}
        </div>
      )}

      {/* --- TAB 4: What-If Simulator --- */}
      {activeTab === "whatif" && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card className="space-y-4">
            <h2 className="text-base font-semibold">Adjust your spending plan</h2>
            {!fc || fc.category_rates.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">
                Add variable transactions to unlock category sliders.
              </p>
            ) : (
              <div className="space-y-3">
                {fc.category_rates.slice(0, 5).map((cat) => {
                  const pct = catCuts[cat.category_slug] ?? 0;
                  return (
                    <div key={cat.category_slug} className="space-y-1">
                      <div className="flex justify-between text-xs">
                        <label htmlFor={`slider-${cat.category_slug}`} className="font-medium">
                          {cat.category_name}
                        </label>
                        <span className="font-mono tabular-nums text-[var(--text-muted)]">
                          {pct === 0 ? "No change" : `${pct > 0 ? "+" : ""}${pct}%`}
                        </span>
                      </div>
                      <input
                        id={`slider-${cat.category_slug}`}
                        type="range"
                        min={-80}
                        max={50}
                        step={5}
                        value={pct}
                        onChange={(e) =>
                          setCatCuts((prev) => ({
                            ...prev,
                            [cat.category_slug]: Number(e.target.value),
                          }))
                        }
                        className="w-full accent-[var(--accent)]"
                      />
                    </div>
                  );
                })}
              </div>
            )}

            <div className="space-y-1 border-t border-[var(--border)] pt-3">
              <div className="flex justify-between text-xs">
                <label htmlFor="slider-extra-save" className="font-medium">
                  Extra monthly savings goal
                </label>
                <span className="font-mono tabular-nums text-[var(--text-muted)]">
                  {formatInr(extraSavingsRupees * 100)}
                </span>
              </div>
              <input
                id="slider-extra-save"
                type="range"
                min={0}
                max={10000}
                step={500}
                value={extraSavingsRupees}
                onChange={(e) => setExtraSavingsRupees(Number(e.target.value))}
                className="w-full accent-[var(--accent)]"
              />
            </div>

            {rec && rec.items.some((r) => r.status === "confirmed") && (
              <div className="space-y-1.5 border-t border-[var(--border)] pt-3">
                <div className="text-xs font-medium">Pause confirmed recurring bills</div>
                {rec.items
                  .filter((r) => r.status === "confirmed")
                  .map((r) => {
                    const checked = pausedIds.includes(r.id);
                    return (
                      <label
                        key={r.id}
                        className="flex items-center gap-2 text-xs text-[var(--text-muted)] cursor-pointer"
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) =>
                            setPausedIds((prev) =>
                              e.target.checked ? [...prev, r.id] : prev.filter((id) => id !== r.id)
                            )
                          }
                          className="accent-[var(--accent)]"
                        />
                        {r.merchant_display} ({formatInr(r.expected_amount_paise)}/{r.cadence})
                      </label>
                    );
                  })}
              </div>
            )}

            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setCatCuts({});
                setPausedIds([]);
                setExtraSavingsRupees(0);
              }}
            >
              Reset sliders
            </Button>
          </Card>

          <Card className="space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base font-semibold">Live scenario result</h2>
              {simBusy && <span className="text-xs text-[var(--text-muted)]">Updating…</span>}
            </div>
            {!simResult ? (
              <p className="text-xs text-[var(--text-muted)]">Running shared forecast engine…</p>
            ) : (
              <div className="space-y-3 text-xs">
                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-xl bg-[var(--surface-muted)] p-3">
                    <div className="text-[var(--text-muted)]">Baseline forecast</div>
                    <div className="text-lg font-mono font-semibold tabular-nums">
                      {formatInr(simResult.baseline.forecast_paise)}
                    </div>
                  </div>
                  <div className="rounded-xl bg-[var(--accent-soft)] p-3">
                    <div className="text-[var(--accent)]">What-If forecast</div>
                    <div className="text-lg font-mono font-semibold tabular-nums">
                      {formatInr(simResult.simulated.forecast_paise)}
                    </div>
                  </div>
                </div>
                <div className="rounded-xl border border-[var(--border)] p-3 flex items-center justify-between">
                  <span>Saved by cycle end</span>
                  <span
                    className={`font-mono font-semibold text-sm tabular-nums ${
                      simResult.monthly_savings_delta_paise >= 0
                        ? "text-[var(--success)]"
                        : "text-[var(--danger)]"
                    }`}
                  >
                    {simResult.monthly_savings_delta_paise >= 0 ? "+" : ""}
                    {formatInr(simResult.monthly_savings_delta_paise)}
                  </span>
                </div>
                <div className="rounded-xl border border-[var(--border)] p-3 flex items-center justify-between">
                  <span>Safe to spend today</span>
                  <span className="font-mono tabular-nums">
                    {formatInr(simResult.baseline_safe_today_paise)} →{" "}
                    <strong>{formatInr(simResult.simulated_safe_today_paise)}</strong>
                  </span>
                </div>

                {simResult.goal_impacts.length > 0 && (
                  <div className="space-y-1.5 border-t border-[var(--border)] pt-2">
                    <div className="font-medium">Goal timeline impact</div>
                    {simResult.goal_impacts.map((g) => (
                      <div key={g.goal_id} className="flex justify-between tabular-nums">
                        <span>{g.goal_name}</span>
                        <span className="font-mono text-[var(--text-muted)]">
                          {g.baseline_months ?? "—"} mo →{" "}
                          <strong className="text-[var(--text)]">
                            {g.simulated_months ?? "—"} mo
                          </strong>
                          {g.months_saved && g.months_saved > 0
                            ? ` (${g.months_saved} mo sooner)`
                            : ""}
                        </span>
                      </div>
                    ))}
                  </div>
                )}

                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    setWhyState({
                      open: true,
                      title: "Why did What-If change the forecast?",
                      explanation: simResult.explanation,
                    })
                  }
                >
                  <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" aria-hidden="true" />
                  Why this result?
                </Button>
              </div>
            )}
          </Card>
        </div>
      )}

      {/* --- TAB 5: Unusual Spending (Anomalies) --- */}
      {activeTab === "anomalies" && (
        <div className="space-y-3">
          {!ins || ins.anomalies.items.length === 0 ? (
            <Card className="py-10 text-center text-sm text-[var(--text-muted)]">
              No unusual transactions flagged in this cycle.
            </Card>
          ) : (
            ins.anomalies.items.map((a) => (
              <Card key={a.transaction_id} className="space-y-2.5">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-0.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className="h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: a.category_color }}
                        aria-hidden="true"
                      />
                      <span className="font-semibold text-sm">{a.headline}</span>
                    </div>
                    <div className="text-xs text-[var(--text-muted)] tabular-nums">
                      {a.merchant_raw} · {formatShortDate(a.tx_date)} · Typical{" "}
                      {formatInr(a.typical_median_paise)}
                      {a.used_fallback ? " (MAD=0 fallback)" : ""}
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        setWhyState({
                          open: true,
                          title: `Why unusual: ${a.merchant_raw}?`,
                          explanation: a.explanation,
                        })
                      }
                    >
                      Why?
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => void handleDismissAnomaly(a.transaction_id)}
                    >
                      Mark expected
                    </Button>
                  </div>
                </div>
              </Card>
            ))
          )}
          {ins && ins.anomalies.skipped_low_history_categories.length > 0 && (
            <p className="text-xs text-[var(--text-muted)]">
              Skipped categories with fewer than 4 past orders:{" "}
              {ins.anomalies.skipped_low_history_categories.join(", ")}.
            </p>
          )}
        </div>
      )}

      <WhySheet
        open={whyState.open}
        title={whyState.title}
        explanation={whyState.explanation}
        onClose={() => setWhyState((prev) => ({ ...prev, open: false }))}
      />
    </div>
  );
}
