import {
  CalendarDays,
  FlaskConical,
  Home,
  LogOut,
  Moon,
  PlusCircle,
  ReceiptText,
  Sun,
  User,
  Wallet,
} from "lucide-react";
import * as React from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { useTheme } from "@/components/ThemeProvider";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/features/auth/AuthProvider";
import { apiFetch } from "@/lib/api";

export function AppShell({ children }: { children: React.ReactNode }) {
  const { session, setSession } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const navigate = useNavigate();

  const handleLogout = async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST" });
    } finally {
      setSession(null);
      navigate("/auth", { replace: true });
    }
  };

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-2 rounded-xl px-3 py-2 text-sm font-medium transition-colors motion-reduce:transition-none ${
      isActive
        ? "bg-[var(--accent-soft)] text-[var(--accent)]"
        : "text-[var(--text-muted)] hover:bg-[var(--surface-muted)] hover:text-[var(--text)]"
    }`;

  const mobileLinkClass = ({ isActive }: { isActive: boolean }) =>
    `flex flex-col items-center justify-center gap-1 py-2 text-xs font-medium flex-1 ${
      isActive ? "text-[var(--accent)]" : "text-[var(--text-muted)]"
    }`;

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-[var(--bg)] text-[var(--text)]">
      {/* Desktop sidebar */}
      <aside className="hidden md:flex md:w-64 md:flex-col md:border-r md:border-[var(--border)] bg-[var(--surface)] p-4 shrink-0">
        <div className="flex items-center gap-2.5 px-2 py-1.5 font-semibold text-lg tracking-tight">
          <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-[var(--accent)] text-[var(--accent-fg)]">
            <Wallet className="h-5 w-5" aria-hidden="true" />
          </span>
          <span>Budget Buddy</span>
          {session?.user.is_demo && (
            <span className="ml-auto rounded-md bg-[var(--warning-soft)] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-[var(--warning)]">
              Demo
            </span>
          )}
        </div>

        <nav className="mt-6 flex-1 space-y-1" aria-label="Main navigation">
          <NavLink to="/" end className={navLinkClass}>
            <Home className="h-4 w-4" aria-hidden="true" />
            Home
          </NavLink>
          <NavLink to="/transactions" className={navLinkClass}>
            <ReceiptText className="h-4 w-4" aria-hidden="true" />
            Transactions
          </NavLink>
          <NavLink to="/add" className={navLinkClass}>
            <PlusCircle className="h-4 w-4" aria-hidden="true" />
            Add / Import
          </NavLink>
          <NavLink to="/model-report" className={navLinkClass}>
            <FlaskConical className="h-4 w-4" aria-hidden="true" />
            Model Report
          </NavLink>
          <NavLink to="/profile" className={navLinkClass}>
            <User className="h-4 w-4" aria-hidden="true" />
            Profile &amp; Cycle
          </NavLink>
        </nav>

        {session && (
          <div className="rounded-xl bg-[var(--surface-muted)] p-3 text-xs text-[var(--text-muted)] mb-3">
            <div className="flex items-center gap-1.5 font-medium text-[var(--text)] mb-1">
              <CalendarDays className="h-3.5 w-3.5 text-[var(--accent)]" aria-hidden="true" />
              Active cycle
            </div>
            <div className="tabular-nums">{session.active_cycle.label}</div>
            <div>
              {session.active_cycle.mode === "calendar"
                ? "Calendar month"
                : `Pay cycle (day ${session.active_cycle.income_day})`}
            </div>
          </div>
        )}

        <div className="flex items-center gap-2 pt-2 border-t border-[var(--border)]">
          <Button
            variant="ghost"
            size="sm"
            onClick={toggleTheme}
            className="flex-1 justify-start"
            aria-label={theme === "light" ? "Switch to dark mode" : "Switch to light mode"}
          >
            {theme === "light" ? (
              <Moon className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Sun className="h-4 w-4" aria-hidden="true" />
            )}
            {theme === "light" ? "Dark mode" : "Light mode"}
          </Button>
          <Button variant="ghost" size="icon" onClick={handleLogout} aria-label="Sign out">
            <LogOut className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>
        <p className="mt-3 px-1 text-[11px] leading-snug text-[var(--text-muted)]">
          This is a budgeting aid, not financial advice.
        </p>
      </aside>

      {/* Mobile top bar */}
      <header className="flex md:hidden items-center justify-between border-b border-[var(--border)] bg-[var(--surface)] px-4 py-3">
        <div className="flex items-center gap-2 font-semibold">
          <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-[var(--accent)] text-[var(--accent-fg)]">
            <Wallet className="h-4 w-4" aria-hidden="true" />
          </span>
          <span>Budget Buddy</span>
          {session?.user.is_demo && (
            <span className="rounded bg-[var(--warning-soft)] px-1.5 py-0.5 text-[10px] font-semibold uppercase text-[var(--warning)]">
              Demo
            </span>
          )}
        </div>
        <div className="flex items-center gap-1">
          <Button
            variant="ghost"
            size="icon"
            onClick={toggleTheme}
            aria-label={theme === "light" ? "Switch to dark mode" : "Switch to light mode"}
          >
            {theme === "light" ? (
              <Moon className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Sun className="h-4 w-4" aria-hidden="true" />
            )}
          </Button>
          <Button variant="ghost" size="icon" onClick={handleLogout} aria-label="Sign out">
            <LogOut className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>
      </header>

      <main className="flex-1 w-full max-w-4xl mx-auto px-4 py-6 sm:px-6 pb-24 md:pb-8">
        {children}
        <p className="mt-8 text-center text-xs text-[var(--text-muted)] md:hidden">
          This is a budgeting aid, not financial advice.
        </p>
      </main>

      {/* Mobile bottom nav (only real working Phase 1-2 routes) */}
      <nav
        className="fixed bottom-0 inset-x-0 flex md:hidden border-t border-[var(--border)] bg-[var(--surface)]"
        aria-label="Mobile navigation"
      >
        <NavLink to="/" end className={mobileLinkClass}>
          <Home className="h-5 w-5" aria-hidden="true" />
          Home
        </NavLink>
        <NavLink to="/transactions" className={mobileLinkClass}>
          <ReceiptText className="h-5 w-5" aria-hidden="true" />
          Txns
        </NavLink>
        <NavLink to="/add" className={mobileLinkClass}>
          <PlusCircle className="h-5 w-5" aria-hidden="true" />
          Add
        </NavLink>
        <NavLink to="/profile" className={mobileLinkClass}>
          <User className="h-5 w-5" aria-hidden="true" />
          Profile
        </NavLink>
      </nav>
    </div>
  );
}
