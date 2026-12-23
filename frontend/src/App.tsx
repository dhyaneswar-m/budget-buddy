import * as React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "@/components/layout/AppShell";
import { ThemeProvider } from "@/components/ThemeProvider";
import { AuthPage } from "@/features/auth/AuthPage";
import { AuthProvider, useAuth } from "@/features/auth/AuthProvider";

// Route-level code splitting keeps the initial login bundle small and fast.
const HomePage = React.lazy(() =>
  import("@/features/home/HomePage").then((m) => ({ default: m.HomePage }))
);
const OnboardingPage = React.lazy(() =>
  import("@/features/onboarding/OnboardingPage").then((m) => ({ default: m.OnboardingPage }))
);
const TransactionsPage = React.lazy(() =>
  import("@/features/transactions/TransactionsPage").then((m) => ({ default: m.TransactionsPage }))
);
const AddImportPage = React.lazy(() =>
  import("@/features/add/AddImportPage").then((m) => ({ default: m.AddImportPage }))
);
const BudgetsPage = React.lazy(() =>
  import("@/features/budgets/BudgetsPage").then((m) => ({ default: m.BudgetsPage }))
);
const GoalsPage = React.lazy(() =>
  import("@/features/goals/GoalsPage").then((m) => ({ default: m.GoalsPage }))
);
const InsightsPage = React.lazy(() =>
  import("@/features/insights/InsightsPage").then((m) => ({ default: m.InsightsPage }))
);
const ModelReportPage = React.lazy(() =>
  import("@/features/model-report/ModelReportPage").then((m) => ({ default: m.ModelReportPage }))
);
const ProfilePage = React.lazy(() =>
  import("@/features/profile/ProfilePage").then((m) => ({ default: m.ProfilePage }))
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

function RouteFallback() {
  return (
    <div className="py-12 text-center text-sm text-[var(--text-muted)]" role="status">
      Loading page…
    </div>
  );
}

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { session, isLoading } = useAuth();
  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[var(--bg)] text-[var(--text-muted)] text-sm">
        Loading Budget Buddy…
      </div>
    );
  }
  if (!session) {
    return <Navigate to="/auth" replace />;
  }
  return (
    <AppShell>
      <React.Suspense fallback={<RouteFallback />}>{children}</React.Suspense>
    </AppShell>
  );
}

function PublicAuthRoute() {
  const { session, isLoading } = useAuth();
  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[var(--bg)] text-[var(--text-muted)] text-sm">
        Loading Budget Buddy…
      </div>
    );
  }
  if (session) {
    return <Navigate to="/" replace />;
  }
  return <AuthPage />;
}

export function App() {
  return (
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/auth" element={<PublicAuthRoute />} />
              <Route
                path="/"
                element={
                  <ProtectedRoute>
                    <HomePage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/onboarding"
                element={
                  <ProtectedRoute>
                    <OnboardingPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/transactions"
                element={
                  <ProtectedRoute>
                    <TransactionsPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/add"
                element={
                  <ProtectedRoute>
                    <AddImportPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/budgets"
                element={
                  <ProtectedRoute>
                    <BudgetsPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/goals"
                element={
                  <ProtectedRoute>
                    <GoalsPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/insights"
                element={
                  <ProtectedRoute>
                    <InsightsPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/model-report"
                element={
                  <ProtectedRoute>
                    <ModelReportPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/profile"
                element={
                  <ProtectedRoute>
                    <ProfilePage />
                  </ProtectedRoute>
                }
              />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </BrowserRouter>
        </AuthProvider>
      </QueryClientProvider>
    </ThemeProvider>
  );
}
export default App;
