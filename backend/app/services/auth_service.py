"""Authentication & profile service.

Handles password hashing, opaque cookie session creation, timing-safe login,
profile updates, permanent account deletion, and 24-hour demo user cleanup.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.orm import Session

from app.config import Settings
from app.core.errors import ConflictError, NotFoundError, UnauthorizedError, ValidationAppError
from app.core.security import (
    generate_opaque_token,
    hash_password,
    hash_session_token,
    password_needs_rehash,
    verify_dummy_password,
    verify_password,
)
from app.core.time import BudgetCycle, BudgetCycleMode, get_budget_cycle, now_utc, today_ist
from app.models.entities import User, UserSession
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import CycleSummary, UpdateProfileRequest

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class AuthenticatedContext:
    user: User
    session: UserSession
    raw_cookie_token: str | None = None


def build_cycle_summary(user: User) -> CycleSummary:
    mode: BudgetCycleMode = "income_day" if user.budget_cycle_mode == "income_day" else "calendar"
    cycle: BudgetCycle = get_budget_cycle(
        today_ist(),
        income_day=user.income_day,
        mode=mode,
    )
    return CycleSummary(
        start=cycle.start.isoformat(),
        end=cycle.end.isoformat(),
        mode=cycle.mode,
        income_day=cycle.income_day,
        total_days=cycle.total_days,
        days_elapsed=cycle.days_elapsed,
        days_remaining_incl_today=cycle.days_remaining_incl_today,
        cycle_key=cycle.cycle_key,
        label=cycle.label,
    )


class AuthService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.users = UserRepository(db)
        self.sessions = SessionRepository(db)

    def _create_session(self, user: User, user_agent_hint: str | None) -> AuthenticatedContext:
        raw_token = generate_opaque_token()
        token_hash = hash_session_token(raw_token)
        csrf_token = generate_opaque_token()
        expires_at = now_utc() + timedelta(hours=self.settings.session_ttl_hours)
        session_row = self.sessions.create(
            user_id=user.id,
            token_hash=token_hash,
            csrf_token=csrf_token,
            expires_at=expires_at,
            user_agent_hint=user_agent_hint,
        )
        return AuthenticatedContext(user=user, session=session_row, raw_cookie_token=raw_token)

    def register(
        self,
        *,
        email: str,
        password: str,
        display_name: str,
        user_agent_hint: str | None = None,
    ) -> AuthenticatedContext:
        existing = self.users.get_by_email(email)
        if existing is not None:
            # Generic conflict message avoids leaking sensitive profile details.
            raise ConflictError(
                message="An account with this email already exists.",
                code="EMAIL_ALREADY_REGISTERED",
            )
        user = self.users.create(
            email=email,
            password_hash=hash_password(password),
            display_name=display_name,
            is_demo=False,
        )
        ctx = self._create_session(user, user_agent_hint)
        self.db.commit()
        logger.info("User registered", extra={"event": "auth_register"})
        return ctx

    def login(
        self,
        *,
        email: str,
        password: str,
        user_agent_hint: str | None = None,
    ) -> AuthenticatedContext:
        user = self.users.get_by_email(email)
        if user is None:
            # Equalize response timing so attackers cannot enumerate registered emails.
            verify_dummy_password(password)
            raise UnauthorizedError(
                message="Invalid email or password.",
                code="INVALID_CREDENTIALS",
            )
        if not verify_password(password, user.password_hash):
            logger.info("Failed login attempt", extra={"event": "auth_login_failed"})
            raise UnauthorizedError(
                message="Invalid email or password.",
                code="INVALID_CREDENTIALS",
            )
        # Transparently upgrade legacy Argon2 parameters on successful login.
        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
            self.users.update(user)

        ctx = self._create_session(user, user_agent_hint)
        self.db.commit()
        logger.info("User logged in", extra={"event": "auth_login"})
        return ctx

    def resolve_session(self, raw_cookie_token: str | None) -> AuthenticatedContext:
        if not raw_cookie_token:
            raise UnauthorizedError(message="Please sign in to continue.")
        token_hash = hash_session_token(raw_cookie_token)
        session_row = self.sessions.get_active_by_hash(token_hash)
        if session_row is None:
            raise UnauthorizedError(message="Your session has expired. Please sign in again.")
        user = self.users.get_by_id(session_row.user_id)
        if user is None:
            raise UnauthorizedError(message="Account no longer exists.")
        return AuthenticatedContext(user=user, session=session_row)

    def logout(self, ctx: AuthenticatedContext) -> None:
        self.sessions.revoke(ctx.session)
        self.db.commit()
        logger.info("User logged out", extra={"event": "auth_logout"})

    def update_profile(self, user: User, payload: UpdateProfileRequest) -> User:
        updates = payload.model_dump(exclude_unset=True)
        for field_name, value in updates.items():
            setattr(user, field_name, value)
        self.users.update(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def delete_account(self, user: User, *, password: str) -> None:
        if not user.is_demo and not verify_password(password, user.password_hash):
            raise ValidationAppError(
                message="Incorrect password. Account was not deleted.",
                code="INVALID_PASSWORD",
            )
        if self.users.get_by_id(user.id) is None:
            raise NotFoundError(message="Account not found.")
        self.users.delete_user(user.id)
        self.db.commit()
        logger.info("Account deleted permanently", extra={"event": "auth_account_deleted"})

    def purge_stale_records(self) -> tuple[int, int]:
        """Remove expired sessions and demo accounts older than DEMO_USER_TTL_HOURS."""
        now = now_utc()
        demo_cutoff = now - timedelta(hours=self.settings.demo_user_ttl_hours)
        deleted_demos = self.users.purge_expired_demo_users(demo_cutoff)
        deleted_sessions = self.sessions.purge_expired(now)
        self.db.commit()
        if deleted_demos or deleted_sessions:
            logger.info(
                "Purged stale records",
                extra={"event": "housekeeping_purge", "count": deleted_demos + deleted_sessions},
            )
        return deleted_demos, deleted_sessions
