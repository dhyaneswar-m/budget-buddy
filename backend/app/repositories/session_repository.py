"""Session repository — stores only SHA-256 hashes of raw session cookies."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.core.time import now_utc
from app.models.entities import UserSession


class SessionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self,
        *,
        user_id: str,
        token_hash: str,
        csrf_token: str,
        expires_at: datetime,
        user_agent_hint: str | None = None,
    ) -> UserSession:
        session_row = UserSession(
            user_id=user_id,
            token_hash=token_hash,
            csrf_token=csrf_token,
            expires_at=expires_at,
            user_agent_hint=user_agent_hint[:120] if user_agent_hint else None,
        )
        self.db.add(session_row)
        self.db.flush()
        return session_row

    def get_active_by_hash(self, token_hash: str) -> UserSession | None:
        stmt = select(UserSession).where(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
        )
        row = self.db.scalar(stmt)
        if row is None:
            return None
        expires = row.expires_at
        # SQLite may return naive datetimes even with timezone=True; normalize safely.
        if expires.tzinfo is None:
            from datetime import UTC

            expires = expires.replace(tzinfo=UTC)
        if expires <= now_utc():
            return None
        return row

    def revoke(self, session_row: UserSession) -> None:
        session_row.revoked_at = now_utc()
        self.db.add(session_row)
        self.db.flush()

    def purge_expired(self, before_utc: datetime) -> int:
        stmt = delete(UserSession).where(UserSession.expires_at < before_utc)
        result = self.db.execute(stmt)
        self.db.flush()
        return int(result.rowcount or 0) if isinstance(result, CursorResult) else 0
