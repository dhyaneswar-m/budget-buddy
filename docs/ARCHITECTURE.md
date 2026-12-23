# Architecture Document — Budget Buddy

## 1. High-Level Architecture

Budget Buddy separates presentation, HTTP transport, business logic, persistence, and machine learning so every module can be tested and explained independently.

```mermaid
flowchart LR
    UI["React + Vite SPA\n(React.lazy routes, Recharts)"] -->|"Same-origin /api/v1\nHttpOnly cookie + CSRF"| API["FastAPI Routers\n(validation, auth, rate limit)"]
    API --> SVC["Services\n(budgets, dedup, forecast,\nrecurring, anomalies, insights)"]
    SVC --> REPO["Repositories\n(strict user_id scoping)"]
    REPO --> DB[("SQLite (dev) /\nPostgreSQL (prod)")]
    SVC --> ML["Isolated ml/ Package\n(zero HTTP or DB imports)"]
    ML --> ART["SHA-256 Verified\nmodel.joblib + report.json"]
```

### Layer responsibilities
- **Routers (`backend/app/routers/`):** Parse requests via Pydantic v2, enforce session/CSRF/rate limits, return consistent JSON envelopes (`error.code`, `error.message`, `error.details`, `error.request_id`).
- **Services (`backend/app/services/`):** Pure domain rules and orchestration (`budget_service.py`, `recurring_service.py`, `forecast_service.py`, `anomaly_service.py`, `insight_service.py`, `dedup_service.py`, `categorizer_service.py`, `demo_service.py`).
- **Repositories (`backend/app/repositories/`):** Encapsulate SQLAlchemy 2.x queries; every query filters by `user_id`.
- **ML (`backend/ml/`):** Standalone Python package containing text normalization, rule matching, TF-IDF + Logistic Regression, temperature scaling, and exact linear explanation math — zero database or FastAPI imports.

---

## 2. Database Schema (12 Portable Tables)

All monetary values are stored as **`BigInteger` integer paise** (never floating point), avoiding rounding drift and PostgreSQL 32-bit `Integer` overflow (above ₹2.14 crore). Every user-owned table uses `user_id` with `ON DELETE CASCADE` so account deletion removes all user data atomically.

| Table | Purpose | Key Indexes / Constraints |
| --- | --- | --- |
| `users` | Auth credentials, cycle mode (`calendar` / `income_day`), income, savings target, `is_demo` flag | Unique `email`; check constraints on `income_day` (1–31) and non-negative amounts |
| `sessions` | Server-side opaque session token hashes & CSRF tokens | Unique `token_hash`, index `expires_at` |
| `accounts` | User accounts (bank, UPI, cash, savings, card) | Unique `(user_id, name)` |
| `categories` | 15 seeded per-user categories (`expense`/`income`/`transfer`/`savings`) + custom | Unique `(user_id, slug)` |
| `import_batches` | Tracks CSV/SMS/demo imports, counts, error reports, undo | Index `user_id` |
| `transactions` | Core ledger with `amount_paise`, `direction`, `tx_kind`, `explanation_json`, `needs_review` | `(user_id, tx_date, id)`, partial unique `ux_tx_user_bank_ref` on `(user_id, bank_ref, direction, amount_paise)` |
| `merchant_rules` | Per-user overrides created from corrections | Unique `(user_id, match_type, pattern)` |
| `budgets` | Per-category limits (`period_month` = `YYYY-MM` or `'default'`) & alert dismissals | Unique `(user_id, category_id, period_month)` |
| `goals` | Savings targets, current progress, target date | Check `target_paise > 0` |
| `recurring_payments` | Detected bills/subscriptions (`suggested`/`confirmed`/`rejected`) | Unique `(user_id, merchant_normalized, cadence)` |
| `insights` | Ranked templated findings with `explanation_json` & dismiss state | Unique `(user_id, cycle_key, dedup_key)` |
| `feedback` | Audit log of user corrections (never shared across users) | Index `user_id` |

Migrations live in `backend/alembic/versions/` (`b55a91ec6270_initial_schema.py` and `0002_bank_ref_composite.py`).

---

## 3. Core Engineering Decisions

### 3.1 Single authoritative budget cycle (`get_budget_cycle()`)
Defined once in `backend/app/core/time.py` in timezone **`Asia/Kolkata`**. Supports:
- **`calendar`** (default): 1st through last day of the month.
- **`income_day`**: Anchored to clamped `income_day` (e.g., `31` clamps to Feb 28 / Feb 29).

Safe-to-spend, budgets, dashboard, recurring due checks, and forecast all call this single helper so dates and days remaining never disagree across screens.

