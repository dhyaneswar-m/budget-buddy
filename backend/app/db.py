"""Database engine and session management.

Written for portability between SQLite (local dev) and PostgreSQL (production)
simply by changing DATABASE_URL in .env.
"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    """Create ./data/ automatically so a fresh clone starts with zero setup."""
    if not database_url.startswith("sqlite:///"):
        return
    raw_path = database_url.removeprefix("sqlite:///")
    if raw_path == ":memory:" or not raw_path:
        return
    db_path = Path(raw_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)


def build_engine(database_url: str | None = None) -> Engine:
    """Build a SQLAlchemy engine tuned for either SQLite or PostgreSQL."""
    settings = get_settings()
    url = database_url or settings.database_url
    _ensure_sqlite_parent_dir(url)

    is_sqlite = url.startswith("sqlite")
    connect_args: dict[str, Any] = {"check_same_thread": False} if is_sqlite else {}
    engine_kwargs: dict[str, Any] = {
        "pool_pre_ping": True,
        "connect_args": connect_args,
    }
    if not is_sqlite:
        # Connection pooling matters for PostgreSQL; SQLite uses NullPool/SingletonThreadPool.
        engine_kwargs["pool_size"] = 5
        engine_kwargs["max_overflow"] = 10

    engine = create_engine(url, **engine_kwargs)

    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _configure_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            # Enforce FK cascades (SQLite disables foreign keys by default!).
            cursor.execute("PRAGMA foreign_keys=ON")
            # WAL allows concurrent reads during 5k-row imports and speeds up writes.
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            # Wait briefly instead of throwing "database is locked" on concurrent writes.
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

    return engine


engine: Engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_session_factory() -> sessionmaker[Session]:
    """Dependency returning the sessionmaker so background jobs reuse test DB overrides."""
    return SessionLocal


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding one transactional session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
