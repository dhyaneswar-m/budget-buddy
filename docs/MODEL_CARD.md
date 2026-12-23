# Model Card — Budget Buddy Transaction Categoriser (`0.4.0-synthetic`)

> **Important disclaimer:** This model was trained and evaluated **exclusively on synthetic Indian transaction templates**. Results below **do not prove real-world bank statement accuracy**. The model is intended solely as an explainable budgeting aid — not financial advice.

---

## 1. Headline Result (Name-Only Unseen Merchants)

On **75 brand-new unseen merchants** (`0` overlap with both `v0.3.0` and `v0.4.0` train/val) with **no user notes** (`UPI-wrapped` strings only, 600 samples, zero tuning):

- **Char n-gram (`0.4.0-synthetic`):** **69.67% accuracy** / **0.6917 macro-F1** (accuracy when confident ≥45%: **89.87%**, abstention rate: **37.50%**)
- **Word TF-IDF baseline (same train split & `alpha=0.35`):** **59.33% accuracy** / **0.6723 macro-F1**
- **Bare merchant variant only (225 samples, no wrappers or notes):** **68.89% / 0.6820** vs Word TF-IDF **59.11% / 0.6683**

*(On the mixed synthetic template report inside the app, `72.5%` accuracy includes `"{name} - {note}"` inputs that contain memorised synthetic note phrases shared across splits — see Section 3.2.)*

---

## 2. Model Overview

- **Version:** `0.4.0-synthetic` (SHA-256 verified at load time via `backend/ml/artifacts/model.sha256`)
- **Algorithm:** UPI-stripped `TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=2, sublinear_tf=True)` + `LogisticRegression(alpha=0.35, max_iter=2000, random_state=42)` + single-scalar temperature scaling (`T = 0.6403`)
- **Categories:** 15 classes (`food_dining`, `groceries`, `transport`, `rent`, `bills_recharge`, `shopping`, `entertainment`, `subscriptions`, `health`, `education`, `family_friends`, `investments_savings`, `transfers`, `income`, `other`)
- **Explainability:** For the predicted class, each active character n-gram's exact linear logit contribution (`tfidf_value × weight`, plus intercept share) is returned and mapped back to readable text (boundary spaces shown as `·`). Temperature-scaled softmax over the full logits produces the calibrated probability shown to the user.
- **Selective abstention:** Predictions with calibrated probability `< 0.45`, OR non-trivial out-of-vocabulary strings (`len(normalized) >= 4` and `< 3` matched n-grams), abstain to `"other"` with `needs_review = True` and ask the user instead of guessing.
- **Isolation:** Global model weights are **never** updated from private user corrections. User corrections apply strictly per-user via `merchant_rules` (with `hit_count` tracking transactions matched during bulk apply and future predictions) and are logged in `feedback`.

---

## 3. Data & Split Hygiene

- **Train / Validation catalog (`MERCHANT_CATALOG`):** 375 synthetic Indian merchants (25 per category), split **strictly by `merchant_key`** using `StratifiedGroupKFold(5)`:
  - Train: **300 merchants / 3,000 samples**
  - Validation: **75 merchants / 750 samples**
- **Fresh Unseen Holdout (`FRESH_UNSEEN_CATALOG`):** **75 brand-new merchants** (5 per category, **600 samples**), created strictly for final evaluation with **0 overlap** against both `v0.3.0` and `v0.4.0` train/val catalogs. Never used for training, hyperparameter tuning, or temperature fitting.
- **Preprocessing (`ml/text_normalizer.py`):** Strips UPI handles (`@paytm`, `@ybl`, `@okaxis`), rail wrappers (`upi`, `imps`, `neft`, `rtgs`, `pos`, `ach`, `pay`, `payment`, `txn`, `ref`, `utr`, `rrn`, `cr`, `dr`, `inr`, `rs`), city codes, punctuation, and 3+ digit runs so the model cannot shortcut on payment apps.

### Validation-only hyperparameter selection (`VAL_GRID`)

| `ngram_range` | `alpha` | Val Accuracy | Val Macro-F1 | Selected |
| --- | ---: | ---: | ---: | :---: |
| `(3, 5)` | `0.50` | 59.87% | 0.5956 | |
| `(3, 5)` | `0.25` | 59.87% | 0.5959 | |
| `(3, 5)` | `1.00` | 60.67% | 0.6063 | |
| `(2, 4)` | `0.50` | 60.93% | 0.6113 | |
| **`(2, 5)`** | **`0.35`** | **62.00%** | **0.6211** | ✓ |

Temperature scalar fitted strictly on validation logits: **`T = 0.6403`**.

---

## 4. Full Evaluation Breakdown (Fresh 75 Unseen Merchants)

### 4.1 Zero-tuning name-only ablation (`python -m ml.ablation_fresh`) — primary metric

