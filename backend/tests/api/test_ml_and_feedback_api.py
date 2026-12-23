"""API tests for Phase 3 categorization, per-user isolation, recategorize, and report."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _register(client: TestClient, email: str, name: str) -> str:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "display_name": name},
    )
    assert res.status_code == 201, res.text
    return str(res.json()["csrf_token"])


def test_suggest_category_and_low_confidence_asks_user(client: TestClient) -> None:
    csrf = _register(client, "mluser@example.com", "Kiran")

    # Keyword rule match.
    kw = client.post(
        "/api/v1/transactions/suggest-category",
        headers={"X-CSRF-Token": csrf},
        json={"merchant_raw": "UPI-SWIGGY-8842@ybl"},
    )
    assert kw.status_code == 200
    assert kw.json()["source"] == "keyword_rule"
    assert kw.json()["category_slug"] == "food_dining"
    assert kw.json()["confidence_band"] == "high"

    # Nonsense / unseen merchant -> low confidence asks user (needs_review=True).
    low = client.post(
        "/api/v1/transactions/suggest-category",
        headers={"X-CSRF-Token": csrf},
        json={"merchant_raw": "QXZVPLMK 448811"},
    )
    assert low.status_code == 200
    assert low.json()["confidence_band"] == "low"
    assert low.json()["needs_review"] is True
    assert low.json()["category_slug"] == "other"
    assert low.json()["explanation"]["unit"] == "logit"


def test_correction_changes_next_prediction_for_that_user_only(client: TestClient) -> None:
    # User A registers and gets initial suggestion for an arbitrary merchant.
    csrf_a = _register(client, "alice.ml@example.com", "Alice")
    cats_a = client.get("/api/v1/categories").json()
    edu_a = next(c for c in cats_a if c["slug"] == "education")

    before_a = client.post(
        "/api/v1/transactions/suggest-category",
        headers={"X-CSRF-Token": csrf_a},
        json={"merchant_raw": "UPI-BRIGHTMIND CLUB-7788@ybl"},
    ).json()
    assert before_a["source"] != "user_rule"

    # User A creates a transaction (auto-categorized) and corrects it to Education.
    tx_a = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf_a},
        json={
            "tx_date": "2026-12-15",
            "amount_paise": 99900,
            "direction": "debit",
            "merchant_raw": "UPI-BRIGHTMIND CLUB-7788@ybl",
        },
    ).json()["transaction"]

    fb = client.post(
        "/api/v1/feedback",
        headers={"X-CSRF-Token": csrf_a},
        json={
            "transaction_id": tx_a["id"],
            "merchant_raw": "UPI-BRIGHTMIND CLUB-7788@ybl",
            "corrected_category_id": edu_a["id"],
            "apply_to_existing": True,
        },
    )
    assert fb.status_code == 201, fb.text
    rule_id_a = fb.json()["created_rule_id"]

    # User A's NEXT prediction for a different UPI ref at same merchant MUST hit user_rule!
    after_a = client.post(
        "/api/v1/transactions/suggest-category",
        headers={"X-CSRF-Token": csrf_a},
        json={"merchant_raw": "UPI-BRIGHTMIND CLUB-9911@okaxis"},
    ).json()
    assert after_a["source"] == "user_rule"
    assert after_a["category_slug"] == "education"
    assert after_a["confidence_band"] == "high"
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_a})

    # User B MUST NOT be affected by User A's correction or delete User A's rule!
    csrf_b = _register(client, "bob.ml@example.com", "Bob")
    pred_b = client.post(
        "/api/v1/transactions/suggest-category",
        headers={"X-CSRF-Token": csrf_b},
        json={"merchant_raw": "UPI-BRIGHTMIND CLUB-9911@okaxis"},
    ).json()
    assert pred_b["source"] != "user_rule"
    assert pred_b["category_slug"] != "education" or pred_b["source"] != "user_rule"
    assert (
        client.delete(
            f"/api/v1/merchant-rules/{rule_id_a}",
            headers={"X-CSRF-Token": csrf_b},
        ).status_code
        == 404
    )


def test_recategorize_updates_auto_rows_and_never_overwrites_user_chosen(
    client: TestClient,
) -> None:
    csrf = _register(client, "recat@example.com", "Dev")
    cats = client.get("/api/v1/categories").json()
    health = next(c for c in cats if c["slug"] == "health")

    # Transaction 1: user manually chose Health for Swiggy -> MUST NEVER be overwritten!
    manual_tx = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": "2026-12-10",
            "amount_paise": 35000,
            "direction": "debit",
            "merchant_raw": "UPI-SWIGGY-1122@ybl",
            "category_id": health["id"],
        },
    ).json()["transaction"]
    assert manual_tx["categorization_source"] == "user_manual"

    # Transaction 2: auto-categorized (omitted category_id).
    auto_tx = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": "2026-12-11",
            "amount_paise": 25000,
            "direction": "debit",
            "merchant_raw": "ZOMATO ORDER",
        },
    ).json()["transaction"]
    assert auto_tx["category_slug"] == "food_dining"

    res = client.post("/api/v1/transactions/recategorize", headers={"X-CSRF-Token": csrf})
    assert res.status_code == 200
    body = res.json()
    assert body["skipped_user_chosen_count"] == 1
    assert body["updated_count"] == 1

    # Confirm user-chosen Health on Swiggy is completely untouched.
    check_manual = client.get(f"/api/v1/transactions/{manual_tx['id']}").json()
    assert check_manual["category_slug"] == "health"
    assert check_manual["categorization_source"] == "user_manual"


def test_model_report_endpoint(client: TestClient) -> None:
    res = client.get("/api/v1/model-report")
    assert res.status_code == 200
    body = res.json()
    assert body["merchant_counts"]["overlap_train_test"] == 0
    assert len(body["per_class"]) == 15
    assert len(body["confusion_matrix"]) == 15
