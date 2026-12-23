import {
  CalendarDays,
  FileSpreadsheet,
  MessageSquareText,
  PlusCircle,
  ReceiptText,
  Settings2,
} from "lucide-react";
import { Link } from "react-router-dom";
import { Card } from "@/components/ui/primitives";
import { useAuth } from "@/features/auth/AuthProvider";
import { formatInr } from "@/lib/format";

export function HomePage() {
  const { session } = useAuth();
  if (!session) return null;

  const { user, active_cycle: cycle } = session;
  const incomeSet = user.monthly_income_paise !== null && user.monthly_income_paise > 0;

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">Welcome, {user.display_name}</h1>
        <p className="text-sm text-[var(--text-muted)]">
          Track UPI, CSV, and SMS transactions cleanly before Phase 3 ML &amp; Phase 4 analytics.
        </p>
      </div>

      {!user.onboarding_completed && (
        <Card className="flex flex-wrap items-center justify-between gap-3 border-[var(--accent)]/40 bg-[var(--surface)]">
          <div className="space-y-0.5">
            <div className="text-sm font-semibold">Finish your 1-minute setup</div>
            <p className="text-xs text-[var(--text-muted)]">
              Add income, savings goal, and optional category budgets.
            </p>
          </div>
          <Link
            to="/onboarding"
            className="inline-flex h-9 items-center justify-center rounded-lg bg-[var(--accent)] px-4 text-xs font-medium text-[var(--accent-fg)] hover:bg-[var(--accent-hover)]"
          >
            Start setup
          </Link>
        </Card>
      )}

      <Card className="space-y-3 border-[var(--accent)]/30 bg-[var(--accent-soft)]/50">
        <div className="flex items-center gap-2 text-sm font-medium text-[var(--accent)]">
          <CalendarDays className="h-4 w-4" aria-hidden="true" />
          Active budget cycle
        </div>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div className="text-2xl sm:text-3xl font-semibold tabular-nums font-mono">
            {cycle.label}
          </div>
          <span className="rounded-full bg-[var(--surface)] border border-[var(--border)] px-3 py-1 text-xs font-medium text-[var(--text)]">
            {cycle.mode === "calendar"
              ? "Calendar month"
              : `Pay cycle (starts day ${cycle.income_day})`}
          </span>
        </div>
        <p className="text-sm text-[var(--text-muted)] tabular-nums">
          {cycle.start} to {cycle.end} · {cycle.days_remaining_incl_today} of {cycle.total_days}{" "}
          days remaining (including today)
        </p>
      </Card>

      <div className="grid gap-4 sm:grid-cols-2">
        <Card className="space-y-2">
          <div className="text-xs font-medium uppercase tracking-wide text-[var(--text-muted)]">
            Monthly income
          </div>
          <div className="text-2xl font-semibold tabular-nums font-mono">
            {incomeSet && user.monthly_income_paise !== null
              ? formatInr(user.monthly_income_paise)
              : "Not set yet"}
          </div>
          <p className="text-xs text-[var(--text-muted)]">
            Used by safe-to-spend and cycle planning.
          </p>
        </Card>

        <Card className="space-y-2">
          <div className="text-xs font-medium uppercase tracking-wide text-[var(--text-muted)]">
            Monthly savings target
          </div>
          <div className="text-2xl font-semibold tabular-nums font-mono">
            {formatInr(user.monthly_savings_target_paise)}
          </div>
          <p className="text-xs text-[var(--text-muted)]">
            Reserved each cycle before computing safe daily spending.
          </p>
        </Card>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Link
          to="/add?tab=manual"
          className="flex items-center gap-2.5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 text-sm font-medium hover:bg-[var(--surface-muted)]"
        >
          <PlusCircle className="h-5 w-5 text-[var(--accent)]" aria-hidden="true" />
          Quick add
        </Link>
        <Link
          to="/add?tab=csv"
          className="flex items-center gap-2.5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 text-sm font-medium hover:bg-[var(--surface-muted)]"
        >
          <FileSpreadsheet className="h-5 w-5 text-[var(--accent)]" aria-hidden="true" />
          Import CSV
        </Link>
        <Link
          to="/add?tab=sms"
          className="flex items-center gap-2.5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 text-sm font-medium hover:bg-[var(--surface-muted)]"
        >
          <MessageSquareText className="h-5 w-5 text-[var(--accent)]" aria-hidden="true" />
          Paste SMS
        </Link>
        <Link
          to="/transactions"
          className="flex items-center gap-2.5 rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-4 text-sm font-medium hover:bg-[var(--surface-muted)]"
        >
          <ReceiptText className="h-5 w-5 text-[var(--accent)]" aria-hidden="true" />
          Transactions
        </Link>
      </div>

      <div className="flex justify-end">
        <Link
          to="/profile"
          className="inline-flex h-10 items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-4 text-sm font-medium text-[var(--text)] hover:bg-[var(--surface-muted)]"
        >
          <Settings2 className="h-4 w-4" aria-hidden="true" />
          Edit cycle, accounts &amp; categories
        </Link>
      </div>
    </div>
  );
}
