import { expect, test } from "@playwright/test";
import path from "node:path";

const SAMPLE_CSV = path.resolve(import.meta.dirname, "../../sample_data/sample_upi_statement.csv");
const SAMPLE_SMS = path.resolve(import.meta.dirname, "../../sample_data/sample_sms_messages.txt");
const SHOTS_DIR = path.resolve(import.meta.dirname, "../../docs/screenshots");

import fs from "node:fs";

test("onboard, import CSV twice (dedup), and parse SMS ignoring OTP/unrelated", async ({
  page,
}) => {
  fs.mkdirSync(SHOTS_DIR, { recursive: true });
  const consoleErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  const email = `phase2-${Date.now()}@example.com`;
  await page.goto("/auth");
  await page.getByRole("tab", { name: "Create account" }).click();
  await page.getByLabel("Your name").fill("Meera");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("BudgetPass123!");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: /Hi, Meera/i })).toBeVisible();

  // Complete <1 min onboarding.
  await page.getByRole("link", { name: "Finish setup" }).click();
  await page.getByLabel("Monthly income / allowance (₹)").fill("50000");
  await page.getByLabel("Monthly savings goal (₹)").fill("10000");
  await page.getByRole("button", { name: "Finish setup" }).click();
  await expect(page.getByText(/Safe to spend today/i)).toBeVisible();

  // Upload sample CSV.
  await page.getByRole("link", { name: "Add / Import", exact: true }).click();
  await page.getByRole("tab", { name: "CSV import" }).click();
  await page.getByLabel(/Upload bank or UPI statement/i).setInputFiles(SAMPLE_CSV);
  await expect(page.getByText("Row error report (2 skipped)")).toBeVisible();
  await expect(page.getByRole("button", { name: "Import 13 transaction(s)" })).toBeVisible();
  await page.screenshot({ path: path.join(SHOTS_DIR, "phase2_csv_preview.png"), fullPage: true });
  await page.getByRole("button", { name: "Import 13 transaction(s)" }).click();
  await expect(page.getByText(/Import completed/i)).toBeVisible();
  await expect(page.getByText(/Imported 13 · Skipped duplicates 1 · Row errors 2/i)).toBeVisible();

  // Re-upload identical CSV -> 0 new rows imported!
  await page.getByLabel(/Upload bank or UPI statement/i).setInputFiles(SAMPLE_CSV);
  await expect(page.getByRole("button", { name: "Import 0 transaction(s)" })).toBeVisible();
  await page.getByRole("button", { name: "Import 0 transaction(s)" }).click();
  await expect(page.getByText(/Imported 0 · Skipped duplicates 14 · Row errors 2/i)).toBeVisible();

  // Confirm both genuine Chai Point ₹50 payments exist.
  await page.getByRole("link", { name: "View imported transactions →" }).click();
  await page.waitForTimeout(300);
  await page.screenshot({
    path: path.join(SHOTS_DIR, "phase2_transactions_desktop.png"),
    fullPage: true,
  });
  await page.getByLabel("Search transactions").fill("Chai Point");
  await expect(page.getByText("2 total")).toBeVisible();

  // Paste sample SMS -> 3 parsed, 3 ignored (OTP, balance, promo).
  await page.getByRole("link", { name: "Add / Import", exact: true }).click();
  await page.getByRole("tab", { name: "Paste SMS" }).click();
  const smsText = fs.readFileSync(SAMPLE_SMS, "utf-8");
  await page.getByLabel(/Paste bank \/ UPI SMS/i).fill(smsText);
  await page.getByRole("button", { name: "Parse SMS preview" }).click();
  await expect(page.getByText("Ready to confirm (3) — not saved yet")).toBeVisible();
  await expect(page.getByText(/Ignored messages \(3/i)).toBeVisible();
  await page.screenshot({ path: path.join(SHOTS_DIR, "phase2_sms_preview.png"), fullPage: true });
  await page.getByRole("button", { name: "Confirm & save selected" }).click();
  await expect(page.getByText(/Saved 3 confirmed SMS transaction/i)).toBeVisible();

  expect(consoleErrors).toEqual([]);
});
