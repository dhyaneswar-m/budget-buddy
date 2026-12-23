"""Phase 2 API tests: onboarding, CRUD/undo, dedup re-import, SMS safety, IDOR isolation."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

SAMPLE_DIR = Path(__file__).resolve().parents[3] / "sample_data"


def _signup_and_get_csrf(client: TestClient, email: str, name: str) -> tuple[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "display_name": name},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    return str(body["csrf_token"]), str(body["user"]["id"])


def test_onboarding_accounts_categories_and_crud_undo(client: TestClient) -> None:
    csrf, _ = _signup_and_get_csrf(client, "onboard@example.com", "Kavya")
    cats = client.get("/api/v1/categories").json()
    food = next(c for c in cats if c["slug"] == "food_dining")
    transfers = next(c for c in cats if c["slug"] == "transfers")

    ob = client.post(
        "/api/v1/auth/onboarding",
        headers={"X-CSRF-Token": csrf},
        json={
            "monthly_income_paise": 5000000,
            "income_day": 1,
            "budget_cycle_mode": "calendar",
            "monthly_savings_target_paise": 1000000,
            "category_budgets": [{"category_id": food["id"], "limit_paise": 600000}],
        },
    )
    assert ob.status_code == 200
    assert ob.json()["user"]["onboarding_completed"] is True

    # Create custom category, attach a transaction, delete category -> moves to Other.
    custom = client.post(
        "/api/v1/categories",
        headers={"X-CSRF-Token": csrf},
        json={"name": "Pets", "category_type": "expense", "color_hex": "#0F766E"},
    )
    assert custom.status_code == 201
    custom_id = custom.json()["id"]

    tx_res = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": "2026-12-10",
            "amount_paise": 45000,
            "direction": "debit",
            "merchant_raw": "Pet Care Store",
            "category_id": custom_id,
        },
    )
    assert tx_res.status_code == 201
    tx_id = tx_res.json()["transaction"]["id"]
    assert tx_res.json()["transaction"]["tx_kind"] == "expense"

    # Inline duplicate warning when adding identical payment without confirm_duplicate.
    dup_warn = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": "2026-12-10",
            "amount_paise": 45000,
            "direction": "debit",
            "merchant_raw": "Pet Care Store",
            "category_id": custom_id,
        },
    )
    assert dup_warn.status_code == 201
    assert dup_warn.json()["transaction"] is None
    assert dup_warn.json()["duplicate_warning"] is not None

    # Confirming keeps the second genuine payment!
    kept = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": "2026-12-10",
            "amount_paise": 45000,
            "direction": "debit",
            "merchant_raw": "Pet Care Store",
            "category_id": custom_id,
            "confirm_duplicate": True,
        },
    )
    assert kept.json()["transaction"]["occurrence_index"] == 2

    # Credit into Food & Dining is classified as refund (not income).
    refund = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": "2026-12-11",
            "amount_paise": 15000,
            "direction": "credit",
            "merchant_raw": "Swiggy refund",
            "category_id": food["id"],
        },
    )
    assert refund.json()["transaction"]["tx_kind"] == "refund"

    # Transfer is excluded from spending & income.
    tr = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": "2026-12-12",
            "amount_paise": 300000,
            "direction": "debit",
            "merchant_raw": "Own Savings",
            "category_id": transfers["id"],
        },
    )
    assert tr.json()["transaction"]["tx_kind"] == "transfer"

    # Delete custom category -> existing tx reassigned to Other.
    del_cat = client.delete(f"/api/v1/categories/{custom_id}", headers={"X-CSRF-Token": csrf})
    assert del_cat.status_code == 200
    assert client.get(f"/api/v1/transactions/{tx_id}").json()["category_slug"] == "other"

    # Soft delete + Undo restore.
    assert (
        client.delete(f"/api/v1/transactions/{tx_id}", headers={"X-CSRF-Token": csrf}).status_code
        == 200
    )
    assert client.get(f"/api/v1/transactions/{tx_id}").status_code == 404
    restored = client.post(f"/api/v1/transactions/{tx_id}/restore", headers={"X-CSRF-Token": csrf})
    assert restored.status_code == 200
    assert restored.json()["id"] == tx_id


def test_csv_keeps_two_identical_payments_and_reimport_adds_nothing(client: TestClient) -> None:
    csrf, _ = _signup_and_get_csrf(client, "csv@example.com", "Rohan")
    csv_bytes = (SAMPLE_DIR / "sample_upi_statement.csv").read_bytes()

    preview = client.post(
        "/api/v1/import/csv/preview",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("sample_upi_statement.csv", csv_bytes, "text/csv")},
    )
    assert preview.status_code == 200, preview.text
    p = preview.json()
    assert p["total_data_rows"] == 16
    assert p["error_rows_count"] == 2  # Malformed date + missing amount
    assert p["exact_duplicate_count"] == 1  # Duplicate UTR990011223344 in sample file
    assert p["new_rows_count"] == 13  # Includes BOTH ₹50 Chai Point payments!

    mapping_json = json.dumps(p["suggested_mapping"])
    commit1 = client.post(
        "/api/v1/import/csv/commit",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("sample_upi_statement.csv", csv_bytes, "text/csv")},
        data={"mapping_json": mapping_json},
    )
    assert commit1.status_code == 202, commit1.text
    batch1 = client.get(f"/api/v1/import/batches/{commit1.json()['batch_id']}").json()
    assert batch1["status"] == "completed"
    assert batch1["imported_rows"] == 13
    assert batch1["skipped_duplicate_rows"] == 1
    assert batch1["error_rows"] == 2

    # Verify BOTH genuine identical ₹50 Chai Point payments were kept.
    chai = client.get("/api/v1/transactions?q=Chai").json()
    assert chai["total"] == 2

    # Re-importing the exact same CSV must add ZERO rows!
    commit2 = client.post(
        "/api/v1/import/csv/commit",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("sample_upi_statement.csv", csv_bytes, "text/csv")},
        data={"mapping_json": mapping_json},
    )
    assert commit2.status_code == 202
    batch2 = client.get(f"/api/v1/import/batches/{commit2.json()['batch_id']}").json()
    assert batch2["status"] == "completed"
    assert batch2["imported_rows"] == 0
    assert batch2["skipped_duplicate_rows"] == 14

    all_tx = client.get("/api/v1/transactions?page_size=50").json()
    assert all_tx["total"] == 13

    # Batch undo removes the first batch cleanly.
    undone = client.post(
        f"/api/v1/import/batches/{batch1['id']}/undo",
        headers={"X-CSRF-Token": csrf},
    )
    assert undone.status_code == 200
    assert undone.json()["status"] == "undone"
    assert client.get("/api/v1/transactions").json()["total"] == 0


def test_sms_parse_never_saves_and_ignores_otp_and_unrelated(client: TestClient) -> None:
    csrf, _ = _signup_and_get_csrf(client, "sms@example.com", "Priya")
    raw_sms = (SAMPLE_DIR / "sample_sms_messages.txt").read_text(encoding="utf-8")

    parsed = client.post(
        "/api/v1/import/sms/parse",
        headers={"X-CSRF-Token": csrf},
        json={"raw_text": raw_sms},
    )
    assert parsed.status_code == 200, parsed.text
    body = parsed.json()
    assert body["parsed_count"] == 3  # debit, credit, refund
    assert body["ignored_count"] == 3  # OTP, balance-only, promo

    # Crucial: parse endpoint must NEVER save anything before explicit confirmation.
    assert client.get("/api/v1/transactions").json()["total"] == 0

    confirm_items = [
        {
            "tx_date": item["tx_date"],
            "amount_paise": item["amount_paise"],
            "direction": item["direction"],
            "merchant_raw": item["merchant_raw"],
            "bank_ref": item["bank_ref"],
            "is_refund": item["is_refund"],
        }
        for item in body["items"]
        if item["status"] == "parsed"
    ]
    confirmed = client.post(
        "/api/v1/import/sms/confirm",
        headers={"X-CSRF-Token": csrf},
        json={"items": confirm_items},
    )
    assert confirmed.status_code == 201, confirmed.text
    assert confirmed.json()["imported_count"] == 3
    kinds = sorted(tx["tx_kind"] for tx in confirmed.json()["transactions"])
    assert "refund" in kinds


def test_user_a_cannot_read_edit_or_delete_user_b_transactions(client: TestClient) -> None:
    # Register User B and create a private transaction.
    csrf_b, _ = _signup_and_get_csrf(client, "userb@example.com", "User B")
    created_b = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf_b},
        json={
            "tx_date": "2026-12-15",
            "amount_paise": 99900,
            "direction": "debit",
            "merchant_raw": "Secret Merchant B",
        },
    )
    assert created_b.status_code == 201
    tx_b_id = created_b.json()["transaction"]["id"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_b})

    # Register/login as User A.
    csrf_a, _ = _signup_and_get_csrf(client, "usera@example.com", "User A")
    assert client.get("/api/v1/transactions").json()["total"] == 0
    assert client.get(f"/api/v1/transactions/{tx_b_id}").status_code == 404
    assert (
        client.patch(
            f"/api/v1/transactions/{tx_b_id}",
            headers={"X-CSRF-Token": csrf_a},
            json={"merchant_raw": "Hacked"},
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/v1/transactions/{tx_b_id}",
            headers={"X-CSRF-Token": csrf_a},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/transactions/{tx_b_id}/restore",
            headers={"X-CSRF-Token": csrf_a},
        ).status_code
        == 404
    )
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_a})

    # Verify User B's transaction is completely untouched.
    login_b = client.post(
        "/api/v1/auth/login",
        json={"email": "userb@example.com", "password": "StrongPassword123!"},
    )
    assert login_b.status_code == 200
    tx_b = client.get(f"/api/v1/transactions/{tx_b_id}").json()
    assert tx_b["merchant_raw"] == "Secret Merchant B"
    assert tx_b["amount_paise"] == 99900


def test_accounts_crud_and_transaction_update_and_filters(client: TestClient) -> None:
    csrf, _ = _signup_and_get_csrf(client, "mgmt@example.com", "Neha")

    # Accounts CRUD + default account guard.
    accts = client.get("/api/v1/accounts").json()
    default_id = accts[0]["id"]
    assert (
        client.delete(f"/api/v1/accounts/{default_id}", headers={"X-CSRF-Token": csrf}).status_code
        == 422
    )

    created = client.post(
        "/api/v1/accounts",
        headers={"X-CSRF-Token": csrf},
        json={"name": "Savings FD", "account_type": "savings"},
    )
    assert created.status_code == 201
    acct_id = created.json()["id"]
    assert (
        client.patch(
            f"/api/v1/accounts/{acct_id}",
            headers={"X-CSRF-Token": csrf},
            json={"name": "Emergency FD"},
        ).json()["name"]
        == "Emergency FD"
    )

    cats = client.get("/api/v1/categories").json()
    food = next(c for c in cats if c["slug"] == "food_dining")
    tx = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": "2026-12-20",
            "amount_paise": 50000,
            "direction": "debit",
            "merchant_raw": "Zomato",
            "account_id": acct_id,
            "category_id": food["id"],
        },
    ).json()["transaction"]

    # Update merchant, direction -> refund, and mark one-off.
    updated = client.patch(
        f"/api/v1/transactions/{tx['id']}",
        headers={"X-CSRF-Token": csrf},
        json={"merchant_raw": "Zomato Refund", "direction": "credit", "is_one_off": True},
    )
    assert updated.status_code == 200
    assert updated.json()["tx_kind"] == "refund"
    assert updated.json()["is_one_off"] is True

    # Filter by tx_kind=refund & is_one_off=true.
    filtered = client.get("/api/v1/transactions?tx_kind=refund&is_one_off=true").json()
    assert filtered["total"] == 1

    # Deleting an account in use returns 409; deleting unused account works.
    assert (
        client.delete(f"/api/v1/accounts/{acct_id}", headers={"X-CSRF-Token": csrf}).status_code
        == 409
    )
    unused = client.post(
        "/api/v1/accounts",
        headers={"X-CSRF-Token": csrf},
        json={"name": "Cash Wallet", "account_type": "cash"},
    ).json()["id"]
    assert (
        client.delete(f"/api/v1/accounts/{unused}", headers={"X-CSRF-Token": csrf}).status_code
        == 200
    )


def test_debit_and_refund_sharing_same_utr_are_both_saved(client: TestClient) -> None:
    csrf, _ = _signup_and_get_csrf(client, "utrrefund@example.com", "Asha")
    cats = client.get("/api/v1/categories").json()
    food = next(c for c in cats if c["slug"] == "food_dining")

    debit = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": "2026-12-10",
            "amount_paise": 38900,
            "direction": "debit",
            "merchant_raw": "Swiggy",
            "category_id": food["id"],
            "bank_ref": "UTR_SAME_999",
        },
    )
    assert debit.status_code == 201, debit.text

    # Full reversal sharing the EXACT same UTR must be saved.
    full_refund = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": "2026-12-10",
            "amount_paise": 38900,
            "direction": "credit",
            "merchant_raw": "Swiggy Reversal",
            "category_id": food["id"],
            "bank_ref": "UTR_SAME_999",
        },
    )
    assert full_refund.status_code == 201, full_refund.text
    assert full_refund.json()["transaction"]["tx_kind"] == "refund"

    # Partial refund sharing the EXACT same UTR must also be saved.
    partial_refund = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": "2026-12-11",
            "amount_paise": 12000,
            "direction": "credit",
            "merchant_raw": "Swiggy Partial Refund",
            "category_id": food["id"],
            "bank_ref": "UTR_SAME_999",
        },
    )
    assert partial_refund.status_code == 201, partial_refund.text

    # Duplicate debit with identical (ref, direction, amount) MUST be rejected with 409.
    dup_debit = client.post(
        "/api/v1/transactions",
        headers={"X-CSRF-Token": csrf},
        json={
            "tx_date": "2026-12-10",
            "amount_paise": 38900,
            "direction": "debit",
            "merchant_raw": "Swiggy",
            "category_id": food["id"],
            "bank_ref": "UTR_SAME_999",
        },
    )
    assert dup_debit.status_code == 409
    assert dup_debit.json()["error"]["code"] == "DUPLICATE_BANK_REF"
    assert client.get("/api/v1/transactions").json()["total"] == 3
