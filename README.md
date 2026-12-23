# Budget Buddy

**An Explainable-AI personal finance web app for young earners in India** (`INR` integer paise with Indian digit grouping `₹1,23,456`, timezone `Asia/Kolkata`, short display dates like `Dec 5` / `Dec 5, 2025` without timezone shift). Runs **100% offline** with free, open-source tools — no paid APIs or external LLM required.

> **Disclaimers**
> - This is a budgeting aid, **not financial advice**.
> - **All training, evaluation, and demo data are synthetic** (`seed`-generated Indian merchant templates). Results on synthetic data **do not prove real-world bank statement accuracy**.
> - Accessibility checks caught and fixed specific issues, but **full WCAG compliance is not claimed** (see [What was NOT tested](#what-was-not-tested)).

---

## The 4 questions answered within 10 seconds

1. **Where did my money go?** — Category donut chart with full untruncated labels and daily spending trend.
2. **How much can I safely spend today?** — Hero figure computed from income, savings goal, net spend (after refunds), and unpaid confirmed bills.
3. **Will I overshoot my budget this month?** — Month-end forecast with likely range, low-confidence/rough-estimate badges, and leak-free backtest comparison.
4. **Why does the app think so?** — Every AI and formula output has a **"Why?"** side panel whose exact components add up (`✓`).

---

## Screenshots (fresh demo account only)

All screenshots below were captured from isolated, synthetic **demo accounts** (`Aarav (Demo)`).

| Home Dashboard (Light) | Home Dashboard (Dark) |
| --- | --- |
| ![Home dashboard light](docs/screenshots/phase5_home_desktop.png) | ![Home dashboard dark](docs/screenshots/phase4_dashboard_dark.png) |

| Why Forecast? (Exact Additive Breakdown) | Forecast vs Baseline Backtest |
| --- | --- |
| ![Why forecast drawer](docs/screenshots/phase7_why_forecast_fixed.png) | ![Forecast tab](docs/screenshots/phase5_forecast.png) |

| Grouped Needs-Review Resolution | Recurring Bills (SIPs Excluded, Paid = ₹0 Due) |
| --- | --- |
| ![Review groups](docs/screenshots/phase5_review_groups.png) | ![Recurring tab](docs/screenshots/phase5_recurring.png) |

| Ranked Insights | What-If Simulator |
| --- | --- |
| ![Insights tab](docs/screenshots/phase5_insights.png) | ![What-If tab](docs/screenshots/phase5_whatif.png) |

| Profile: Rules Counter & About the AI | Technical Details (Model Report) |
| --- | --- |
| ![Profile About the AI](docs/screenshots/phase8_profile_about_ai.png) | ![Model report](docs/screenshots/phase3_model_report.png) |

| Mobile 360px Bottom Nav |
| --- |
| ![Mobile 360px](docs/screenshots/phase4_dashboard_mobile_360.png) |

---

## Quick start

### Option A: Docker Compose (one command)

```bash
docker compose up --build -d
```

Open `http://localhost:5173` (Nginx serves the React SPA and reverse-proxies `/api` to FastAPI on the same origin so `HttpOnly SameSite=Lax` cookies work cleanly). SQLite persists in the `bb_data` Docker volume.

### Option B: Without Docker

**Windows (PowerShell):**
```powershell
.\scripts\dev.ps1
```

**macOS / Linux:**
```bash
./scripts/dev.sh
```

Or run each side manually:

```bash
# Backend (from backend/)
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.lock
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# Frontend (from frontend/)
npm ci
npm run dev
```

Open `http://127.0.0.1:5173` and click **"Try with demo data"** to launch an isolated 6-month synthetic account (automatically purged after 24 hours). Open **Profile & Cycle → About the AI → Technical details** to inspect the Model Report (kept out of the main sidebar for a calmer user experience).

API OpenAPI docs (dev mode): `http://127.0.0.1:8000/docs`.

---

## Key verified numbers

| Area | Metric | Value |
| --- | --- | --- |
| **ML headline (`0.4.0-synthetic`, fresh 75 unseen merchants, name-only)** | **UPI-wrapped merchant name only (600 rows, no notes)** | **69.67%** acc / **0.6917** macro-F1 (Word TF-IDF baseline: **59.33%** / `0.6723`) |
| ML (`0.4.0-synthetic`, confident ≥45%, name-only) | Accuracy when confident / Abstention | **89.87% / 37.50%** |
| ML (`0.4.0-synthetic`, bare merchant variant, 225 rows) | Char n-gram vs Word TF-IDF baseline | **68.89%** vs **59.11%** |
| ML (`0.4.0-synthetic`, mixed template set, 600 rows)* | ML-only accuracy / Macro-F1 | `72.5% / 0.718` *(includes inputs with memorised synthetic notes — see Model Card)* |
| Forecast backtest (demo, unconfirmed bills, 10 snapshots) | Blended MAE / MAPE vs naive baseline | **₹11,871.98 (42.2%)** vs `₹18,062.26 (62.5%)` |
| Forecast backtest (demo, leak-free, 5 confirmed expense bills) | Blended MAE / MAPE vs naive baseline | **₹8,585.00 (30.8%)** vs `₹18,062.26 (62.5%)` |
| Performance (SQLite, 10,000 rows) | Full dashboard / Page-1 tx list | **1,403.2 ms / 15.6 ms** |
| Performance (SQLite, 5,000-row CSV) | Preview / Chunked commit | **162.8 ms / 1,049.4 ms** |
| Frontend bundle (`vite build`) | Initial entry JS (`React.lazy` split) | **476.35 kB** (`148.06 kB` gzip) |

*\*The mixed template score (`72.5%`) includes `"{name} - {note}"` samples built from 4 shared note phrases per category, which any model can memorise; **69.67%** (UPI-wrapped name only) is the more honest measure of unseen merchant generalisation.*

---

## Project structure

```text
budget-buddy/
├── backend/
│   ├── alembic/                  # Portable SQLAlchemy migrations (SQLite & PostgreSQL)
│   ├── app/
│   │   ├── core/                 # Money paise, IST cycle math, Argon2, masking, logging
│   │   ├── models/               # 12 portable ORM tables (BigInteger paise)
│   │   ├── repositories/         # User-scoped data access
│   │   ├── routers/              # /api/v1 REST endpoints
│   │   ├── schemas/              # Pydantic v2 request/response contracts
│   │   └── services/             # Business logic (budgets, dedup, forecast, recurring, etc.)
│   ├── ml/                       # Isolated ML package (no HTTP/DB imports)
│   │   ├── artifacts/            # Frozen model.joblib, model.sha256, model_report.json
│   │   ├── ablation_fresh.py     # Zero-tuning name-only vs bare evaluation
│   │   ├── categorizer.py        # SHA-256 verified loader + OOV abstention guard
│   │   ├── explainer.py          # Exact linear + temperature-scaled explanation math
│   │   ├── rules.py              # High-precision keyword rules
│   │   ├── synthetic_data.py     # 375 train/val + 75 fresh unseen synthetic merchants
│   │   ├── text_normalizer.py    # Strips UPI handles (@paytm, @ybl) & rail wrappers
│   │   └── train.py              # Validation-only hyperparameter & temperature selection
│   └── tests/                    # Unit & API integration tests
├── frontend/
│   ├── e2e/                      # Playwright specs (auth, CSV/SMS, ML, demo, P5, a11y)
│   └── src/
│       ├── components/           # AppShell, WhySheet, ThemeProvider, UI primitives
│       ├── features/             # Lazy-loaded route views
│       └── lib/                  # Typed API clients, INR + short-date formatters, Zod schemas
├── docs/                         # Architecture, Model Card, Demo Script, Viva Q&A, screenshots
├── scripts/                      # No-Docker dev scripts (dev.ps1, dev.sh)
└── docker-compose.yml            # Single-command local container run
```

---

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Layers, database schema, cycle math, security controls, and leak-free backtest design.
- [docs/MODEL_CARD.md](docs/MODEL_CARD.md) — `0.4.0-synthetic` evaluation, baselines, calibration, limitations, and honest ablations.
- [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) — 3-minute evaluator walkthrough.
- [docs/VIVA_QA.md](docs/VIVA_QA.md) — 15 likely viva questions with concise, code-grounded answers.

---

## What was NOT tested

- **Real-world bank statements & SMS feeds:** All datasets are synthetic; real P2P narrations, regional bank formats, and Hinglish notes were not evaluated.
- **PostgreSQL runtime:** Schema and migrations use portable SQLAlchemy types (`BigInteger`, `PortableJSON`, `sa.Text`), but automated tests ran on SQLite only.
- **Screen readers & full WCAG 2.1 AA audit:** Automated contrast checks sampled leaf DOM text nodes and Playwright tested `Skip to main content`, `Enter`/`Escape`, and focus restoration, but manual NVDA/JAWS/VoiceOver testing and exhaustive icon/SVG/focus-order audits were not performed.
- **Multi-user load testing / HTTPS reverse proxy:** Performance was measured single-user on local SQLite; production TLS, HSTS, and Redis-backed rate limiting were not tested.
- **Optional LLM rewriter:** Explicitly skipped; `LLM_ENABLED=false` by default.
