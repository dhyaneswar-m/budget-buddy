import { useQuery } from "@tanstack/react-query";
import { AlertCircle, ArrowRight, CheckCircle2, Wallet } from "lucide-react";
import * as React from "react";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Card, Input, Label } from "@/components/ui/primitives";
import { useAuth } from "@/features/auth/AuthProvider";
import { ApiError, type BudgetCycleMode } from "@/lib/api";
import { financeApi } from "@/lib/financeApi";
import { parseRupeesToPaise } from "@/lib/format";

export function OnboardingPage() {
  const { session, setSession } = useAuth();
  const navigate = useNavigate();

  const [income, setIncome] = React.useState(
    session?.user.monthly_income_paise ? String(session.user.monthly_income_paise / 100) : ""
  );
  const [incomeDay, setIncomeDay] = React.useState(session?.user.income_day ?? 1);
  const [cycleMode, setCycleMode] = React.useState<BudgetCycleMode>(
    session?.user.budget_cycle_mode ?? "calendar"
  );
  const [savings, setSavings] = React.useState("5000");
  const [totalBudget, setTotalBudget] = React.useState("");
  const [catBudgets, setCatBudgets] = React.useState<Record<string, string>>({});
  const [error, setError] = React.useState<string | null>(null);
  const [submitting, setSubmitting] = React.useState(false);

  const catsQuery = useQuery({
    queryKey: ["categories"],
    queryFn: financeApi.listCategories,
  });

  const popularExpenseCats = (catsQuery.data ?? []).filter((c) =>
    ["food_dining", "groceries", "transport", "rent", "shopping"].includes(c.slug)
  );

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const incomePaise = parseRupeesToPaise(income || "0");
    const savingsPaise = parseRupeesToPaise(savings || "0");
    if (incomePaise === null) {
      setError("Enter a valid monthly income in ₹ (e.g. 45000).");
      return;
    }
    if (savingsPaise === null) {
      setError("Enter a valid monthly savings goal in ₹.");
      return;
    }
    let totalBudgetPaise: number | null = null;
    if (totalBudget.trim()) {
      totalBudgetPaise = parseRupeesToPaise(totalBudget);
      if (totalBudgetPaise === null) {
        setError("Enter a valid total monthly budget in ₹.");
        return;
      }
    }
    const categoryBudgets: Array<{ category_id: string; limit_paise: number }> = [];
    for (const [catId, rawVal] of Object.entries(catBudgets)) {
      if (!rawVal.trim()) continue;
      const limit = parseRupeesToPaise(rawVal);
      if (limit === null || limit <= 0) {
        setError("Optional category budgets must be positive rupee amounts.");
        return;
      }
      categoryBudgets.push({ category_id: catId, limit_paise: limit });
    }

    setSubmitting(true);
    try {
      const updated = await financeApi.completeOnboarding({
        monthly_income_paise: incomePaise,
        income_day: incomeDay,
        budget_cycle_mode: cycleMode,
        monthly_savings_target_paise: savingsPaise,
        monthly_total_budget_paise: totalBudgetPaise,
        category_budgets: categoryBudgets,
      });
      setSession(updated);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save onboarding setup.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="max-w-2xl mx-auto space-y-6 py-4">
      <div className="space-y-2">
        <div className="inline-flex items-center gap-2 rounded-full bg-[var(--accent-soft)] px-3 py-1 text-xs font-medium text-[var(--accent)]">
          <Wallet className="h-3.5 w-3.5" aria-hidden="true" />
          Quick setup · under 1 minute
        </div>
        <h1 className="text-2xl font-semibold tracking-tight">Let&apos;s tailor Budget Buddy</h1>
        <p className="text-sm text-[var(--text-muted)]">
          You can change any of these anytime in Profile &amp; Cycle.
        </p>
      </div>

      <Card>
        <form onSubmit={handleSubmit} className="space-y-5" noValidate>
          {error && (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-xl bg-[var(--danger-soft)] p-3 text-sm text-[var(--danger)]"
            >
              <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              {error}
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="ob-income">Monthly income / allowance (₹)</Label>
              <Input
                id="ob-income"
                inputMode="decimal"
                placeholder="e.g. 45000"
                className="font-mono tabular-nums"
                value={income}
                onChange={(e) => setIncome(e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="ob-savings">Monthly savings goal (₹)</Label>
              <Input
                id="ob-savings"
                inputMode="decimal"
                placeholder="e.g. 10000"
                className="font-mono tabular-nums"
                value={savings}
                onChange={(e) => setSavings(e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="ob-cycle">Budget cycle</Label>
              <select
                id="ob-cycle"
                value={cycleMode}
                onChange={(e) => setCycleMode(e.target.value as BudgetCycleMode)}
                className="h-10 w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-sm text-[var(--text)]"
              >
                <option value="calendar">Calendar month (1st – last day)</option>
                <option value="income_day">Pay cycle anchored to income day</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="ob-day">Income day (1–31)</Label>
              <Input
                id="ob-day"
                type="number"
                min={1}
                max={31}
                className="font-mono tabular-nums"
                value={incomeDay}
                onChange={(e) => setIncomeDay(Number(e.target.value) || 1)}
              />
            </div>

            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="ob-total">Optional total monthly budget (₹)</Label>
              <Input
                id="ob-total"
                inputMode="decimal"
                placeholder="Leave blank if undecided"
                className="font-mono tabular-nums"
                value={totalBudget}
                onChange={(e) => setTotalBudget(e.target.value)}
              />
            </div>
          </div>

          {popularExpenseCats.length > 0 && (
            <div className="space-y-3 pt-2 border-t border-[var(--border)]">
              <div className="text-sm font-medium">Optional category budgets (₹ / month)</div>
              <div className="grid gap-3 sm:grid-cols-2">
                {popularExpenseCats.map((cat) => (
                  <div key={cat.id} className="space-y-1">
                    <Label htmlFor={`ob-cat-${cat.id}`} className="flex items-center gap-2 text-xs">
                      <span
                        className="h-2.5 w-2.5 rounded-full inline-block"
                        style={{ backgroundColor: cat.color_hex }}
                        aria-hidden="true"
                      />
                      {cat.name}
                    </Label>
                    <Input
                      id={`ob-cat-${cat.id}`}
                      inputMode="decimal"
                      placeholder="Optional"
                      className="font-mono tabular-nums h-9"
                      value={catBudgets[cat.id] ?? ""}
                      onChange={(e) =>
                        setCatBudgets((prev) => ({ ...prev, [cat.id]: e.target.value }))
                      }
                    />
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
            <Button type="button" variant="ghost" onClick={() => navigate("/")}>
              Skip for now
            </Button>
            <Button type="submit" size="lg" disabled={submitting}>
              {submitting ? (
                "Saving…"
              ) : (
                <>
                  <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                  Finish setup
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </>
              )}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
