"""Phase 6 & Phase 5-fix tests: SIP exclusion, high-error low confidence, export & security."""

from __future__ import annotations

from datetime import date, timedelta

from app.core.time import get_budget_cycle, today_ist
from app.models.entities import Category, RecurringPayment, Transaction, User
from app.routers.export import sanitize_csv_cell
from app.schemas.phase5 import ForecastBacktestPoint, ForecastBacktestSummary
from app.services.forecast_service import compute_forecast_pure
from app.services.recurring_service import get_confirmed_recurring_for_user
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session


def _register(client: TestClient, email: str, name: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword!123", "display_name": name},
    )
    assert res.status_code == 201, res.text
    return {"X-CSRF-Token": res.json()["csrf_token"]}


def test_sip_and_transfers_excluded_from_bills_insights_forecast_and_safe_to_spend(
    client: TestClient, db_session: Session
) -> None:
    headers = _register(client, "sip-check@example.com", "Riya")
    client.post(
        "/api/v1/auth/onboarding",
        headers=headers,
        json={
            "monthly_income_paise": 50_000_00,
            "income_day": 1,
            "budget_cycle_mode": "calendar",
            "monthly_savings_target_paise": 10_000_00,
            "monthly_total_budget_paise": 35_000_00,
            "category_budgets": [],
        },
    )
    user = db_session.scalar(select(User).where(User.email == "sip-check@example.com"))
    assert user is not None
    cats = {
        c.slug: c
        for c in db_session.scalars(select(Category).where(Category.user_id == user.id)).all()
    }
    savings_cat = cats["investments_savings"]
    transfer_cat = cats["transfers"]
    as_of = today_ist()

    # 4 months of regular SIP (₹8,000) and Transfer (₹4,000).
    for months_back in (3, 2, 1, 0):
        m_date = as_of.replace(day=5) - timedelta(days=30 * months_back)
        if m_date > as_of:
            m_date = as_of
        client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "amount_paise": 8_000_00,
                "merchant_raw": "SIP Mutual Fund Auto Debit",
                "tx_date": m_date.isoformat(),
                "direction": "debit",
                "category_id": savings_cat.id,
            },
        )
        client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "amount_paise": 4_000_00,
                "merchant_raw": "Transfer to Own Savings Account",
                "tx_date": m_date.isoformat(),
                "direction": "debit",
                "category_id": transfer_cat.id,
            },
        )

    rec_res = client.post("/api/v1/recurring/detect", headers=headers).json()
    assert rec_res["items"] == []

    # Even if a legacy confirmed SIP recurring row exists, it MUST be ignored everywhere!
    stale_sip = RecurringPayment(
        user_id=user.id,
        category_id=savings_cat.id,
        merchant_display="LEGACY SIP AUTO",
        merchant_normalized="legacy sip auto",
        expected_amount_paise=8_000_00,
        amount_tolerance_pct=0.10,
        cadence="monthly",
        interval_days=30,
        last_paid_date=as_of - timedelta(days=35),
        next_expected_date=as_of,
        annual_cost_paise=96_000_00,
        status="confirmed",
        evidence_json={"occurrence_count": 3, "dates": []},
    )
    db_session.add(stale_sip)
    db_session.commit()

    assert get_confirmed_recurring_for_user(db_session, user.id) == []
    # Confirming a savings-category row must be rejected explicitly.
    stale_sip.status = "suggested"
    db_session.commit()
    rej = client.patch(
        f"/api/v1/recurring/{stale_sip.id}",
        headers=headers,
        json={"status": "confirmed"},
    )
    assert rej.status_code == 422

    dash = client.get("/api/v1/dashboard").json()
    fc = client.get("/api/v1/forecast").json()
    # NO spending, NO still_due, and NO double-count against ₹10,000 savings target!
    assert dash["safe_to_spend"]["spent_so_far_paise"] == 0
    assert dash["safe_to_spend"]["recurring_still_due_paise"] == 0
    assert dash["safe_to_spend"]["available_paise"] == 40_000_00
    assert fc["spent_so_far_paise"] == 0
    assert fc["recurring_still_due_paise"] == 0
    assert fc["forecast_paise"] == 0

    ins = client.get("/api/v1/insights").json()
    assert all("recurring" not in it["insight_type"] for it in ins["items"])


