"""API integration tests for Phase 5 + grouped needs-review resolution."""

from __future__ import annotations

from datetime import date, timedelta

from app.core.time import today_ist
from app.models.entities import RecurringPayment, User
from app.services.budget_service import resolve_user_cycle
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session


def _register_and_headers(client: TestClient, email: str, name: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword!123", "display_name": name},
    )
    assert res.status_code == 201, res.text
    csrf = res.json()["csrf_token"]
    return {"X-CSRF-Token": csrf}


def test_paid_recurring_not_double_counted_in_safe_to_spend_and_forecast(
    client: TestClient, db_session: Session
) -> None:
    headers = _register_and_headers(client, "rec-test@example.com", "Kavya")
    res_onb = client.post(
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
    assert res_onb.status_code == 200
    user = db_session.scalar(select(User).where(User.email == "rec-test@example.com"))
    assert user is not None

    as_of = today_ist()
    cycle = resolve_user_cycle(user, as_of)
    due_date = min(cycle.end, as_of + timedelta(days=2))
    rec = RecurringPayment(
        user_id=user.id,
        merchant_display="ACT FIBERNET BROADBAND",
        merchant_normalized="act fibernet broadband",
        expected_amount_paise=1_000_00,
        amount_tolerance_pct=0.10,
        cadence="monthly",
        interval_days=30,
        last_paid_date=cycle.start - timedelta(days=25),
        next_expected_date=due_date,
        annual_cost_paise=12_000_00,
        status="confirmed",
        evidence_json={"occurrence_count": 3, "dates": []},
    )
    db_session.add(rec)
    db_session.commit()

    # Before paying: BOTH Safe-to-Spend and Forecast MUST reserve ₹1,000.
    dash_before = client.get("/api/v1/dashboard").json()
    fc_before = client.get("/api/v1/forecast").json()
    assert dash_before["safe_to_spend"]["recurring_still_due_paise"] == 1_000_00
    assert fc_before["recurring_still_due_paise"] == 1_000_00

    # Record payment of ₹1,000 for ACT Fibernet today.
    tx_res = client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "amount_paise": 1_000_00,
            "merchant_raw": "ACT FIBERNET BROADBAND",
            "tx_date": as_of.isoformat(),
            "direction": "debit",
        },
    )
    assert tx_res.status_code == 201, tx_res.text

    # After paying: BOTH Safe-to-Spend & Forecast drop still_due to ₹0 (no double-count!).
    dash_after = client.get("/api/v1/dashboard").json()
    fc_after = client.get("/api/v1/forecast").json()
    assert dash_after["safe_to_spend"]["recurring_still_due_paise"] == 0
    assert fc_after["recurring_still_due_paise"] == 0
    # Available balance stays identical (₹1,000 moved from 'still due' -> 'spent so far').
    assert (
        dash_after["safe_to_spend"]["available_paise"]
        == dash_before["safe_to_spend"]["available_paise"]
    )


def test_review_groups_one_correction_handles_all_and_preserves_isolation(
    client: TestClient, db_session: Session
) -> None:
    headers_a = _register_and_headers(client, "grp-a@example.com", "User A")
    user_a = db_session.scalar(select(User).where(User.email == "grp-a@example.com"))
    assert user_a is not None
    cats_a = client.get("/api/v1/categories").json()
    food_cat_a = next(c for c in cats_a if c["slug"] == "food_dining")

    # Add 3 low-confidence transactions for the same opaque merchant via UPI wrappers.
    for raw in ("UPI-QXZVPLMK-1111@ybl", "UPI-QXZVPLMK-2222@paytm", "QXZVPLMK 3333"):
        res = client.post(
            "/api/v1/transactions",
            headers=headers_a,
            json={
                "amount_paise": 300_00,
                "merchant_raw": raw,
                "tx_date": today_ist().isoformat(),
                "direction": "debit",
            },
        )
        assert res.status_code == 201, res.text

    groups = client.get("/api/v1/transactions/review-groups").json()
    qxz = next(g for g in groups if g["group_key"] == "qxzvplmk")
    assert qxz["transaction_count"] == 3
    assert qxz["total_amount_paise"] == 900_00

    # User B adds same merchant — must NOT be affected by User A's correction!
    headers_b = _register_and_headers(client, "grp-b@example.com", "User B")
    client.post(
        "/api/v1/transactions",
        headers=headers_b,
        json={
            "amount_paise": 300_00,
            "merchant_raw": "UPI-QXZVPLMK-4444@ybl",
            "tx_date": today_ist().isoformat(),
            "direction": "debit",
        },
    )

    # Re-login User A via fresh register? No, cookie is now User B! Check User B first.
    b_groups = client.get("/api/v1/transactions/review-groups").json()
    assert any(g["group_key"] == "qxzvplmk" for g in b_groups)

    # Sign back in as User A and resolve group in one correction.
    login_a = client.post(
        "/api/v1/auth/login",
        json={"email": "grp-a@example.com", "password": "StrongPassword!123"},
    )
    headers_a = {"X-CSRF-Token": login_a.json()["csrf_token"]}
    fb_res = client.post(
        "/api/v1/feedback",
        headers=headers_a,
        json={
            "transaction_id": qxz["sample_transaction_id"],
            "merchant_raw": qxz["sample_merchant_raw"],
            "corrected_category_id": food_cat_a["id"],
            "rule_pattern": qxz["group_key"],
            "apply_to_existing": True,
        },
    )
    assert fb_res.status_code == 201, fb_res.text
    assert fb_res.json()["updated_existing_count"] == 3

    assert client.get("/api/v1/transactions/review-groups").json() == []

    # Verify User B's transaction is STILL untouched and needing review!
    login_b = client.post(
        "/api/v1/auth/login",
        json={"email": "grp-b@example.com", "password": "StrongPassword!123"},
    )
    assert login_b.status_code == 200
    assert any(
        g["group_key"] == "qxzvplmk"
        for g in client.get("/api/v1/transactions/review-groups").json()
    )


