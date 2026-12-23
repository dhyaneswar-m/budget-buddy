"""Verify authentication rate limiting returns 429 with standard error envelope."""

from __future__ import annotations

from collections.abc import Generator

from app.config import Settings, get_settings
from app.db import get_db
from app.main import create_app
from app.routers.limiter import limiter
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def test_login_rate_limit_triggers_429(db_session: Session, test_settings: Settings) -> None:
    strict_settings = test_settings.model_copy(update={"auth_rate_limit": "2/minute"})
    limiter.reset()
    limiter.enabled = True
    app = create_app(settings_override=strict_settings)

    def _override_db() -> Generator[Session, None, None]:
        yield db_session

    def _override_settings() -> Settings:
        return strict_settings

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = _override_settings

    with TestClient(app) as tc:
        # First two attempts hit auth logic (401); third must be rate limited (429).
        r1 = tc.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "wrong"})
        r2 = tc.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "wrong"})
        r3 = tc.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "wrong"})
        assert r1.status_code == 401
        assert r2.status_code == 401
        assert r3.status_code == 429
        assert r3.json()["error"]["code"] == "RATE_LIMITED"
