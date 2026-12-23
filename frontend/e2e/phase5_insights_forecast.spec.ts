import { expect, test } from "@playwright/test";
import path from "node:path";

const SHOTS_DIR = path.resolve(import.meta.dirname, "../../docs/screenshots");

test("phase 5: review groups, forecast vs baseline, recurring paid status, what-if, anomalies, insights", async ({
  page,
}) => {
  const consoleErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  await page.goto("/auth");
  await page.getByRole("button", { name: "Try with demo data" }).click();
  await expect(page.getByRole("heading", { name: /Hi, Aarav \(Demo\)/i })).toBeVisible();
  await expect(page.getByText("Month-end forecast")).toBeVisible();
  await expect(page.getByText("Top insights")).toBeVisible();
  await page.waitForTimeout(300);
  await page.screenshot({
    path: path.join(SHOTS_DIR, "phase5_home_desktop.png"),
    fullPage: true,
  });

  // Grouped needs-review resolution on Transactions page.
  await page.getByRole("link", { name: "Transactions", exact: true }).click();
  await expect(page.getByText("Needs review — grouped by merchant")).toBeVisible();
  await page.screenshot({
    path: path.join(SHOTS_DIR, "phase5_review_groups.png"),
    fullPage: false,
  });

  // Resolve the first grouped merchant in one click!
  const firstSelect = page.locator("select[aria-label^='Category for ']").first();
  await firstSelect.selectOption({ label: "Other" });
  await page.locator("button:has-text('Apply to all')").first().click();
  await expect(page.getByText(/Applied rule "/)).toBeVisible();

  // Insights & Forecast hub.
  await page.getByRole("link", { name: "Insights", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Insights & Forecast" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Why?" }).first()).toBeVisible();
  await page.waitForTimeout(250);
  await page.screenshot({
    path: path.join(SHOTS_DIR, "phase5_insights.png"),
    fullPage: true,
  });

  // Forecast tab + Why drawer.
  await page.getByRole("tab", { name: /Forecast/i }).click();
  await expect(page.getByText("Forecast accuracy vs simple baseline (backtest)")).toBeVisible();
  await page.waitForTimeout(250);
  await page.screenshot({
    path: path.join(SHOTS_DIR, "phase5_forecast.png"),
    fullPage: true,
  });
  await page.getByRole("button", { name: "Why forecast?" }).click();
  await expect(page.getByText("blended_variable_forecast")).toBeVisible();
  await page.screenshot({
    path: path.join(SHOTS_DIR, "phase5_why_forecast.png"),
  });
  await page.getByRole("button", { name: "Close Why panel" }).click();

  // Recurring tab — confirm first detected recurring item.
  await page.getByRole("tab", { name: /Recurring/i }).click();
  await expect(page.getByRole("button", { name: "Confirm" }).first()).toBeVisible();
  await page.getByRole("button", { name: "Confirm" }).first().click();
  await expect(page.getByText(/Confirmed!/i)).toBeVisible();
  await page.screenshot({
    path: path.join(SHOTS_DIR, "phase5_recurring.png"),
    fullPage: true,
  });

  // What-If simulator tab.
  await page.getByRole("tab", { name: /What-If/i }).click();
  await expect(page.getByText("Live scenario result")).toBeVisible();
  await page.waitForTimeout(400);
  await page.screenshot({
    path: path.join(SHOTS_DIR, "phase5_whatif.png"),
    fullPage: true,
  });

  // Unusual (Anomalies) tab.
  await page.getByRole("tab", { name: /Unusual/i }).click();
  await expect(page.getByRole("button", { name: "Mark expected" }).first()).toBeVisible();
  await page.waitForTimeout(250);
  await page.screenshot({
    path: path.join(SHOTS_DIR, "phase5_anomalies.png"),
    fullPage: true,
  });

  // Profile: verify merchant rule counter is > 0 after bulk apply, Model Report removed from nav,
  // and "About the AI" links to Technical details.
  await expect(page.getByRole("link", { name: "Model Report" })).toHaveCount(0);
  await page.getByRole("link", { name: "Profile & Cycle" }).click();
  await expect(page.getByRole("heading", { name: "About the AI" })).toBeVisible();
  await expect(page.getByText(/applied to [1-9]\d* transaction\(s\)/)).toBeVisible();
  await expect(page.getByText("used 0 time(s)")).toHaveCount(0);
  await page.waitForTimeout(200);
  await page.screenshot({
    path: path.join(SHOTS_DIR, "phase8_profile_about_ai.png"),
    fullPage: true,
  });

  expect(consoleErrors).toEqual([]);
});
