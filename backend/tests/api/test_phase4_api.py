"""API tests for Phase 4: dashboard hand calc, refunds/transfers, demo real ML, IDOR."""

from __future__ import annotations

from datetime import date

from app.core.time import get_budget_cycle, today_ist
from fastapi.testclient import TestClient


def _register(client: TestClient, email: str, name: str) -> str:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "display_name": name},
    )
    assert res.status_code == 201, res.text
    return str(res.json()["csrf_token"])


def test_dashboard_refunds_transfers_savings_and_budgets_match_hand_calc(
    client: TestClient,
) -> None:
    csrf = _register(client, "calc@example.com", "Riya")
    today = today_ist()
    cycle = get_budget_cycle(today, income_day=1, mode="calendar")
    cats = {c["slug"]: c for c in client.get("/api/v1/categories").json()}

    # Onboarding: income ₹50,000, savings goal ₹10,000, total budget ₹20,000, Food ₹5,000.
    client.post(
        "/api/v1/auth/onboarding",
        headers={"X-CSRF-Token": csrf},
        json={
            "monthly_income_paise": 50_00_000,
            "income_day": 1,
            "budget_cycle_mode": "calendar",
            "monthly_savings_target_paise": 10_00_000,
            "monthly_total_budget_paise": 20_00_000,
            "category_budgets": [
                {"category_id": cats["food_dining"]["id"], "limit_paise": 5_00_000}
            ],
        },
    )

    tx_date = cycle.start.isoformat()
    # Food debit ₹4,500
    client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": tx_date,
            "amount_paise": 4_50_000,
            "direction": "debit",
            "merchant_raw": "Swiggy Feast",
            "category_id": cats["food_dining"]["id"],
        },
    )
    # Food refund ₹500 -> net Food spend MUST be ₹4,000 (80% EXACT -> watch_80!)
    client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": tx_date,
            "amount_paise": 50_000,
            "direction": "credit",
            "merchant_raw": "Swiggy Refund",
            "category_id": cats["food_dining"]["id"],
        },
    )
    # Transfer ₹8,000 -> MUST NOT count as spending!
    client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": tx_date,
            "amount_paise": 8_00_000,
            "direction": "debit",
            "merchant_raw": "Own Savings Transfer",
            "category_id": cats["transfers"]["id"],
        },
    )
    # SIP Savings ₹6,000 -> MUST NOT count as spending, tracked in saved_this_cycle_paise!
    client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": tx_date,
            "amount_paise": 6_00_000,
            "direction": "debit",
            "merchant_raw": "Zerodha SIP",
            "category_id": cats["investments_savings"]["id"],
        },
    )

    dash = client.get("/api/v1/dashboard").json()
    sts = dash["safe_to_spend"]
    # Net spent = ₹4,500 - ₹500 = ₹4,000 (400000 paise)
    assert sts["spent_so_far_paise"] == 4_00_000
    assert sts["saved_this_cycle_paise"] == 6_00_000
    expected_avail = 50_00_000 - 10_00_000 - 4_00_000
    assert sts["available_paise"] == expected_avail
    assert sts["safe_today_paise"] == expected_avail // cycle.days_remaining_incl_today

    # Food budget ₹5,000 with ₹4,000 net spent = 80.0% -> watch_80 alert!
    food_b = next(
        b for b in dash["spent_vs_budget"]["categories"] if b["category_slug"] == "food_dining"
    )
    assert food_b["spent_paise"] == 4_00_000
    assert food_b["percent_used"] == 80.0
    assert food_b["alert_level"] == "watch_80"
    assert len(dash["spent_vs_budget"]["active_alerts"]) == 1

    # Dismiss 80% alert -> disappears from active_alerts!
    assert (
        client.post(
            f"/api/v1/budgets/{food_b['id']}/dismiss-alert",
            headers={"X-CSRF-Token": csrf},
            json={"level": "80"},
        ).status_code
        == 200
    )
    after_b = client.get("/api/v1/budgets").json()
    assert after_b["active_alerts"] == []


def test_demo_data_uses_real_categorizer_including_low_confidence(client: TestClient) -> None:
    res = client.post("/api/v1/demo")
    assert res.status_code == 201, res.text
    assert res.json()["user"]["is_demo"] is True

    txs = client.get("/api/v1/transactions?page_size=200").json()["items"]
    assert len(txs) >= 80  # 6 months of realistic transactions

    # EVERY row must carry a real explanation from CategorizerService (no hardcoded labels!).
    assert all(tx["explanation_json"] is not None for tx in txs)
    sources = {tx["categorization_source"] for tx in txs}
    assert "keyword_rule" in sources
    assert "fallback_other" in sources or any(tx["needs_review"] for tx in txs)
    assert any(tx["needs_review"] for tx in txs)

    dash = client.get("/api/v1/dashboard").json()
    assert dash["needs_review_count"] >= 1
    assert len(dash["category_breakdown"]) >= 3
    assert len(dash["daily_trend"]) >= 1
    assert len(dash["goals_summary"]["items"]) == 2


def test_goals_crud_required_monthly_and_idor_isolation(client: TestClient) -> None:
    csrf_b = _register(client, "goalb@example.com", "User B")
    created = client.post(
        "/api/v1/goals",
        headers={"X-CSRF-Token": csrf_b},
        json={
            "name": "Laptop Fund",
            "target_paise": 60_00_000,
            "current_paise": 12_00_000,
            "target_date": (date.today().replace(year=date.today().year + 1)).isoformat(),
        },
    )
    assert created.status_code == 201
    goal_id = created.json()["id"]
    assert created.json()["remaining_paise"] == 48_00_000
    assert created.json()["progress_pct"] == 20.0
    assert created.json()["required_monthly_paise"] == 4_00_000  # ₹48k / 12 mo = ₹4k/mo
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_b})

    # User A cannot modify or delete User B's goal.
    csrf_a = _register(client, "goala@example.com", "User A")
    assert (
        client.patch(
            f"/api/v1/goals/{goal_id}",
            headers={"X-CSRF-Token": csrf_a},
            json={"current_paise": 100},
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/v1/goals/{goal_id}",
            headers={"X-CSRF-Token": csrf_a},
        ).status_code
        == 404
    )
