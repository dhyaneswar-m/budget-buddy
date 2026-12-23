import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, Download, Plus, Trash2 } from "lucide-react";
import * as React from "react";
import { useForm } from "react-hook-form";
import { useNavigate, Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Card, Input, Label } from "@/components/ui/primitives";
import { useAuth } from "@/features/auth/AuthProvider";
import { ApiError, apiFetch, type AuthSessionResponse } from "@/lib/api";
import { financeApi, type AccountType, type CategoryType } from "@/lib/financeApi";
import { parseRupeesToPaise } from "@/lib/format";
import { mlApi } from "@/lib/mlApi";
import { profileSchema, type ProfileValues } from "@/lib/schemas";

function paiseToRupeeInput(paise: number | null): string {
  if (paise === null) return "";
  const whole = Math.floor(paise / 100);
  const rem = paise % 100;
  return rem === 0 ? String(whole) : `${whole}.${String(rem).padStart(2, "0")}`;
}

export function ProfilePage() {
  const { session, setSession } = useAuth();
  const navigate = useNavigate();
  const [statusMessage, setStatusMessage] = React.useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);
  const [deletePassword, setDeletePassword] = React.useState("");
  const [confirmText, setConfirmText] = React.useState("");
  const [deleteError, setDeleteError] = React.useState<string | null>(null);
  const [isDeleting, setIsDeleting] = React.useState(false);

  const form = useForm<ProfileValues>({
    resolver: zodResolver(profileSchema),
    defaultValues: {
      display_name: session?.user.display_name ?? "",
      monthly_income_rupees: paiseToRupeeInput(session?.user.monthly_income_paise ?? null),
      income_day: session?.user.income_day ?? 1,
      budget_cycle_mode: session?.user.budget_cycle_mode ?? "calendar",
      monthly_savings_rupees: paiseToRupeeInput(session?.user.monthly_savings_target_paise ?? 0),
      monthly_budget_rupees: paiseToRupeeInput(session?.user.monthly_total_budget_paise ?? null),
    },
  });

  if (!session) return null;

  const onSubmit = form.handleSubmit(async (values) => {
    setStatusMessage(null);

    let incomePaise: number | null = null;
    if (values.monthly_income_rupees) {
      incomePaise = parseRupeesToPaise(values.monthly_income_rupees);
      if (incomePaise === null) {
        form.setError("monthly_income_rupees", { message: "Enter a valid amount in ₹." });
        return;
      }
    }

    let savingsPaise = 0;
    if (values.monthly_savings_rupees) {
      const parsed = parseRupeesToPaise(values.monthly_savings_rupees);
      if (parsed === null) {
        form.setError("monthly_savings_rupees", { message: "Enter a valid amount in ₹." });
        return;
      }
      savingsPaise = parsed;
    }

    let totalBudgetPaise: number | null = null;
    if (values.monthly_budget_rupees) {
      totalBudgetPaise = parseRupeesToPaise(values.monthly_budget_rupees);
      if (totalBudgetPaise === null) {
        form.setError("monthly_budget_rupees", { message: "Enter a valid amount in ₹." });
        return;
      }
    }

    try {
      const updated = await apiFetch<AuthSessionResponse>("/auth/me", {
        method: "PATCH",
        body: JSON.stringify({
          display_name: values.display_name,
          monthly_income_paise: incomePaise,
          income_day: values.income_day,
          budget_cycle_mode: values.budget_cycle_mode,
          monthly_savings_target_paise: savingsPaise,
          monthly_total_budget_paise: totalBudgetPaise,
        }),
      });
      setSession(updated);
      setStatusMessage({ type: "success", text: "Saved. Your active budget cycle is updated." });
    } catch (err) {
      setStatusMessage({
        type: "error",
        text: err instanceof ApiError ? err.message : "Could not save profile changes.",
      });
    }
  });

  const handleDeleteAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    setDeleteError(null);
    if (confirmText !== "DELETE") {
      setDeleteError("Type DELETE exactly to confirm permanent removal.");
      return;
    }
    setIsDeleting(true);
    try {
      await apiFetch("/auth/account", {
        method: "DELETE",
        body: JSON.stringify({
          password: deletePassword,
          confirm_phrase: "DELETE",
        }),
      });
      setSession(null);
      navigate("/auth", { replace: true });
    } catch (err) {
      setDeleteError(err instanceof ApiError ? err.message : "Could not delete account.");
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">Profile &amp; Budget Cycle</h1>
        <p className="text-sm text-[var(--text-muted)]">
          One unified budget cycle drives safe-to-spend, budgets, and forecasts everywhere.
        </p>
      </div>

      <Card>
        <form onSubmit={onSubmit} className="space-y-5" noValidate>
          {statusMessage && (
            <div
              role="status"
              className={`flex items-center gap-2 rounded-xl p-3 text-sm ${
                statusMessage.type === "success"
                  ? "bg-[var(--success-soft)] text-[var(--success)]"
                  : "bg-[var(--danger-soft)] text-[var(--danger)]"
              }`}
            >
              {statusMessage.type === "success" ? (
                <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
              ) : (
                <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              )}
              <span>{statusMessage.text}</span>
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="prof-name">Display name</Label>
              <Input id="prof-name" {...form.register("display_name")} />
              {form.formState.errors.display_name && (
                <p className="text-xs text-[var(--danger)]">
                  {form.formState.errors.display_name.message}
                </p>
              )}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="prof-income">Monthly income (₹)</Label>
              <Input
                id="prof-income"
                inputMode="decimal"
                placeholder="e.g. 45000"
                className="font-mono tabular-nums"
                {...form.register("monthly_income_rupees")}
              />
              {form.formState.errors.monthly_income_rupees && (
                <p className="text-xs text-[var(--danger)]">
                  {form.formState.errors.monthly_income_rupees.message}
                </p>
              )}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="prof-savings">Monthly savings target (₹)</Label>
              <Input
                id="prof-savings"
                inputMode="decimal"
                placeholder="e.g. 10000"
                className="font-mono tabular-nums"
                {...form.register("monthly_savings_rupees")}
              />
              {form.formState.errors.monthly_savings_rupees && (
                <p className="text-xs text-[var(--danger)]">
                  {form.formState.errors.monthly_savings_rupees.message}
                </p>
              )}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="prof-budget">Optional total monthly budget (₹)</Label>
              <Input
                id="prof-budget"
                inputMode="decimal"
                placeholder="e.g. 25000"
                className="font-mono tabular-nums"
                {...form.register("monthly_budget_rupees")}
              />
              {form.formState.errors.monthly_budget_rupees && (
                <p className="text-xs text-[var(--danger)]">
                  {form.formState.errors.monthly_budget_rupees.message}
                </p>
              )}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="prof-cycle-mode">Budget cycle mode</Label>
              <select
                id="prof-cycle-mode"
                className="h-10 w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 text-sm text-[var(--text)]"
                {...form.register("budget_cycle_mode")}
              >
                <option value="calendar">Calendar month (1st – last day)</option>
                <option value="income_day">Pay cycle anchored to income day</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="prof-income-day">Income day (1–31)</Label>
              <Input
                id="prof-income-day"
                type="number"
                min={1}
                max={31}
                className="font-mono tabular-nums"
                {...form.register("income_day", { valueAsNumber: true })}
              />
              <p className="text-xs text-[var(--text-muted)]">
                If a month is shorter (e.g. Feb), it clamps to the month&apos;s last day.
              </p>
              {form.formState.errors.income_day && (
                <p className="text-xs text-[var(--danger)]">
                  {form.formState.errors.income_day.message}
                </p>
              )}
            </div>
          </div>

          <Button type="submit" disabled={form.formState.isSubmitting}>
            {form.formState.isSubmitting ? "Saving…" : "Save changes"}
          </Button>
        </form>
      </Card>

      <AccountsAndCategoriesSection />

      <MerchantRulesSection />

      <Card className="space-y-3">
        <h2 className="text-base font-semibold">About the AI</h2>
        <div className="space-y-2 text-sm text-[var(--text-muted)] leading-relaxed">
          <p>
            Budget Buddy suggests transaction categories from merchant text using keyword rules and
            a lightweight local model, and computes your daily allowance, spending pace, and
            unusual-order alerts using transparent math formulas — all offline on your device.
          </p>
          <p>
            <strong>It can be wrong</strong>, especially on unfamiliar shops or person-to-person UPI
            names. The model was <strong>trained only on synthetic data</strong>, not real bank
            statements, so low-confidence guesses are flagged for you to review instead of guessing.
          </p>
          <p>
            When you correct a category, Budget Buddy creates a personal merchant rule for{" "}
            <strong>your account only</strong> — it never affects other users.
          </p>
        </div>
        <Link
          to="/model-report"
          className="inline-flex items-center text-sm font-medium text-[var(--accent)] hover:underline"
        >
          Technical details →
        </Link>
      </Card>

      <Card className="space-y-3">
        <div className="space-y-1">
          <h2 className="text-base font-semibold">Export your data</h2>
          <p className="text-sm text-[var(--text-muted)]">
            Download a copy of your records anytime. CSV exports escape spreadsheet formulas
            automatically for safety.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a
            href="/api/v1/export?format=csv"
            className="inline-flex h-10 items-center gap-2 rounded-lg border border-[var(--border)] px-4 text-sm font-medium hover:bg-[var(--surface-muted)]"
          >
            <Download className="h-4 w-4" aria-hidden="true" />
            Download CSV
          </a>
          <a
            href="/api/v1/export?format=json"
            className="inline-flex h-10 items-center gap-2 rounded-lg border border-[var(--border)] px-4 text-sm font-medium hover:bg-[var(--surface-muted)]"
          >
            <Download className="h-4 w-4" aria-hidden="true" />
            Download JSON
          </a>
        </div>
      </Card>

      <Card className="space-y-4 border-[var(--danger)]/40">
        <div className="space-y-1">
          <h2 className="text-base font-semibold text-[var(--danger)]">Delete account</h2>
          <p className="text-sm text-[var(--text-muted)]">
            Permanently deletes your account, sessions, categories, and all financial records from
            this device. This cannot be undone.
          </p>
        </div>
        <form onSubmit={handleDeleteAccount} className="space-y-3" noValidate>
          {deleteError && (
            <div
              role="alert"
              className="rounded-lg bg-[var(--danger-soft)] p-2.5 text-sm text-[var(--danger)]"
            >
              {deleteError}
            </div>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            {!session.user.is_demo && (
              <div className="space-y-1">
                <Label htmlFor="del-pw">Confirm password</Label>
                <Input
                  id="del-pw"
                  type="password"
                  value={deletePassword}
                  onChange={(e) => setDeletePassword(e.target.value)}
                  placeholder="Enter your password"
                />
              </div>
            )}
            <div className="space-y-1">
              <Label htmlFor="del-confirm">Type DELETE to confirm</Label>
              <Input
                id="del-confirm"
                value={confirmText}
                onChange={(e) => setConfirmText(e.target.value)}
                placeholder="DELETE"
              />
            </div>
          </div>
          <Button type="submit" variant="danger" disabled={isDeleting}>
            <Trash2 className="h-4 w-4" aria-hidden="true" />
            {isDeleting ? "Deleting…" : "Permanently delete account"}
          </Button>
        </form>
      </Card>
    </div>
  );
}

function AccountsAndCategoriesSection() {
  const queryClient = useQueryClient();
  const acctsQuery = useQuery({ queryKey: ["accounts"], queryFn: financeApi.listAccounts });
  const catsQuery = useQuery({ queryKey: ["categories"], queryFn: financeApi.listCategories });

  const [acctName, setAcctName] = React.useState("");
  const [acctType, setAcctType] = React.useState<AccountType>("savings");
  const [catName, setCatName] = React.useState("");
  const [catType, setCatType] = React.useState<CategoryType>("expense");
  const [catColor, setCatColor] = React.useState("#0F766E");
  const [msg, setMsg] = React.useState<string | null>(null);

  const handleAddAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!acctName.trim()) return;
    setMsg(null);
    try {
      await financeApi.createAccount({ name: acctName.trim(), account_type: acctType });
      setAcctName("");
      void queryClient.invalidateQueries({ queryKey: ["accounts"] });
    } catch (err) {
      setMsg(err instanceof ApiError ? err.message : "Could not create account.");
    }
  };

  const handleDeleteAccount = async (id: string) => {
    setMsg(null);
    try {
      await financeApi.deleteAccount(id);
      void queryClient.invalidateQueries({ queryKey: ["accounts"] });
    } catch (err) {
      setMsg(err instanceof ApiError ? err.message : "Could not delete account.");
    }
  };

  const handleAddCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!catName.trim()) return;
    setMsg(null);
    try {
      await financeApi.createCategory({
        name: catName.trim(),
        category_type: catType,
        color_hex: catColor,
      });
      setCatName("");
      void queryClient.invalidateQueries({ queryKey: ["categories"] });
    } catch (err) {
      setMsg(err instanceof ApiError ? err.message : "Could not create category.");
    }
  };

  const handleDeleteCategory = async (id: string) => {
    setMsg(null);
    try {
      await financeApi.deleteCategory(id);
      void queryClient.invalidateQueries({ queryKey: ["categories"] });
      void queryClient.invalidateQueries({ queryKey: ["transactions"] });
    } catch (err) {
      setMsg(err instanceof ApiError ? err.message : "Could not delete category.");
    }
  };

  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Card className="space-y-3">
        <h2 className="text-base font-semibold">Accounts</h2>
        <p className="text-xs text-[var(--text-muted)]">
          Add own savings or wallet accounts so transfers stay excluded from spending.
        </p>
        {msg && (
          <div role="alert" className="text-xs text-[var(--danger)]">
            {msg}
          </div>
        )}
        <ul className="divide-y divide-[var(--border)] text-sm">
          {(acctsQuery.data ?? []).map((a) => (
            <li key={a.id} className="flex items-center justify-between py-2">
              <span>
                {a.name}{" "}
                <span className="text-xs text-[var(--text-muted)]">
                  ({a.account_type}
                  {a.is_default ? ", default" : ""})
                </span>
              </span>
              {!a.is_default && (
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Delete account ${a.name}`}
                  onClick={() => void handleDeleteAccount(a.id)}
                >
                  <Trash2 className="h-4 w-4 text-[var(--danger)]" aria-hidden="true" />
                </Button>
              )}
            </li>
          ))}
        </ul>
        <form onSubmit={handleAddAccount} className="flex gap-2">
          <Input
            aria-label="New account name"
            placeholder="e.g. Savings FD"
            value={acctName}
            onChange={(e) => setAcctName(e.target.value)}
          />
          <select
            aria-label="New account type"
            value={acctType}
            onChange={(e) => setAcctType(e.target.value as AccountType)}
            className="h-10 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-2 text-xs"
          >
            <option value="savings">Savings</option>
            <option value="bank">Bank</option>
            <option value="upi">UPI</option>
            <option value="cash">Cash</option>
            <option value="credit_card">Card</option>
          </select>
          <Button type="submit" size="icon" aria-label="Add account">
            <Plus className="h-4 w-4" aria-hidden="true" />
          </Button>
        </form>
      </Card>

      <Card className="space-y-3">
        <h2 className="text-base font-semibold">Custom categories</h2>
        <p className="text-xs text-[var(--text-muted)]">
          All 15 default categories are included. Add your own below; deleting moves items to Other.
        </p>
        <div className="flex flex-wrap gap-1.5 max-h-36 overflow-y-auto">
          {(catsQuery.data ?? []).map((c) => (
            <span
              key={c.id}
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] px-2.5 py-1 text-xs"
            >
              <span
                className="h-2 w-2 rounded-full"
                style={{ backgroundColor: c.color_hex }}
                aria-hidden="true"
              />
              {c.name}
              {!c.is_system && (
                <button
                  type="button"
                  aria-label={`Delete category ${c.name}`}
                  onClick={() => void handleDeleteCategory(c.id)}
                  className="text-[var(--danger)] cursor-pointer ml-0.5"
                >
                  ×
                </button>
              )}
            </span>
          ))}
        </div>
        <form onSubmit={handleAddCategory} className="flex gap-2">
          <Input
            aria-label="New category name"
            placeholder="e.g. Pets"
            value={catName}
            onChange={(e) => setCatName(e.target.value)}
          />
          <select
            aria-label="New category type"
            value={catType}
            onChange={(e) => setCatType(e.target.value as CategoryType)}
            className="h-10 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-2 text-xs"
          >
            <option value="expense">Expense</option>
            <option value="savings">Savings</option>
            <option value="transfer">Transfer</option>
            <option value="income">Income</option>
          </select>
          <input
            aria-label="Category color"
            type="color"
            value={catColor}
            onChange={(e) => setCatColor(e.target.value)}
            className="h-10 w-10 rounded-lg border border-[var(--border)] p-1 cursor-pointer bg-[var(--surface)]"
          />
          <Button type="submit" size="icon" aria-label="Add category">
            <Plus className="h-4 w-4" aria-hidden="true" />
          </Button>
        </form>
      </Card>
    </div>
  );
}

function MerchantRulesSection() {
  const queryClient = useQueryClient();
  const rulesQuery = useQuery({ queryKey: ["merchant-rules"], queryFn: mlApi.listRules });

  const handleDelete = async (id: string) => {
    await mlApi.deleteRule(id);
    void queryClient.invalidateQueries({ queryKey: ["merchant-rules"] });
  };

  return (
    <Card className="space-y-3">
      <div>
        <h2 className="text-base font-semibold">Your personal merchant rules</h2>
        <p className="text-xs text-[var(--text-muted)]">
          Created automatically when you correct a category. These rules run first and apply{" "}
          <strong>only to your account</strong>.
        </p>
      </div>
      {(rulesQuery.data ?? []).length === 0 ? (
        <p className="text-xs text-[var(--text-muted)]">
          No personal rules yet. Open any transaction&apos;s &ldquo;Why?&rdquo; panel to teach one.
        </p>
      ) : (
        <ul className="divide-y divide-[var(--border)] text-sm">
          {(rulesQuery.data ?? []).map((r) => (
            <li key={r.id} className="flex items-center justify-between gap-2 py-2">
              <div className="min-w-0">
                <div className="font-mono text-xs truncate">
                  &ldquo;{r.pattern}&rdquo; → <strong>{r.category_name}</strong>
                </div>
                <div className="text-[11px] text-[var(--text-muted)] tabular-nums">
                  {r.match_type} · applied to {r.hit_count} transaction(s)
                </div>
              </div>
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Delete rule ${r.pattern}`}
                onClick={() => void handleDelete(r.id)}
              >
                <Trash2 className="h-4 w-4 text-[var(--danger)]" aria-hidden="true" />
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
