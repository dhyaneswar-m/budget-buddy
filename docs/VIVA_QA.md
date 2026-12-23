# 15 Likely Viva Questions & Answers — Budget Buddy

Every answer cites the actual implementation and verified metrics from this repository.

---

### 1. Why did you store money as integer paise (`BigInteger`) instead of floats or `Decimal`?
Binary floating point cannot represent values like `0.1` or `19.99` exactly (`0.1 + 0.2 = 0.30000000000000004`), which causes 1-paisa drift across aggregations. Storing integer paise (`₹1,234.50 → 123450`) gives exact arithmetic in SQLite, PostgreSQL, Python, and JavaScript. `BigInteger` (64-bit) avoids PostgreSQL's 32-bit `Integer` overflow at ₹2.14 crore.

### 2. How do you guarantee that every "Why?" matches the real computation?
Explanations are generated *inside* the same function that produces the result — never written after the fact by an LLM or template guess. For ML predictions (`ml/explainer.py`), we sum `tfidf_value × weight` plus the class intercept share for the predicted class and verify temperature-scaled softmax reproduces the displayed probability. For safe-to-spend, forecast, anomalies, and what-if, `explanation.components` are verified in unit and API tests to sum strictly to `total_value`.

### 3. Why character n-grams (`char_wb 2-5`) + Logistic Regression instead of a deep neural network or LLM?
Bank and UPI strings are short, messy, and full of glued tokens (`UPI-SWIGGY-8842@ybl`). Character n-grams tolerate typos and concatenations, run offline in milliseconds on a laptop, and yield **exact additive linear contributions** for every prediction. In our zero-tuning **name-only** ablation on 75 fresh unseen merchants, char n-grams beat the Word TF-IDF baseline by **+10.34 pts** (**`69.67%`** vs **`59.33%`**).

### 4. What shortcut learning did your own "Why?" drawer catch, and how did you fix it?
In `v0.3.0`, inspecting "Why?" revealed the model had learned spurious clues from payment wrappers like `@paytm` and `/pay` (e.g., routing `zee5@paytm/pay` toward `family_friends`). Stripping UPI handles and rail wrappers in `ml/text_normalizer.py` plus expanding the merchant catalog from 225 to 375 merchants raised fresh unseen mixed-template accuracy from `51.7%` to `72.5%` *(note: that mixed score includes inputs with memorised synthetic notes; on UPI-wrapped merchant names alone, `0.4.0` scores **69.67%** vs word baseline **59.33%**).*

### 5. Why do you split train, validation, and test by *merchant*, not randomly by row?
Random row splitting puts `"UPI-SWIGGY-1111"` in train and `"UPI-SWIGGY-2222"` in test — measuring memorization, not generalization. Grouping by `merchant_key` via `StratifiedGroupKFold(5)` guarantees **zero merchant overlap** between splits, and the final score uses a completely separate **75-merchant fresh unseen holdout**.

