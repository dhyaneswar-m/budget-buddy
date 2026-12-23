"""API & security tests for Foundation phase (auth, CSRF, isolation, cleanup)."""

from __future__ import annotations

from datetime import timedelta

from app.config import Settings
from app.core.security import hash_password
from app.core.time import now_utc
from app.models.entities import Account, Category, User, UserSession
from app.repositories.user_repository import UserRepository
from app.services.auth_service import AuthService
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session


def _register(
    client: TestClient,
    email: str = "aarav@example.com",
    password: str = "BudgetPass123!",
    display_name: str = "Aarav",
) -> dict[str, object]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": display_name},
    )
    assert res.status_code == 201, res.text
    return res.json()  # type: ignore[no-any-return]


def test_health_endpoint(client: TestClient) -> None:
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["llm_enabled"] is False
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"


def test_register_seeds_categories_and_default_account(
    client: TestClient, db_session: Session
) -> None:
    body = _register(client)
    user_id = body["user"]["id"]  # type: ignore[index]
    assert body["user"]["email"] == "aarav@example.com"  # type: ignore[index]
    assert body["user"]["budget_cycle_mode"] == "calendar"  # type: ignore[index]
    assert body["disclaimer"] == "This is a budgeting aid, not financial advice."
    assert "bb_session" in client.cookies

    cats = db_session.scalars(select(Category).where(Category.user_id == user_id)).all()
    assert len(cats) == 15

    accounts = db_session.scalars(select(Account).where(Account.user_id == user_id)).all()
    assert len(accounts) == 1
    assert accounts[0].is_default is True

    # Raw session token must never be stored in the DB — only SHA-256 hash.
    raw_cookie = client.cookies.get("bb_session")
    session_row = db_session.scalar(select(UserSession).where(UserSession.user_id == user_id))
    assert session_row is not None
    assert session_row.token_hash != raw_cookie


def test_duplicate_email_and_weak_password_rejected(client: TestClient) -> None:
    _register(client, email="dup@example.com")
    dup = client.post(
        "/api/v1/auth/register",
        json={"email": "DUP@example.com", "password": "BudgetPass123!", "display_name": "Dup"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"

    weak = client.post(
        "/api/v1/auth/register",
        json={"email": "short@example.com", "password": "123", "display_name": "Short"},
    )
    assert weak.status_code == 422
    assert weak.json()["error"]["code"] == "VALIDATION_ERROR"


def test_login_logout_and_revoked_cookie(client: TestClient) -> None:
    _register(client, email="meera@example.com", password="Password@123")

    bad_pw = client.post(
        "/api/v1/auth/login",
        json={"email": "meera@example.com", "password": "WrongPassword"},
    )
    assert bad_pw.status_code == 401
    assert bad_pw.json()["error"]["code"] == "INVALID_CREDENTIALS"

    unknown = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword"},
    )
    assert unknown.status_code == 401

    ok = client.post(
        "/api/v1/auth/login",
        json={"email": "meera@example.com", "password": "Password@123"},
    )
    assert ok.status_code == 200
    csrf = ok.json()["csrf_token"]

    # Mutating call without CSRF must fail with 403.
    blocked = client.post("/api/v1/auth/logout")
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "CSRF_INVALID"

    # Mutating call with valid CSRF succeeds and revokes session.
    logged_out = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert logged_out.status_code == 200

    me_after = client.get("/api/v1/auth/me")
    assert me_after.status_code == 401


def test_update_profile_switches_budget_cycle_mode(client: TestClient) -> None:
    body = _register(client, email="cycle@example.com")
    csrf = str(body["csrf_token"])

    updated = client.patch(
        "/api/v1/auth/me",
        headers={"X-CSRF-Token": csrf},
        json={
            "monthly_income_paise": 4500000,
            "income_day": 25,
            "budget_cycle_mode": "income_day",
            "monthly_savings_target_paise": 1000000,
        },
    )
    assert updated.status_code == 200, updated.text
    data = updated.json()
    assert data["user"]["monthly_income_paise"] == 4500000
    assert data["user"]["budget_cycle_mode"] == "income_day"
    assert data["active_cycle"]["mode"] == "income_day"
    assert data["active_cycle"]["income_day"] == 25


def test_delete_account_requires_password_and_cascades(
    client: TestClient, db_session: Session
) -> None:
    body = _register(client, email="bye@example.com", password="DeleteMe@123")
    csrf = str(body["csrf_token"])
    user_id = str(body["user"]["id"])  # type: ignore[index]

    wrong = client.request(
        "DELETE",
        "/api/v1/auth/account",
        headers={"X-CSRF-Token": csrf},
        json={"password": "wrong", "confirm_phrase": "DELETE"},
    )
    assert wrong.status_code == 422

    ok = client.request(
        "DELETE",
        "/api/v1/auth/account",
        headers={"X-CSRF-Token": csrf},
        json={"password": "DeleteMe@123", "confirm_phrase": "DELETE"},
    )
    assert ok.status_code == 200

    assert db_session.get(User, user_id) is None
    assert db_session.scalars(select(Category).where(Category.user_id == user_id)).all() == []
    assert db_session.scalars(select(UserSession).where(UserSession.user_id == user_id)).all() == []
    assert client.get("/api/v1/auth/me").status_code == 401


def test_purge_expired_demo_users_keeps_fresh_and_real_users(
    db_session: Session, test_settings: Settings
) -> None:
    repo = UserRepository(db_session)
    old_demo = repo.create(
        email="old-demo@demo.local",
        password_hash=hash_password("DemoPass123!"),
        display_name="Old Demo",
        is_demo=True,
    )
    old_demo.created_at = now_utc() - timedelta(hours=25)
    fresh_demo = repo.create(
        email="fresh-demo@demo.local",
        password_hash=hash_password("DemoPass123!"),
        display_name="Fresh Demo",
        is_demo=True,
    )
    real_user = repo.create(
        email="real@example.com",
        password_hash=hash_password("RealPass123!"),
        display_name="Real User",
        is_demo=False,
    )
    real_user.created_at = now_utc() - timedelta(hours=100)
    old_id = old_demo.id
    fresh_id = fresh_demo.id
    real_id = real_user.id
    db_session.commit()

    deleted_demos, _ = AuthService(db_session, test_settings).purge_stale_records()
    assert deleted_demos == 1
    assert db_session.get(User, old_id) is None
    assert db_session.get(User, fresh_id) is not None
    assert db_session.get(User, real_id) is not None
