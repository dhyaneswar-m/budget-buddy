import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, FlaskConical, Moon, ShieldCheck, Sun, Wallet } from "lucide-react";
import * as React from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import { useTheme } from "@/components/ThemeProvider";
import { Button } from "@/components/ui/button";
import { Card, Input, Label } from "@/components/ui/primitives";
import { ApiError, apiFetch, type AuthSessionResponse } from "@/lib/api";
import { phase4Api } from "@/lib/phase4Api";
import { loginSchema, registerSchema, type LoginValues, type RegisterValues } from "@/lib/schemas";
import { useAuth } from "./AuthProvider";

type Mode = "login" | "register";

export function AuthPage() {
  const [mode, setMode] = React.useState<Mode>("login");
  const [serverError, setServerError] = React.useState<string | null>(null);
  const [demoLoading, setDemoLoading] = React.useState(false);
  const { setSession } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const navigate = useNavigate();

  const loginForm = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "" },
  });

  const registerForm = useForm<RegisterValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: { display_name: "", email: "", password: "" },
  });

  const handleLogin = loginForm.handleSubmit(async (values) => {
    setServerError(null);
    try {
      const data = await apiFetch<AuthSessionResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify(values),
      });
      setSession(data);
      navigate("/", { replace: true });
    } catch (err) {
      setServerError(
        err instanceof ApiError ? err.message : "Could not sign in right now. Please try again."
      );
    }
  });

  const handleRegister = registerForm.handleSubmit(async (values) => {
    setServerError(null);
    try {
      const data = await apiFetch<AuthSessionResponse>("/auth/register", {
        method: "POST",
        body: JSON.stringify(values),
      });
      setSession(data);
      navigate("/", { replace: true });
    } catch (err) {
      setServerError(
        err instanceof ApiError
          ? err.message
          : "Could not create your account right now. Please try again."
      );
    }
  });

  const handleTryDemo = async () => {
    setServerError(null);
    setDemoLoading(true);
    try {
      const data = await phase4Api.startDemo();
      setSession(data);
      navigate("/", { replace: true });
    } catch (err) {
      setServerError(err instanceof ApiError ? err.message : "Could not load demo data right now.");
    } finally {
      setDemoLoading(false);
    }
  };

  const switchMode = (next: Mode) => {
    setServerError(null);
    setMode(next);
  };

  return (
    <div className="min-h-screen flex flex-col bg-[var(--bg)] text-[var(--text)]">
      <header className="flex items-center justify-between px-4 py-3 sm:px-6 max-w-5xl w-full mx-auto">
        <div className="flex items-center gap-2 font-semibold text-lg tracking-tight">
          <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-[var(--accent)] text-[var(--accent-fg)]">
            <Wallet className="h-5 w-5" aria-hidden="true" />
          </span>
          <span>Budget Buddy</span>
        </div>
        <Button
          variant="ghost"
          size="icon"
          onClick={toggleTheme}
          aria-label={theme === "light" ? "Switch to dark mode" : "Switch to light mode"}
        >
          {theme === "light" ? (
            <Moon className="h-5 w-5" aria-hidden="true" />
          ) : (
            <Sun className="h-5 w-5" aria-hidden="true" />
          )}
        </Button>
      </header>

      <main className="flex-1 flex items-center justify-center px-4 py-6 sm:py-10">
        <div className="w-full max-w-md space-y-5">
          <div className="space-y-2 text-center">
            <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight">
              Know what you can safely spend today
            </h1>
            <p className="text-sm text-[var(--text-muted)]">
              Explainable personal budgeting built for INR &amp; UPI. Runs privately on your device.
            </p>
          </div>

          <Card className="space-y-5">
            <div
              className="grid grid-cols-2 rounded-xl bg-[var(--surface-muted)] p-1"
              role="tablist"
              aria-label="Authentication mode"
            >
              <button
                type="button"
                role="tab"
                aria-selected={mode === "login"}
                onClick={() => switchMode("login")}
                className={`h-9 rounded-lg text-sm font-medium transition-colors cursor-pointer ${
                  mode === "login"
                    ? "bg-[var(--surface)] text-[var(--text)] shadow-xs"
                    : "text-[var(--text-muted)]"
                }`}
              >
                Sign in
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "register"}
                onClick={() => switchMode("register")}
                className={`h-9 rounded-lg text-sm font-medium transition-colors cursor-pointer ${
                  mode === "register"
                    ? "bg-[var(--surface)] text-[var(--text)] shadow-xs"
                    : "text-[var(--text-muted)]"
                }`}
              >
                Create account
              </button>
            </div>

            {serverError && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-xl border border-[var(--danger)]/30 bg-[var(--danger-soft)] p-3 text-sm text-[var(--danger)]"
              >
                <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" aria-hidden="true" />
                <span>{serverError}</span>
              </div>
            )}

            {mode === "login" ? (
              <form onSubmit={handleLogin} className="space-y-4" noValidate>
                <div className="space-y-1.5">
                  <Label htmlFor="login-email">Email</Label>
                  <Input
                    id="login-email"
                    type="email"
                    autoComplete="email"
                    placeholder="you@example.com"
                    {...loginForm.register("email")}
                  />
                  {loginForm.formState.errors.email && (
                    <p className="text-xs text-[var(--danger)]">
                      {loginForm.formState.errors.email.message}
                    </p>
                  )}
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="login-password">Password</Label>
                  <Input
                    id="login-password"
                    type="password"
                    autoComplete="current-password"
                    placeholder="Your password"
                    {...loginForm.register("password")}
                  />
                  {loginForm.formState.errors.password && (
                    <p className="text-xs text-[var(--danger)]">
                      {loginForm.formState.errors.password.message}
                    </p>
                  )}
                </div>

                <Button
                  type="submit"
                  className="w-full"
                  size="lg"
                  disabled={loginForm.formState.isSubmitting}
                >
                  {loginForm.formState.isSubmitting ? "Signing in…" : "Sign in"}
                </Button>
              </form>
            ) : (
              <form onSubmit={handleRegister} className="space-y-4" noValidate>
                <div className="space-y-1.5">
                  <Label htmlFor="reg-name">Your name</Label>
                  <Input
                    id="reg-name"
                    type="text"
                    autoComplete="name"
                    placeholder="e.g. Aarav"
                    {...registerForm.register("display_name")}
                  />
                  {registerForm.formState.errors.display_name && (
                    <p className="text-xs text-[var(--danger)]">
                      {registerForm.formState.errors.display_name.message}
                    </p>
                  )}
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="reg-email">Email</Label>
                  <Input
                    id="reg-email"
                    type="email"
                    autoComplete="email"
                    placeholder="you@example.com"
                    {...registerForm.register("email")}
                  />
                  {registerForm.formState.errors.email && (
                    <p className="text-xs text-[var(--danger)]">
                      {registerForm.formState.errors.email.message}
                    </p>
                  )}
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="reg-password">Password</Label>
                  <Input
                    id="reg-password"
                    type="password"
                    autoComplete="new-password"
                    placeholder="Minimum 8 characters"
                    {...registerForm.register("password")}
                  />
                  {registerForm.formState.errors.password && (
                    <p className="text-xs text-[var(--danger)]">
                      {registerForm.formState.errors.password.message}
                    </p>
                  )}
                </div>

                <Button
                  type="submit"
                  className="w-full"
                  size="lg"
                  disabled={registerForm.formState.isSubmitting}
                >
                  {registerForm.formState.isSubmitting ? "Creating account…" : "Create account"}
                </Button>
              </form>
            )}
          </Card>

          <Card className="p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <div className="space-y-0.5">
              <div className="text-sm font-medium flex items-center gap-1.5">
                <FlaskConical className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
                Just exploring?
              </div>
              <p className="text-xs text-[var(--text-muted)]">
                Creates a private demo account with 6 months of realistic data (auto-deleted after
                24 hours).
              </p>
            </div>
            <Button
              variant="secondary"
              onClick={() => void handleTryDemo()}
              disabled={demoLoading}
              className="shrink-0"
            >
              {demoLoading ? "Loading demo…" : "Try with demo data"}
            </Button>
          </Card>

          <p className="flex items-center justify-center gap-1.5 text-xs text-[var(--text-muted)] text-center">
            <ShieldCheck className="h-4 w-4 shrink-0 text-[var(--accent)]" aria-hidden="true" />
            We never ask for bank passwords, PINs, OTPs, or card numbers.
          </p>
        </div>
      </main>

      <footer className="py-4 px-4 text-center text-xs text-[var(--text-muted)]">
        This is a budgeting aid, not financial advice.
      </footer>
    </div>
  );
}
