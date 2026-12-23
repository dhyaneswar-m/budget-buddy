import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AUTH_QUERY_KEY,
  apiFetch,
  setCsrfToken,
  type AuthSessionResponse,
  type SessionCheckResponse,
} from "@/lib/api";

interface AuthContextValue {
  session: AuthSessionResponse | null;
  isLoading: boolean;
  setSession: (session: AuthSessionResponse | null) => void;
  refreshSession: () => Promise<void>;
}

const AuthContext = React.createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();

  const query = useQuery<AuthSessionResponse | null>({
    queryKey: AUTH_QUERY_KEY,
    queryFn: async () => {
      const data = await apiFetch<SessionCheckResponse>("/auth/session");
      if (!data.authenticated || !data.session) {
        setCsrfToken(null);
        return null;
      }
      setCsrfToken(data.session.csrf_token);
      return data.session;
    },
    retry: false,
    staleTime: 60_000,
  });

  const setSession = React.useCallback(
    (next: AuthSessionResponse | null) => {
      setCsrfToken(next?.csrf_token ?? null);
      queryClient.setQueryData(AUTH_QUERY_KEY, next);
    },
    [queryClient]
  );

  const refreshSession = React.useCallback(async () => {
    await queryClient.invalidateQueries({ queryKey: AUTH_QUERY_KEY });
  }, [queryClient]);

  return (
    <AuthContext.Provider
      value={{
        session: query.data ?? null,
        isLoading: query.isLoading,
        setSession,
        refreshSession,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthContextValue {
  const ctx = React.useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
