/**
 * Typed API client handling HttpOnly cookies and X-CSRF-Token automatically.
 * The CSRF token is stored strictly in memory (never localStorage) and refreshed
 * from `/api/v1/auth/me`, `/login`, or `/register`.
 */

export interface ApiErrorDetail {
  field: string;
  issue: string;
}

export interface ApiErrorPayload {
  error: {
    code: string;
    message: string;
    details: ApiErrorDetail[];
    request_id: string;
  };
}

export class ApiError extends Error {
  status: number;
  code: string;
  details: ApiErrorDetail[];
  requestId: string;

  constructor(status: number, payload: ApiErrorPayload["error"]) {
    super(payload.message);
    this.name = "ApiError";
    this.status = status;
    this.code = payload.code;
    this.details = payload.details;
    this.requestId = payload.request_id;
  }
}

let inMemoryCsrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  inMemoryCsrfToken = token;
}

export function getCsrfToken(): string | null {
  return inMemoryCsrfToken;
}

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);

  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (MUTATING_METHODS.has(method) && inMemoryCsrfToken) {
    headers.set("X-CSRF-Token", inMemoryCsrfToken);
  }

  const response = await fetch(`/api/v1${path}`, {
    ...init,
    method,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let payload: ApiErrorPayload["error"] = {
      code: `HTTP_${response.status}`,
      message: "Something went wrong. Please try again.",
      details: [],
      request_id: "unknown",
    };
    try {
      const json = (await response.json()) as Partial<ApiErrorPayload>;
      if (json.error) payload = json.error;
    } catch {
      // Non-JSON error (e.g., proxy down) keeps friendly fallback message.
    }
    throw new ApiError(response.status, payload);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

// --- Phase 1 Auth & Profile Types ---

export type BudgetCycleMode = "calendar" | "income_day";

export interface CycleSummary {
  start: string;
  end: string;
  mode: BudgetCycleMode;
  income_day: number;
  total_days: number;
  days_elapsed: number;
  days_remaining_incl_today: number;
  cycle_key: string;
  label: string;
}

export interface UserProfile {
  id: string;
  email: string;
  display_name: string;
  is_demo: boolean;
  onboarding_completed: boolean;
  monthly_income_paise: number | null;
  income_day: number;
  budget_cycle_mode: BudgetCycleMode;
  monthly_savings_target_paise: number;
  monthly_total_budget_paise: number | null;
  timezone: string;
  created_at: string;
}

export const AUTH_QUERY_KEY = ["auth", "me"] as const;

export interface AuthSessionResponse {
  user: UserProfile;
  csrf_token: string;
  active_cycle: CycleSummary;
  disclaimer: string;
}

export interface SessionCheckResponse {
  authenticated: boolean;
  session: AuthSessionResponse | null;
  disclaimer: string;
}
