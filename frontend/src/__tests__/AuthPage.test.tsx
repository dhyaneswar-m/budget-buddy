import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { ThemeProvider } from "@/components/ThemeProvider";
import { AuthPage } from "@/features/auth/AuthPage";
import { AuthProvider } from "@/features/auth/AuthProvider";

function renderAuthPage() {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          authenticated: false,
          session: null,
          disclaimer: "This is a budgeting aid, not financial advice.",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    )
  );

  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <ThemeProvider>
      <QueryClientProvider client={client}>
        <AuthProvider>
          <MemoryRouter>
            <AuthPage />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>
    </ThemeProvider>
  );
}

describe("AuthPage", () => {
  it("switches between sign in and create account tabs and validates empty input", async () => {
    const user = userEvent.setup();
    renderAuthPage();

    expect(screen.getByText(/This is a budgeting aid, not financial advice/i)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /create account/i }));
    await user.click(screen.getByRole("button", { name: /create account/i }));

    expect(await screen.findByText(/Enter your name/i)).toBeInTheDocument();
    expect(screen.getByText(/Enter a valid email address/i)).toBeInTheDocument();
    expect(screen.getByText(/Use at least 8 characters/i)).toBeInTheDocument();
  });
});
