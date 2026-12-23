import { expect, test } from "@playwright/test";
import path from "node:path";

const SHOTS_DIR = path.resolve(import.meta.dirname, "../../docs/screenshots");

test("demo mode populates real dashboard, Why safe-to-spend, budgets, goals, dark & 360px", async ({
  page,
}) => {
  const consoleErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  await page.goto("/auth");
  await page.getByRole("button", { name: "Try with demo data" }).click();

  await expect(page.getByRole("heading", { name: /Hi, Aarav \(Demo\)/i })).toBeVisible();
  await expect(page.getByText("Demo", { exact: true }).first()).toBeVisible();
  await expect(page.getByText(/Safe to spend today/i)).toBeVisible();
  await expect(page.getByText(/low-confidence item\(s\) to review/i)).toBeVisible();
  await page.waitForTimeout(500);
  await page.screenshot({
    path: path.join(SHOTS_DIR, "phase4_dashboard_desktop.png"),
    fullPage: true,
  });

  // Open Safe-to-Spend "Why?" drawer.
  await page.getByRole("button", { name: /^Why ₹/ }).click();
  await expect(page.getByText("safe_to_spend_formula")).toBeVisible();
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(SHOTS_DIR, "phase4_why_safe_to_spend.png") });
  await page.getByRole("button", { name: "Close Why panel" }).click();

  // Budgets page.
  await page.getByRole("link", { name: "Budgets", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Budgets" })).toBeVisible();
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(SHOTS_DIR, "phase4_budgets.png"), fullPage: true });

  // Goals page.
  await page.getByRole("link", { name: "Goals", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Savings Goals" })).toBeVisible();
  await expect(page.getByText("Emergency Fund (3 mo)")).toBeVisible();
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(SHOTS_DIR, "phase4_goals.png"), fullPage: true });

  // Dark mode + 360px mobile Dashboard check.
  await page.getByRole("link", { name: "Home", exact: true }).click();
  await page.getByRole("button", { name: /Switch to dark mode|Switch to light mode/i }).click();
  await page.waitForTimeout(400);
  await page.screenshot({
    path: path.join(SHOTS_DIR, "phase4_dashboard_dark.png"),
    fullPage: true,
  });

  await page.setViewportSize({ width: 360, height: 800 });
  await page.mouse.move(0, 0);
  await page.waitForTimeout(300);
  await page.screenshot({
    path: path.join(SHOTS_DIR, "phase4_dashboard_mobile_360.png"),
    fullPage: false,
  });

  expect(consoleErrors).toEqual([]);
});
