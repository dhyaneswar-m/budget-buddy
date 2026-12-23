import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, Plus, Target, Trash2 } from "lucide-react";
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Card, Input, Label } from "@/components/ui/primitives";
import { ApiError } from "@/lib/api";
import { formatInr, formatShortDate, parseRupeesToPaise } from "@/lib/format";
import { phase4Api } from "@/lib/phase4Api";

export function GoalsPage() {
  const queryClient = useQueryClient();
  const goalsQuery = useQuery({ queryKey: ["goals"], queryFn: phase4Api.listGoals });

  const [name, setName] = React.useState("");
  const [target, setTarget] = React.useState("");
  const [current, setCurrent] = React.useState("0");
  const [targetDate, setTargetDate] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const targetPaise = parseRupeesToPaise(target);
    const currentPaise = parseRupeesToPaise(current || "0");
    if (!name.trim()) {
      setError("Enter a goal name.");
      return;
    }
    if (targetPaise === null || targetPaise <= 0) {
      setError("Enter a valid target amount greater than ₹0.");
      return;
    }
    if (currentPaise === null || currentPaise < 0) {
      setError("Enter a valid saved-so-far amount.");
      return;
    }
    setSaving(true);
    try {
      await phase4Api.createGoal({
        name: name.trim(),
        target_paise: targetPaise,
        current_paise: currentPaise,
        target_date: targetDate || null,
      });
      setName("");
      setTarget("");
      setCurrent("0");
      setTargetDate("");
      void queryClient.invalidateQueries({ queryKey: ["goals"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create goal.");
    } finally {
      setSaving(false);
    }
  };

  const handleAddProgress = async (id: string, currentPaise: number, deltaPaise: number) => {
    await phase4Api.updateGoal(id, { current_paise: currentPaise + deltaPaise });
    void queryClient.invalidateQueries({ queryKey: ["goals"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

  const handleDelete = async (id: string) => {
    await phase4Api.deleteGoal(id);
    void queryClient.invalidateQueries({ queryKey: ["goals"] });
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

  const summary = goalsQuery.data;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Savings Goals</h1>
        <p className="text-sm text-[var(--text-muted)]">
          Track targets and see how much you need to set aside each month.
        </p>
      </div>

      {summary && (
        <div className="grid gap-4 sm:grid-cols-3">
          <Card className="space-y-1">
            <div className="text-xs text-[var(--text-muted)]">Monthly savings target</div>
            <div className="text-xl font-mono font-semibold tabular-nums">
              {formatInr(summary.monthly_savings_target_paise)}
            </div>
          </Card>
          <Card className="space-y-1">
            <div className="text-xs text-[var(--text-muted)]">Required for active goals</div>
            <div className="text-xl font-mono font-semibold tabular-nums">
              {formatInr(summary.total_required_monthly_paise)}
            </div>
          </Card>
          <Card className="space-y-1">
            <div className="text-xs text-[var(--text-muted)]">Monthly pace status</div>
            {summary.monthly_gap_paise > 0 ? (
              <div className="text-sm font-medium text-[var(--warning)] flex items-center gap-1.5 pt-1">
                <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                {formatInr(summary.monthly_gap_paise)}/mo shortfall
              </div>
            ) : (
              <div className="text-sm font-medium text-[var(--success)] flex items-center gap-1.5 pt-1">
                <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                On track
              </div>
            )}
          </Card>
        </div>
      )}

      {summary && summary.items.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2">
          {summary.items.map((g) => (
            <Card key={g.id} className="space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2 font-semibold">
                    <Target className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
                    {g.name}
                  </div>
                  <div className="text-xs text-[var(--text-muted)] tabular-nums mt-0.5">
                    {g.target_date ? `Target: ${formatShortDate(g.target_date)}` : "No target date"}
                    {g.months_remaining ? ` · ${g.months_remaining} mo left` : ""}
                  </div>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Delete goal ${g.name}`}
                  onClick={() => void handleDelete(g.id)}
                >
                  <Trash2 className="h-4 w-4 text-[var(--danger)]" aria-hidden="true" />
                </Button>
              </div>
              <div className="space-y-1.5">
                <div className="flex justify-between text-xs font-mono tabular-nums">
                  <span>{formatInr(g.current_paise)} saved</span>
                  <span>
                    {formatInr(g.target_paise)} ({g.progress_pct}%)
                  </span>
                </div>
                <div className="h-2.5 rounded-full bg-[var(--surface-muted)] overflow-hidden">
                  <div
                    className="h-full rounded-full bg-[var(--accent)]"
                    style={{ width: `${Math.min(100, g.progress_pct)}%` }}
                  />
                </div>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="text-[var(--text-muted)] tabular-nums">
                  {g.status === "achieved"
                    ? "Goal achieved!"
                    : g.required_monthly_paise !== null
                      ? `Need ${formatInr(g.required_monthly_paise)}/mo`
                      : `${formatInr(g.remaining_paise)} remaining`}
                </span>
                {g.status !== "achieved" && (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void handleAddProgress(g.id, g.current_paise, 100_000)}
                  >
                    + ₹1,000
                  </Button>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}

      <Card>
        <form onSubmit={handleAdd} className="space-y-4">
          <h2 className="text-base font-semibold">Add savings goal</h2>
          {error && (
            <div role="alert" className="text-sm text-[var(--danger)]">
              {error}
            </div>
          )}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="space-y-1">
              <Label htmlFor="g-name">Goal name</Label>
              <Input
                id="g-name"
                placeholder="e.g. Emergency Fund"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="g-target">Target (₹)</Label>
              <Input
                id="g-target"
                inputMode="decimal"
                className="font-mono tabular-nums"
                placeholder="e.g. 60000"
                value={target}
                onChange={(e) => setTarget(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="g-cur">Already saved (₹)</Label>
              <Input
                id="g-cur"
                inputMode="decimal"
                className="font-mono tabular-nums"
                value={current}
                onChange={(e) => setCurrent(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="g-date">Target date (optional)</Label>
              <Input
                id="g-date"
                type="date"
                value={targetDate}
                onChange={(e) => setTargetDate(e.target.value)}
              />
            </div>
          </div>
          <Button type="submit" disabled={saving}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            {saving ? "Adding…" : "Add goal"}
          </Button>
        </form>
      </Card>
    </div>
  );
}