### 6. Why do you lead with `69.67%` name-only accuracy instead of `72.5%` or note-inclusive scores?
Our zero-tuning ablation (`python -m ml.ablation_fresh`) revealed that `_CATEGORY_NOTES` in `synthetic_data.py` only had 4 fixed phrases per category shared across train, validation, and test. Any model memorises those exact phrases, which inflates scores on inputs containing notes (including the mixed report's `72.5%`). Leading with **69.67%** (UPI-wrapped merchant names only, vs **59.33%** word baseline) gives evaluators the honest measure of unseen merchant generalisation.

### 7. What happens when the model is unsure or sees total gibberish like `"QXZVPLMK 448811"`?
Two safeguards prevent confident wrong guesses: (1) temperature scaling (`T = 0.6403`, fitted on validation logits only) calibrates probabilities (`ECE 0.228 → 0.068`), and (2) predictions below `0.45` OR with `< 3` matched n-grams on strings of length ≥4 (`is_oov`) abstain to `"other"` with `needs_review = True`. Users can resolve all rows for a merchant in one click via **Needs review — grouped by merchant**.

### 8. How does one user's correction affect other users — and what does the rule counter track?
One user's correction **never** affects another user. The global base model is frozen and trained strictly on synthetic data. Correcting a merchant upserts a row in `merchant_rules` (`WHERE user_id = :uid`) and logs it in `feedback`. The rule's `hit_count` (`applied to N transaction(s)` in Profile) increments both during bulk `"Apply to all"` updates **and** on every future transaction automatically matched by that rule.

### 9. How do deduplication and refunds work if a debit and its refund share the same UTR/RRN?
Initially our partial unique index only covered `(user_id, bank_ref)`, which would have dropped a refund sharing the same UTR as its debit. Migration `0002` widened it to `(user_id, bank_ref, direction, amount_paise)`. Without a UTR, dedup tracks `(tx_date, amount_paise, direction, merchant_normalized, occurrence_index)` so two genuine identical coffees on one day are kept while re-importing the same CSV adds zero rows.

### 10. Why are SIPs and own-account transfers excluded from spending *and* recurring bills?
Moving money to your own savings account or a SIP does not consume your wealth — counting a SIP as a bill or expense would double-count it against your `monthly_savings_target_paise` in safe-to-spend. Both `recurring_service.py` and `forecast_service.py` restrict bills strictly to `tx_kind == "expense"` and reject confirming any `savings`/`transfer`/`income` recurring row with HTTP `422`.

### 11. How do you prevent double-counting a recurring bill that was already paid this cycle?
Safe-to-spend, dashboard, and forecast all call the exact same `evaluate_recurring_due_for_cycle()` helper. For monthly/quarterly/yearly bills, if a matching expense debit already exists inside `[cycle.start, cycle.end]` (or `last_paid_date` is inside the cycle), `still_due_this_cycle_paise` drops immediately to **`₹0`**. This is covered by both unit and API tests.

### 12. How do you prevent look-ahead leakage in the forecast backtest, and what is the measured error?
In `_run_historical_backtest()`, `_bills_known_as_of()` includes a recurring bill at past snapshot `snap` **only** if ≥3 matching expense payments (≥2 for quarterly/yearly) already existed on or before `snap`, computing its expected amount strictly from `<= snap` history (never future months). On the 10-snapshot demo backtest, MAE/MAPE is **₹11,871.98 (42.2%)** with unconfirmed bills and **₹8,585.00 (30.8%)** with 5 confirmed expense bills — beating the naive linear run-rate baseline (`₹18,062.26`, `62.5%`), while still honestly showing **Low confidence** because `30.8% ≥ 25%`.

### 13. How does the What-If simulator stay consistent with the dashboard?
Home, `/forecast`, and `/simulate` all invoke the exact same pure function `compute_forecast_pure()`. A no-op slider run returns the identical forecast to the paisa (verified by automated tests). When cutting a category by `-30%`, only that category's blended daily variable rate over `days_remaining_after_today` changes.

### 14. How do date formatting and timezones avoid off-by-one-day bugs?
The database, API, date inputs (`<input type="date">`), and CSV/JSON exports keep full ISO `YYYY-MM-DD` dates. On screen, one shared helper `formatShortDate()` in `frontend/src/lib/format.ts` splits the `YYYY-MM-DD` string directly (never calling `new Date(isoDate)`!) and outputs `"Dec 5"` for the current IST year or `"Dec 5, 2025"` for another year. `formatDatesInText()` applies the same rule inside `"Why?"` prose so date-only values never shift across timezones.

### 15. How did you protect security, privacy, and performance?
- **Auth:** Argon2id password hashing, opaque SHA-256-hashed server sessions in `HttpOnly SameSite=Lax` cookies, CSRF header on mutations, `slowapi` auth rate limiting.
- **Data safety:** Regex masking of OTPs/account numbers before storing SMS text, formula-injection escaping (`= + - @ \t \r`) on CSV export, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cache-Control: no-store`, CSP on Nginx, SHA-256 check on `model.joblib`, and full cascading account deletion.
- **Scale & UX:** SQL `GROUP BY` aggregations + `React.lazy()` route splitting: 10,000-row dashboard loads in **1,403.2 ms** (target `< 2,000 ms`), page-1 list in **15.6 ms**, 5,000-row CSV commit in **1,049.4 ms**, initial JS bundle **476.35 kB** (`148.06 kB` gzip). Technical ML metrics live behind **Profile & Cycle → About the AI → Technical details** instead of cluttering the main navigation.