def test_demo_phase5_forecast_backtest_recurring_anomalies_insights_and_whatif(
    client: TestClient,
) -> None:
    demo = client.post("/api/v1/demo")
    assert demo.status_code == 201, demo.text
    headers = {"X-CSRF-Token": demo.json()["csrf_token"]}

    # Recurring payments already detected on demo history.
    rec_res = client.get("/api/v1/recurring")
    assert rec_res.status_code == 200
    rec_data = rec_res.json()
    assert rec_data["suggested_count"] >= 2
    first_rec = rec_data["items"][0]
    conf_res = client.patch(
        f"/api/v1/recurring/{first_rec['id']}",
        headers=headers,
        json={"status": "confirmed"},
    )
    assert conf_res.status_code == 200
    assert conf_res.json()["status"] == "confirmed"

    # Forecast + backtest vs simple baseline + exact additive components.
    fc = client.get("/api/v1/forecast").json()
    assert fc["backtest"]["evaluated_points"] >= 2
    assert isinstance(fc["backtest"]["baseline_wins"], bool)
    assert (
        fc["spent_so_far_paise"]
        + fc["recurring_still_due_paise"]
        + fc["projected_variable_remaining_paise"]
        == fc["forecast_paise"]
    )
    assert (
        abs(
            sum(c["value"] for c in fc["explanation"]["components"])
            - fc["explanation"]["total_value"]
        )
        < 0.01
    )

    # What-If with no-op matches forecast identically!
    sim_noop = client.post(
        "/api/v1/simulate",
        headers=headers,
        json={
            "category_pct_changes": {},
            "paused_recurring_ids": [],
            "extra_monthly_savings_paise": 0,
        },
    ).json()
    assert sim_noop["baseline"]["forecast_paise"] == fc["forecast_paise"]
    assert sim_noop["simulated"]["forecast_paise"] == fc["forecast_paise"]
    assert sim_noop["monthly_savings_delta_paise"] == 0

    # What-If cutting Food by 30% reduces forecast & preserves exact explanation sum.
    sim_cut = client.post(
        "/api/v1/simulate",
        headers=headers,
        json={
            "category_pct_changes": {"food_dining": -30},
            "paused_recurring_ids": [],
            "extra_monthly_savings_paise": 1000_00,
        },
    ).json()
    assert sim_cut["simulated"]["forecast_paise"] <= sim_cut["baseline"]["forecast_paise"]
    assert (
        abs(
            sum(c["value"] for c in sim_cut["explanation"]["components"])
            - sim_cut["explanation"]["total_value"]
        )
        < 0.01
    )

    # Insights ranked descending by rupee impact, every insight has additive Why?.
    ins_data = client.get("/api/v1/insights").json()
    items = ins_data["items"]
    assert len(items) >= 2
    impacts = [it["impact_paise"] for it in items]
    assert impacts == sorted(impacts, reverse=True)
    for it in items:
        exp = it["explanation_json"]
        assert abs(sum(c["value"] for c in exp["components"]) - exp["total_value"]) < 0.02

    # Anomaly detection + dismiss.
    anomalies = ins_data["anomalies"]["items"]
    assert len(anomalies) >= 1
    top_anom_id = anomalies[0]["transaction_id"]
    dis = client.post(f"/api/v1/anomalies/{top_anom_id}/dismiss", headers=headers)
    assert dis.status_code == 200
    after_anom = client.get("/api/v1/anomalies").json()["items"]
    assert all(a["transaction_id"] != top_anom_id for a in after_anom)

    # Check authorization: a second user gets 404 on first user's recurring payment.
    user2 = client.post(
        "/api/v1/auth/register",
        json={
            "email": "other-p5@example.com",
            "password": "StrongPassword!123",
            "display_name": "B",
        },
    )
    h2 = {"X-CSRF-Token": user2.json()["csrf_token"]}
    idor = client.patch(
        f"/api/v1/recurring/{first_rec['id']}", headers=h2, json={"status": "rejected"}
    )
    assert idor.status_code == 404
    assert isinstance(date.today(), date)