### 3.2 Accounting semantics & SIP isolation
`tx_kind` is derived from `category_type` + `direction`:
- `expense` debit → spending
- `refund` credit on expense category → **reduces** spending in that category (not income)
- `transfer` → excluded from spending and income
- `savings` (e.g. SIPs, RD, PPF) → excluded from spending **and** excluded from recurring bill detection, `still_due`, insights, and forecast so it never double-counts against `monthly_savings_target_paise`.

### 3.3 Deduplication
- **If `bank_ref` (UTR/RRN) exists:** exact partial unique index on `(user_id, bank_ref, direction, amount_paise)` so a debit and its refund/reversal sharing the same UTR are **both kept**, while exact re-imports are skipped.
- **Without `bank_ref`:** matches `(tx_date, amount_paise, direction, merchant_normalized, occurrence_index)` so two genuine identical coffees on the same day are both preserved, while re-importing the same CSV flags them as duplicates.

### 3.4 Shared "still due" check & leak-free forecast
- `evaluate_recurring_due_for_cycle()` in `recurring_service.py` is the single source of truth used by both Safe-to-Spend (`budget_service.py`) and Forecast/What-If (`forecast_service.py`). If a confirmed expense bill was already paid this cycle, its `still_due` is **`₹0`**.
- `compute_forecast_pure()` in `forecast_service.py` is called identically by `/dashboard`, `/forecast`, and `/simulate`:
  `forecast = spent_so_far + confirmed_recurring_still_due + (blended_daily_variable_rate × days_remaining_after_today)`
  Day counting uses `days_elapsed_incl_today + days_remaining_after_today = total_days` so today is never double-counted.
- **Point-in-time backtest (`_bills_known_as_of`):** During walk-forward evaluation on past cycles (day 10 and day 20 snapshots), the backtest only uses recurring bills that already had ≥3 historical observations (`tx_date <= snap`) and computes median amounts purely from `<= snap` history — eliminating future look-ahead leakage.
- **Error-aware confidence:** Fewer than 2 completed cycles → `is_rough_estimate = True` (`confidence = "low"`). Historical `MAPE >= 25%` → `is_low_confidence = True` (`confidence = "low"`).

### 3.5 Categorisation cascade & per-user isolation
1. User's own `merchant_rules` (`WHERE user_id = :uid`)
2. Global curated keyword rules (`ml/rules.py`)
3. Frozen synthetic-trained `char_wb` (2–5) TF-IDF + Logistic Regression (`ml/categorizer.py`), with OOV guard (`len(normalized) >= 4 and matched_features < 3`) and abstention below `45%` calibrated probability
4. Fallback `"Other"` (`needs_review = True`)

Corrections are written to that user's `merchant_rules` and `feedback` — one user's data never affects another user's predictions. Low-confidence rows are grouped by derived rule pattern via `GET /api/v1/transactions/review-groups` so one correction resolves all matching non-manual rows.

---

## 4. Security & Privacy Controls

- **Passwords:** Argon2id hashing (`argon2-cffi`).
- **Sessions & CSRF:** Server-side opaque session tokens (SHA-256 hashed in DB) in `HttpOnly`, `SameSite=Lax` cookies; CSRF token required in `X-CSRF-Token` header on all state-changing routes.
- **Rate limiting:** `slowapi` applied to auth and demo endpoints (`10/minute` default).
- **Headers & proxy:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Cache-Control: no-store` on API responses; Nginx adds CSP and proxies `/api/` onto the same origin.
- **Data safety:** Regex masking strips OTPs and account/card numbers before storing pasted SMS text. CSV export neutralizes spreadsheet formula injection (`=`, `+`, `-`, `@`, `\t`, `\r` prefixed with `'`). Logging omits request bodies, queries, emails, and transaction details.
- **Model integrity:** `load_bundle()` verifies `model.sha256` before calling `joblib.load()`.
- **Demo isolation:** Each click creates a unique `is_demo=True` user; startup and demo creation purge demo users older than 24 hours.
- **User control:** Full CSV/JSON export (excluding `password_hash`) and permanent cascading account deletion.

---

## 5. Measured Performance (SQLite, Local Machine)

| Workload | Measured Latency | Target |
| --- | ---: | ---: |
| 10,000-row `build_dashboard()` | **1,403.2 ms** (`totals 8.7 ms`, `recurring 17.7 ms`, `forecast 462.2 ms`, `anomalies 984.0 ms`) | < 2,000 ms |
| 10,000-row paginated transactions (page 1, 25 rows) | **15.6 ms** | fast |
| 10,000-row standalone `get_forecast()` | **462.2 ms** | fast |
| 5,000-row CSV preview | **162.8 ms** | non-blocking |
| 5,000-row chunked CSV commit (500-row batches) | **1,049.4 ms** | non-blocking |

Known optimization opportunity: `detect_anomalies_pure()` runs leave-one-out `statistics.median()` per cycle transaction (`984 ms` at 10,000 total rows); pre-sorting per category would make it near-instant if needed at higher scale.
