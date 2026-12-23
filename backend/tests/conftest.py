"""Shared pytest fixtures using an isolated temporary SQLite database.

Every test gets a clean database with all 12 tables and `foreign_keys=ON`
so cascade deletes, partial unique indexes, and constraints are tested for real.
"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from app.config import Settings, get_settings
from app.db import get_db, get_session_factory
from app.main import create_app
from app.models import Base
from app.routers.limiter import limiter
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker


@pytest.fixture()
def test_db_path(tmp_path: Path) -> Path:
    return tmp_path / "test_budget_buddy.db"


@pytest.fixture()
def test_settings(test_db_path: Path) -> Settings:
    return Settings(
        app_env="test",
        database_url=f"sqlite:///{test_db_path.as_posix()}",
        cookie_secure=False,
        rate_limit_enabled=True,
        auth_rate_limit="100/minute",
        demo_user_ttl_hours=24,
        llm_enabled=False,
    )


@pytest.fixture()
def db_session_factory(test_settings: Settings) -> Generator[sessionmaker[Session], None, None]:
    engine = create_engine(
        test_settings.database_url,
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_connection: object, _conn_record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    try:
        yield TestingSession
    finally:
        engine.dispose()


@pytest.fixture()
def db_session(db_session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    session = db_session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(
    db_session: Session,
    db_session_factory: sessionmaker[Session],
    test_settings: Settings,
) -> Generator[TestClient, None, None]:
    # Reset slowapi in-memory counters between tests so tests stay deterministic.
    limiter.reset()
    limiter.enabled = test_settings.rate_limit_enabled

    app = create_app(settings_override=test_settings)

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    def _override_get_settings() -> Settings:
        return test_settings

    def _override_factory() -> sessionmaker[Session]:
        return db_session_factory

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = _override_get_settings
    app.dependency_overrides[get_session_factory] = _override_factory

    with TestClient(app) as test_client:
        yield test_client