def test_forecast_marks_low_confidence_when_past_error_is_high() -> None:
    cycle = get_budget_cycle(date(2026, 12, 15), mode="calendar")
    cat = Category(
        id="c1",
        user_id="u1",
        slug="food_dining",
        name="Food & Dining",
        category_type="expense",
        color_hex="#EA580C",
    )
    # 4 snapshots across 2 cycles, but high 40% MAPE!
    pts = [
        ForecastBacktestPoint(
            cycle_key=f"2026-1{i % 2}",
            snapshot_date=date(2026, 10, 10 + i),
            days_elapsed=10,
            actual_total_paise=30_000_00,
            model_forecast_paise=42_000_00,
            baseline_forecast_paise=50_000_00,
            model_abs_error_paise=12_000_00,
            baseline_abs_error_paise=20_000_00,
        )
        for i in range(4)
    ]
    bt = ForecastBacktestSummary(
        evaluated_points=4,
        completed_cycles_used=2,
        model_mae_paise=12_000_00,
        baseline_mae_paise=20_000_00,
        model_mape_pct=40.0,
        baseline_mape_pct=66.7,
        baseline_name="Naive linear run-rate",
        baseline_wins=False,
        points=pts,
    )
    fc = compute_forecast_pure(
        cycle=cycle,
        as_of=date(2026, 12, 15),
        spent_so_far_paise=15_000_00,
        recurring_still_due_paise=0,
        this_cycle_var_by_cat={"c1": 15_000_00},
        prior_90d_var_by_cat={"c1": 45_000_00},
        prior_90d_span_days=90,
        cats_by_id={"c1": cat},
        budget_limit_paise=30_000_00,
        excluded_one_offs=[],
        excluded_recurring_merchants=[],
        backtest=bt,
    )
    assert fc.is_rough_estimate is False
    assert fc.is_low_confidence is True
    assert fc.explanation["confidence"] == "low"
    assert fc.range_low_paise < fc.forecast_paise < fc.range_high_paise


def test_export_csv_formula_protection_isolation_headers_and_delete(
    client: TestClient, db_session: Session
) -> None:
    assert sanitize_csv_cell("=HYPERLINK('http://evil')") == "'=HYPERLINK('http://evil')"
    assert sanitize_csv_cell("+cmd|calc") == "'+cmd|calc"
    assert sanitize_csv_cell("-1+1") == "'-1+1"
    assert sanitize_csv_cell("@SUM(A1)") == "'@SUM(A1)"
    assert sanitize_csv_cell("SWIGGY") == "SWIGGY"

    h_a = _register(client, "exp-a@example.com", "Alice")
    res_tx = client.post(
        "/api/v1/transactions",
        headers=h_a,
        json={
            "amount_paise": 250_00,
            "merchant_raw": "=SUM(1,2) SHOP",
            "tx_date": today_ist().isoformat(),
            "direction": "debit",
        },
    )
    assert res_tx.status_code == 201

    # CSV export neutralizes leading '=' AND sends security headers.
    csv_res = client.get("/api/v1/export?format=csv")
    assert csv_res.status_code == 200
    assert csv_res.headers["x-content-type-options"] == "nosniff"
    assert csv_res.headers["x-frame-options"] == "DENY"
    assert csv_res.headers["cache-control"] == "no-store"
    assert "'=SUM(1,2) SHOP" in csv_res.text

    # JSON export never leaks password_hash.
    json_res = client.get("/api/v1/export?format=json")
    assert json_res.status_code == 200
    assert "password_hash" not in json_res.text
    assert len(json_res.json()["transactions"]) == 1

    # User B sees zero rows from Alice.
    h_b = _register(client, "exp-b@example.com", "Bob")
    b_json = client.get("/api/v1/export?format=json").json()
    assert b_json["transactions"] == []

    # Delete Bob's account permanently.
    del_res = client.request(
        "DELETE",
        "/api/v1/auth/account",
        headers=h_b,
        json={"password": "StrongPassword!123", "confirm_phrase": "DELETE"},
    )
    assert del_res.status_code == 200
    assert db_session.scalar(select(User).where(User.email == "exp-b@example.com")) is None
    assert (
        db_session.scalar(select(Transaction).where(Transaction.merchant_raw == "=SUM(1,2) SHOP"))
        is not None
    )


def test_merchant_rule_hit_count_tracks_bulk_apply_and_future_matches(client: TestClient) -> None:
    headers = _register(client, "rule-hits@example.com", "Meera")
    cats = client.get("/api/v1/categories").json()
    food_cat = next(c for c in cats if c["slug"] == "food_dining")

    ids = []
    for raw in ("UPI-QXZVPLMK-1001@ybl", "UPI-QXZVPLMK-1002@ybl", "QXZVPLMK 1003"):
        r = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "amount_paise": 250_00,
                "merchant_raw": raw,
                "tx_date": today_ist().isoformat(),
                "direction": "debit",
                "confirm_duplicate": True,
            },
        )
        assert r.status_code == 201
        ids.append(r.json()["transaction"]["id"])

    # Resolve all 3 rows via one feedback call with apply_to_existing=True.
    fb = client.post(
        "/api/v1/feedback",
        headers=headers,
        json={
            "transaction_id": ids[0],
            "merchant_raw": "UPI-QXZVPLMK-1001@ybl",
            "corrected_category_id": food_cat["id"],
            "rule_pattern": "qxzvplmk",
            "apply_to_existing": True,
        },
    )
    assert fb.status_code == 201
    assert fb.json()["updated_existing_count"] == 3

    rules = client.get("/api/v1/merchant-rules").json()
    qxz = next(r for r in rules if r["pattern"] == "qxzvplmk")
    assert qxz["hit_count"] == 3

    # A future matching transaction must increment hit_count to 4.
    nxt = client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "amount_paise": 300_00,
            "merchant_raw": "UPI-QXZVPLMK-9999@paytm",
            "tx_date": today_ist().isoformat(),
            "direction": "debit",
        },
    )
    assert nxt.status_code == 201
    rules_after = client.get("/api/v1/merchant-rules").json()
    qxz_after = next(r for r in rules_after if r["pattern"] == "qxzvplmk")
    assert qxz_after["hit_count"] == 4
