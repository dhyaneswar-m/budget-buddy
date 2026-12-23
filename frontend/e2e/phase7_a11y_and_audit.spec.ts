import { expect, test } from "@playwright/test";
import path from "node:path";

const SHOTS_DIR = path.resolve(import.meta.dirname, "../../docs/screenshots");

test("phase 7 audit: fixed Why label, colour contrast (light & dark), keyboard-only nav", async ({
  page,
}) => {
  const consoleErrors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text());
  });

  // 1. Auth screen contrast audit (light).
  await page.goto("/auth");
  await expect(page.getByRole("button", { name: "Try with demo data" })).toBeVisible();

  const auditContrast = async (label: string) => {
    return page.evaluate((screenLabel) => {
      const parseRgba = (raw: string): [number, number, number, number] | null => {
        const m = raw.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([0-9.]+))?\)/);
        if (!m) return null;
        return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])];
      };
      const lin = (v: number) => {
        const s = v / 255;
        return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
      };
      const lum = ([r, g, b]: [number, number, number]) =>
        0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
      const blend = (
        fg: [number, number, number, number],
        bg: [number, number, number]
      ): [number, number, number] => [
        Math.round(fg[0] * fg[3] + bg[0] * (1 - fg[3])),
        Math.round(fg[1] * fg[3] + bg[1] * (1 - fg[3])),
        Math.round(fg[2] * fg[3] + bg[2] * (1 - fg[3])),
      ];
      const getEffectiveBg = (el: Element): [number, number, number] => {
        const chain: [number, number, number, number][] = [];
        let cur: Element | null = el;
        while (cur) {
          const parsed = parseRgba(getComputedStyle(cur).backgroundColor);
          if (parsed && parsed[3] > 0) chain.push(parsed);
          cur = cur.parentElement;
        }
        let rgb: [number, number, number] = [255, 255, 255];
        for (let i = chain.length - 1; i >= 0; i--) rgb = blend(chain[i], rgb);
        return rgb;
      };

      const failures: Array<{
        screen: string;
        tag: string;
        text: string;
        fg: string;
        bg: string;
        ratio: number;
        required: number;
      }> = [];
      let checked = 0;

      const all = document.querySelectorAll("h1,h2,h3,p,a,button,span,label,td,th,li,div");
      for (const el of all) {
        if (el.children.length > 0) continue;
        const text = (el.textContent ?? "").trim();
        if (!text || text.length < 2) continue;
        const rect = el.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) continue;
        const cs = getComputedStyle(el);
        if (cs.visibility === "hidden" || Number(cs.opacity) === 0) continue;
        // Skip intentionally disabled buttons from AA text contrast check.
        if (el.closest("button:disabled")) continue;
        const fgRaw = parseRgba(cs.color);
        if (!fgRaw) continue;
        const bgRgb = getEffectiveBg(el);
        const fgRgb = blend(fgRaw, bgRgb);
        const l1 = Math.max(lum(fgRgb), lum(bgRgb));
        const l2 = Math.min(lum(fgRgb), lum(bgRgb));
        const ratio = Number(((l1 + 0.05) / (l2 + 0.05)).toFixed(2));
        const px = Number.parseFloat(cs.fontSize);
        const bold = Number.parseInt(cs.fontWeight, 10) >= 700;
        const isLarge = px >= 24 || (bold && px >= 18.66);
        const required = isLarge ? 3.0 : 4.5;
        checked++;
        if (ratio < required) {
          failures.push({
            screen: screenLabel,
            tag: el.tagName.toLowerCase(),
            text: text.slice(0, 40),
            fg: `rgb(${fgRgb.join(",")})`,
            bg: `rgb(${bgRgb.join(",")})`,
            ratio,
            required,
          });
        }
      }
      return { screen: screenLabel, checked, failures: failures.slice(0, 12) };
    }, label);
  };

  const results = [];
  results.push(await auditContrast("/auth (light)"));

  // Start isolated demo session.
  await page.getByRole("button", { name: "Try with demo data" }).click();
  await expect(page.getByRole("heading", { name: /Hi, Aarav \(Demo\)/i })).toBeVisible();

  // Keyboard-only check: Tab -> Skip to main content -> Enter focuses #main-content.
  await page.keyboard.press("Tab");
  const skipLink = page.getByRole("link", { name: "Skip to main content" });
  await expect(skipLink).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#main-content")).toBeFocused();

  // Keyboard-only open Why forecast? -> assert NO "please choose" -> Escape returns focus!
  const whyBtn = page.getByRole("button", { name: "Why forecast?" });
  await whyBtn.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText(/Low confidence ·/)).toBeVisible();
  await expect(dialog.getByText(/please choose/i)).toHaveCount(0);
  await page.screenshot({ path: path.join(SHOTS_DIR, "phase7_why_forecast_fixed.png") });
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(whyBtn).toBeFocused();

  // Contrast audit across all authenticated screens (light mode).
  const routes = [
    { path: "/", label: "Home (light)" },
    { path: "/transactions", label: "Transactions (light)" },
    { path: "/add", label: "Add/Import (light)" },
    { path: "/budgets", label: "Budgets (light)" },
    { path: "/goals", label: "Goals (light)" },
    { path: "/insights", label: "Insights (light)" },
    { path: "/model-report", label: "Model Report (light)" },
    { path: "/profile", label: "Profile (light)" },
  ];
  for (const r of routes) {
    await page.goto(r.path);
    await expect(page.locator("#main-content h1").first()).toBeVisible();
    await page.waitForTimeout(600);
    results.push(await auditContrast(r.label));
  }

  // Toggle dark mode and re-audit core screens.
  await page.getByRole("button", { name: /Switch to dark mode/i }).click();
  for (const r of [
    { path: "/", label: "Home (dark)" },
    { path: "/insights?tab=forecast", label: "Forecast (dark)" },
    { path: "/transactions", label: "Transactions (dark)" },
    { path: "/profile", label: "Profile (dark)" },
  ]) {
    await page.goto(r.path);
    await expect(page.locator("#main-content h1").first()).toBeVisible();
    await page.waitForTimeout(600);
    results.push(await auditContrast(r.label));
  }

  console.log("CONTRAST_AUDIT=" + JSON.stringify(results, null, 2));
  expect(consoleErrors).toEqual([]);
});
