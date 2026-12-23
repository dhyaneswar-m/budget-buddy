# 3-Minute Demo Script — Budget Buddy

**Goal:** Show all 4 core questions, honest Explainable AI, safe deduplication/accounting, and the what-if planner in 180 seconds using only synthetic demo data.

**Before presenting:** Start the app via `docker compose up --build -d` (or `.\scripts\dev.ps1`) and open `http://localhost:5173/auth`.

---

## 0:00 – 0:25 | Problem & Zero-Friction Demo Launch
- **Do:** Point at `/auth`. Say: *"Young earners in India mostly pay by UPI and lose track before payday. Budget Buddy runs 100% offline with zero paid APIs, stores money in integer paise, displays dates like `Dec 5` without timezone shifting, and explains every number."*
- **Click:** **Try with demo data** → creates an isolated `Aarav (Demo)` account with 6 months of synthetic data routed through the **real** ML categoriser (no hardcoded labels), auto-purged after 24 hours.

## 0:25 – 0:55 | The 4 Questions in 10 Seconds (Home)
- **Show:**
  1. **Safe to spend today** (hero number).
  2. **Spent vs Budget** (`80%` / `100%` alerts).
  3. **Month-end forecast** (likely range + **`Low confidence`** badge because unconfirmed bills inflate the past backtest error!).
  4. **Where your money went** (untruncated donut legend — note SIP `₹8,000` is excluded from spending!).
- **Click:** **Why ₹...?** → point at exact additive INR rows and `Sum ✓`, formatted dates like `Dec 1 to Dec 31`. Press **`Escape`** to close (keyboard-accessible, returns focus!).

## 0:55 – 1:25 | Grouped Review & Per-User Learning (Transactions)
- **Click:** **Transactions**.
- **Show:** **Needs review — grouped by merchant** collapses 29 low-confidence items into **4 cards** (e.g. `Udupi Darshini` × 16, `RAPIDO BIKE RIDE` × 11, opaque strings like `QXZVPLMK 448811`).
- **Action:** Pick `Food & Dining` for `Udupi Darshini` and click **Apply to all 16**. Point out: *"One correction fixes all 16 rows and saves a rule strictly for this user — never leaking to other users."*

## 1:25 – 2:00 | Recurring Bills, No Double-Counting & Leak-Free Forecast (Insights)
- **Click:** **Insights → Recurring**.
- **Show:** Only **5 expense bills** appear (`UPI-HOUSE RENT OWNER`, `BESCOM`, `ACT Fibernet`, `Netflix`, `Spotify`). Point out the **`₹8,000` SIP is intentionally excluded** so it never double-counts against the savings goal, and every paid bill shows **`Already paid this cycle (₹0 still due)`** with short dates like `Dec 2` / `Jan 2, 2027`.
- **Click:** **Confirm** on `UPI-HOUSE RENT OWNER`, then open **Insights → Forecast**.
- **Show:** **Why forecast?** (`spent + recurring due + variable rate × remaining days = total`), plus the **point-in-time leak-free backtest** table comparing against the naive linear run-rate baseline (`MAPE 42.2%` unconfirmed → **`30.8%`** confirmed vs `62.5%` baseline; still honestly labeled **Low confidence** because `30.8% ≥ 25%`!).

## 2:00 – 2:30 | What-If & Unusual Spending
- **Click:** **What-If**. Drag **Food & Dining** slider to **`-30%`**. Point out it calls the **exact same `compute_forecast_pure()` function** as Home, showing rupee savings, safe-to-spend shift, and goal timeline change.
- **Click:** **Unusual**. Show `₹2,400 on Food & Dining is 4.9× your typical ₹489 order` (leave-one-out median & MAD), click **Why?**, and mention low-history categories (`Health`) are skipped honestly.

## 2:30 – 3:00 | Profile, Rule Counter, About the AI & Close
- **Click:** **Profile & Cycle**.
  - Point out `Your personal merchant rules` shows **`applied to 16 transaction(s)`** (real count from bulk apply + future matches).
  - Show **About the AI** (plain-language note: can be wrong, synthetic training data only, corrections stay strictly per account).
  - Click **Technical details →** to open the Model Report. Quote the honest headline: **`69.67%` name-only unseen accuracy** vs **`59.33%` word baseline** (noting the report's `72.5%` figure includes inputs with memorised synthetic notes).
  - Mention **Export your data** (CSV formula-injection safe / JSON) and **Delete account**. Close with: *"This is a budgeting aid, not financial advice."*
