"""Shared FastAPI dependencies for DB sessions, authentication, and CSRF."""

from __future__ import annotations

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.errors import ForbiddenError
from app.core.security import constant_time_equals
from app.db import get_db
from app.services.auth_service import AuthenticatedContext, AuthService


def get_auth_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthService:
    return AuthService(db=db, settings=settings)


def get_current_context(
    request: Request,
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthenticatedContext:
    raw_token = request.cookies.get(settings.session_cookie_name)
    return auth_service.resolve_session(raw_token)


def require_csrf(
    request: Request,
    ctx: AuthenticatedContext = Depends(get_current_context),
) -> AuthenticatedContext:
    """Enforce double-submit CSRF token on all authenticated state-changing routes.

    Why? SameSite=Lax blocks most cross-site POSTs, and checking `X-CSRF-Token`
    against the server-side session token adds defense-in-depth across browsers.
    """
    header_token = request.headers.get("X-CSRF-Token", "")
    if not header_token or not constant_time_equals(ctx.session.csrf_token, header_token):
        raise ForbiddenError(
            message="Missing or invalid CSRF token. Please refresh and try again.",
            code="CSRF_INVALID",
        )
    return ctx
