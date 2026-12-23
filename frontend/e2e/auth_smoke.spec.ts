import { expect, test } from "@playwright/test";

test("register, view active cycle, update profile cycle mode, sign out, and sign in", async ({
  page,
}) => {
  const consoleErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  const uniqueEmail = `student-${Date.now()}@example.com`;
  await page.goto("/auth");
  await expect(page.getByText("Budget Buddy")).toBeVisible();

  await page.getByRole("tab", { name: "Create account" }).click();
  await page.getByLabel("Your name").fill("Aarav");
  await page.getByLabel("Email").fill(uniqueEmail);
  await page.getByLabel("Password").fill("BudgetPass123!");
  await page.getByRole("button", { name: "Create account" }).click();

  await expect(page.getByRole("heading", { name: /Hi, Aarav/i })).toBeVisible();
  await expect(page.getByText(/Safe to spend today/i)).toBeVisible();

  await page.getByRole("link", { name: /Profile & Cycle/i }).click();
  await page.getByLabel("Monthly income (₹)").fill("45000");
  await page.getByLabel("Budget cycle mode").selectOption("income_day");
  await page.getByLabel("Income day (1–31)").fill("25");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText(/Saved\. Your active budget cycle is updated\./i)).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();

  await page.getByLabel("Email").fill(uniqueEmail);
  await page.getByLabel("Password").fill("BudgetPass123!");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: /Hi, Aarav/i })).toBeVisible();
  await expect(page.getByText(/Safe to spend today/i)).toBeVisible();

  expect(consoleErrors).toEqual([]);
});
