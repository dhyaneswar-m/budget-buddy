import { expect, test } from "@playwright/test";
import path from "node:path";

const SHOTS_DIR = path.resolve(import.meta.dirname, "../../docs/screenshots");

test("live suggestion, Why drawer, correction changes next prediction, and Model Report", async ({
  page,
}) => {
  const consoleErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  const email = `phase3-${Date.now()}@example.com`;
  await page.goto("/auth");
  await page.getByRole("tab", { name: "Create account" }).click();
  await page.getByLabel("Your name").fill("Siddharth");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("BudgetPass123!");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: /Hi, Siddharth/i })).toBeVisible();

  // Go to Quick Add -> type unknown/low-confidence merchant -> open Why? drawer.
  await page.getByRole("link", { name: "Add / Import", exact: true }).click();
  await page.getByLabel("Merchant or note").fill("UPI-BRIGHTMIND CLUB-7788@ybl");
  await expect(page.getByText(/Why\?/i).first()).toBeVisible();
  await page.getByRole("button", { name: "Why?" }).click();
  await expect(page.getByText(/Explainable AI/i)).toBeVisible();
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(SHOTS_DIR, "phase3_why_drawer.png") });

  // Teach Budget Buddy: correct it to Education inside the Why? sheet!
  await page.getByLabel("Correct category").selectOption({ label: "Education" });
  await page.getByRole("button", { name: "Save rule" }).click();

  // Next prediction for the same merchant with a NEW UPI ref must now hit user rule -> Education!
  await page.getByLabel("Merchant or note").fill("UPI-BRIGHTMIND CLUB-9944@okaxis");
  await expect(page.getByText(/Suggested:\s*Education/i)).toBeVisible();
  await expect(page.getByText(/high \(100%\)/i)).toBeVisible();

  // Model Report is intentionally removed from main nav and linked from Profile -> About the AI.
  await expect(page.getByRole("link", { name: "Model Report" })).toHaveCount(0);
  await page.getByRole("link", { name: "Profile & Cycle" }).click();
  await expect(page.getByRole("heading", { name: "About the AI" })).toBeVisible();
  await page.getByRole("link", { name: /Technical details/i }).click();
  await expect(page.getByRole("heading", { name: "ML Model Report" })).toBeVisible();
  await expect(page.getByText(/overlap = 0/i)).toBeVisible();
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(SHOTS_DIR, "phase3_model_report.png"), fullPage: true });

  expect(consoleErrors).toEqual([]);
});
