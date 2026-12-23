import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, AlertTriangle, CheckCircle2, X } from "lucide-react";
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Card, Input, Label } from "@/components/ui/primitives";
import { ApiError } from "@/lib/api";
import { financeApi } from "@/lib/financeApi";
import { formatInr, formatShortDate, parseRupeesToPaise } from "@/lib/format";
import { phase4Api, type AlertLevel } from "@/lib/phase4Api";

const ALERT_BADGE: Record<AlertLevel, { label: string; cls: string; Icon: typeof CheckCircle2 }> = {
  ok: {
    label: "On track",
    cls: "bg-[var(--success-soft)] text-[var(--success)]",
    Icon: CheckCircle2,
  },
  watch_80: {
    label: "80%+ used",
    cls: "bg-[var(--warning-soft)] text-[var(--warning)]",
    Icon: AlertTriangle,
  },
  over_100: {
    label: "Over budget",
    cls: "bg-[var(--danger-soft)] text-[var(--danger)]",
    Icon: AlertCircle,
  },
};

export function BudgetsPage() {
  const queryClient = useQueryClient();
  const budgetsQuery = useQuery({ queryKey: ["budgets"], queryFn: phase4Api.getBudgets });
  const catsQuery = useQuery({ queryKey: ["categories"], queryFn: financeApi.listCategories });

  const [totalInput, setTotalInput] = React.useState("");
  const [catLimits, setCatLimits] = React.useState<Record<string, string>>({});
  const [status, setStatus] = React.useState<{ type: "success" | "error"; text: string } | null>(
    null
  );
  const [saving, setSaving] = React.useState(false);

  const overview = budgetsQuery.data;
  const expenseCats = (catsQuery.data ?? []).filter((c) => c.category_type === "expense");

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatus(null);
    let totalPaise: number | null | undefined;
    if (totalInput.trim()) {
      const parsed = parseRupeesToPaise(totalInput);
      if (parsed === null) {
        setStatus({ type: "error", text: "Enter a valid monthly total budget in ₹." });
        return;
      }
      totalPaise = parsed;
    }

    const items: Array<{ category_id: string; limit_paise: number }> = [];
    for (const [categoryId, raw] of Object.entries(catLimits)) {
      if (!raw.trim()) continue;
      const limit = parseRupeesToPaise(raw);
      if (limit === null || limit <= 0) {
        setStatus({ type: "error", text: "Category budget limits must be positive amounts." });
        return;
      }
      items.push({ category_id: categoryId, limit_paise: limit });
    }

    setSaving(true);
    try {
      await phase4Api.upsertBudgets({
        period_month: "default",
        monthly_total_budget_paise: totalPaise,
        items,
      });
      setCatLimits({});
      setTotalInput("");
      setStatus({ type: "success", text: "Budgets saved." });
      void queryClient.invalidateQueries({ queryKey: ["budgets"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    } catch (err) {
      setStatus({
        type: "error",
        text: err instanceof ApiError ? err.message : "Could not save budgets.",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleDismiss = async (budgetId: string, level: "80" | "100") => {
    await phase4Api.dismissAlert(budgetId, level);
    void queryClient.invalidateQueries({ queryKey: ["budgets"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

  if (budgetsQuery.isLoading) {
    return (
      <Card className="py-10 text-center text-sm text-[var(--text-muted)]">Loading budgets…</Card>
    );
  }
  if (!overview) return null;

  const existingByCat = new Map(overview.categories.map((c) => [c.category_id, c]));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Budgets</h1>
        <p className="text-sm text-[var(--text-muted)]">
          Cycle: {overview.cycle.label} ({formatShortDate(overview.cycle.start)} to{" "}
          {formatShortDate(overview.cycle.end)}). Alerts fire at 80% and 100%.
        </p>
      </div>

      {overview.active_alerts.length > 0 && (
        <div className="space-y-2">
          {overview.active_alerts.map((alert) => {
            const isOver = alert.alert_level === "over_100";
            return (
              <div
                key={alert.id}
                role="alert"
                className={`flex items-center justify-between gap-2 rounded-xl p-3 text-sm ${
                  isOver
                    ? "bg-[var(--danger-soft)] text-[var(--danger)]"
                    : "bg-[var(--warning-soft)] text-[var(--warning)]"
                }`}
              >
                <span className="flex items-center gap-2">
                  {isOver ? (
                    <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                  ) : (
                    <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
                  )}
                  <span>
                    <strong>{alert.category_name}</strong> is at{" "}
                    <span className="font-mono tabular-nums">{alert.percent_used}%</span> (
                    {formatInr(alert.spent_paise)} / {formatInr(alert.limit_paise)}).
                  </span>
                </span>
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label={`Dismiss ${alert.category_name} alert`}
                  onClick={() => void handleDismiss(alert.id, isOver ? "100" : "80")}
                >
                  <X className="h-4 w-4" aria-hidden="true" />
                </Button>
              </div>
            );
          })}
        </div>
      )}

      {/* Overall progress */}
      <Card className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-sm font-medium">Total monthly budget</div>
          {overview.monthly_total_budget_paise ? (
            <span className="font-mono tabular-nums text-sm">
              {formatInr(overview.total_spent_paise)} /{" "}
              {formatInr(overview.monthly_total_budget_paise)}
            </span>
          ) : (
            <span className="text-xs text-[var(--text-muted)]">Not set</span>
          )}
        </div>
        {overview.monthly_total_budget_paise && overview.total_percent_used !== null && (
          <div className="space-y-1.5">
            <div className="h-3 rounded-full bg-[var(--surface-muted)] overflow-hidden">
              <div
                className={`h-full rounded-full ${
                  overview.total_alert_level === "over_100"
                    ? "bg-[var(--danger)]"
                    : overview.total_alert_level === "watch_80"
                      ? "bg-[var(--warning)]"
                      : "bg-[var(--accent)]"
                }`}
                style={{ width: `${Math.min(100, overview.total_percent_used)}%` }}
              />
            </div>
            <div className="flex justify-between text-xs text-[var(--text-muted)] tabular-nums">
              <span>{overview.total_percent_used}% used</span>
              <span>
                {(overview.total_remaining_paise ?? 0) >= 0
                  ? `${formatInr(overview.total_remaining_paise ?? 0)} left`
                  : `${formatInr(-(overview.total_remaining_paise ?? 0))} over`}
              </span>
            </div>
          </div>
        )}
      </Card>

      {/* Active category budgets */}
      {overview.categories.length > 0 && (
        <Card className="space-y-4">
          <h2 className="text-base font-semibold">Category progress</h2>
          <div className="space-y-4">
            {overview.categories.map((b) => {
              const badge = ALERT_BADGE[b.alert_level];
              const BadgeIcon = badge.Icon;
              return (
                <div key={b.id} className="space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                    <span className="flex items-center gap-2 font-medium">
                      <span
                        className="h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: b.category_color }}
                        aria-hidden="true"
                      />
                      {b.category_name}
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${badge.cls}`}
                      >
                        <BadgeIcon className="h-3 w-3" aria-hidden="true" />
                        {badge.label}
                      </span>
                    </span>
                    <span className="font-mono tabular-nums text-xs">
                      {formatInr(b.spent_paise)} / {formatInr(b.limit_paise)} ({b.percent_used}%)
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-[var(--surface-muted)] overflow-hidden">
                    <div
                      className="h-full rounded-full"
                      style={{
                        width: `${Math.min(100, b.percent_used)}%`,
                        backgroundColor:
                          b.alert_level === "over_100"
                            ? "var(--danger)"
                            : b.alert_level === "watch_80"
                              ? "var(--warning)"
                              : b.category_color,
                      }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </Card>
      )}

      {/* Update form */}
      <Card>
        <form onSubmit={handleSave} className="space-y-4">
          <h2 className="text-base font-semibold">Set or update limits</h2>
          {status && (
            <div
              role="status"
              className={`rounded-xl p-3 text-sm ${
                status.type === "success"
                  ? "bg-[var(--success-soft)] text-[var(--success)]"
                  : "bg-[var(--danger-soft)] text-[var(--danger)]"
              }`}
            >
              {status.text}
            </div>
          )}
          <div className="max-w-xs space-y-1.5">
            <Label htmlFor="b-total">Total monthly budget (₹)</Label>
            <Input
              id="b-total"
              inputMode="decimal"
              className="font-mono tabular-nums"
              placeholder={
                overview.monthly_total_budget_paise
                  ? String(overview.monthly_total_budget_paise / 100)
                  : "e.g. 38000"
              }
              value={totalInput}
              onChange={(e) => setTotalInput(e.target.value)}
            />
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {expenseCats.map((cat) => {
              const cur = existingByCat.get(cat.id);
              return (
                <div key={cat.id} className="space-y-1">
                  <Label htmlFor={`b-cat-${cat.id}`} className="text-xs flex items-center gap-1.5">
                    <span
                      className="h-2.5 w-2.5 rounded-full"
                      style={{ backgroundColor: cat.color_hex }}
                      aria-hidden="true"
                    />
                    {cat.name}
                  </Label>
                  <Input
                    id={`b-cat-${cat.id}`}
                    inputMode="decimal"
                    className="font-mono tabular-nums h-9"
                    placeholder={cur ? String(cur.limit_paise / 100) : "Optional"}
                    value={catLimits[cat.id] ?? ""}
                    onChange={(e) =>
                      setCatLimits((prev) => ({ ...prev, [cat.id]: e.target.value }))
                    }
                  />
                </div>
              );
            })}
          </div>
          <Button type="submit" disabled={saving}>
            {saving ? "Saving…" : "Save budgets"}
          </Button>
        </form>
      </Card>
    </div>
  );
}