| Evaluation slice | Samples | Char n-gram (`0.4.0`) Acc / Macro-F1 | Confident Acc / Abstain | Word TF-IDF Baseline Acc / Macro-F1 |
| --- | ---: | ---: | ---: | ---: |
| **Merchant name only (UPI-wrapped, no notes)** | 600 | **69.67% / 0.6917** | 89.87% / 37.50% | 59.33% / 0.6723 |
| **Bare merchant variant only** | 225 | **68.89% / 0.6820** | 90.07% / 37.33% | 59.11% / 0.6683 |

### 4.2 Mixed template report (`model_report.json`, 600 samples) — includes memorised notes

| System | Accuracy | Macro-F1 | Abstention (<45%) | Accuracy when confident |
| --- | ---: | ---: | ---: | ---: |
| Baseline · Majority Guess | 6.7% | 0.008 | — | — |
| Baseline · Word TF-IDF + LogReg | 65.8% | 0.717 | — | — |
| Previous model (`0.3.0-synthetic`, ML-only) | 51.7% | 0.506 | 48.7% | 81.5% |
| Current model (`0.4.0-synthetic`, ML-only) | 72.5%* | 0.718 | 33.0% | 89.8% |
| Rules + ML Cascade (`11.3%` keyword rule hits) | 72.5%* | 0.718 | — | — |

*\*Includes `"{name} - {note}"` inputs built from 4 fixed note phrases per category shared across train, val, and test templates. Any model can memorise those exact phrases, so `72.5%` overstates pure merchant generalisation; **69.67%** (UPI-wrapped name only) is the honest headline figure.*

**Calibration (`0.4.0-synthetic`, mixed set):**
- Expected Calibration Error (ECE): `0.228 → 0.068` (before → after `T = 0.6403`).
- Multiclass Brier score: `0.449 → 0.386`.
- *Honest tradeoff:* Previous `0.3.0-synthetic` had slightly lower post-calibration ECE (`0.047` vs `0.068`) despite much lower accuracy (`51.7%` vs `72.5%`).

---

## 5. Per-Class Metrics (Mixed Template Report, Support = 40 each)

| Category | Precision | Recall | F1 |
| --- | ---: | ---: | ---: |
| `food_dining` | 71.4% | 50.0% | 0.588 |
| `groceries` | 57.1% | 60.0% | 0.585 |
| `transport` | 71.4% | 75.0% | 0.732 |
| `rent` | 68.2% | 75.0% | 0.714 |
| `bills_recharge` | 65.3% | 80.0% | 0.719 |
| `shopping` | 60.0% | 60.0% | 0.600 |
| `entertainment` | 70.8% | 85.0% | 0.773 |
| `subscriptions` | 75.0% | 37.5% | 0.500 |
| `health` | 63.0% | 72.5% | 0.674 |
| `education` | 82.6% | 95.0% | 0.884 |
| `family_friends` | 62.5% | 50.0% | 0.556 |
| `investments_savings` | 86.8% | 82.5% | 0.846 |
| `transfers` | 100.0% | 100.0% | 1.000 |
| `income` | 84.4% | 95.0% | 0.894 |
| `other` | 70.0% | 70.0% | 0.700 |

Weakest recall categories: `subscriptions` (`37.5%`), `food_dining` (`50.0%`), and `family_friends` (`50.0%`).

---

## 6. Forecast Model Note (Leak-Free Backtest)

Separate from the categorisation classifier, the month-end forecast uses a blended daily variable spend formula evaluated via a **point-in-time leak-free walk-forward backtest** (`_bills_known_as_of()` — only bills observable with ≥3 prior payments on or before each snapshot date are used, with past median amounts only):

| Demo scenario (10 snapshots across 5 completed cycles) | Model MAE (MAPE) | Naive Linear Run-Rate MAE (MAPE) |
| --- | ---: | ---: |
| Before confirming recurring bills | ₹11,871.98 (42.2%) | ₹18,062.26 (62.5%) |
| After confirming 5 expense bills (SIPs excluded) | **₹8,585.00 (30.8%)** | ₹18,062.26 (62.5%) |

Because `30.8% ≥ 25%`, the UI honestly labels the forecast **Low confidence** and shows the likely range rather than implying false precision.

---

## 7. Known Limitations

1. Synthetic-only training and evaluation — does **not** prove real-world bank statement accuracy.
2. Opaque brand names and P2P UPI handles (e.g., personal names with no hint) cannot be classified reliably from text alone; the app abstains and asks the user.
3. Shared note templates leak phrases in mixed evaluations; the **name-only (`69.67%`)** slice is the primary unseen benchmark.
4. No automatic global retraining loop exists (deliberately omitted to keep user data strictly isolated).
5. `transfers` hits `100%` on synthetic data only because template strings reliably contain words like `"self"` or `"own"` — real bank transfers to friends/brokers will be harder.
