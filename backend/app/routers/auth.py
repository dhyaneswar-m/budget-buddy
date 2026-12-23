"""Auth & profile endpoints under /api/v1/auth."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.routers.deps import get_auth_service, get_current_context, require_csrf
from app.routers.limiter import get_auth_rate_limit, limiter
from app.schemas.auth import (
    AuthSessionResponse,
    DeleteAccountRequest,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    SessionCheckResponse,
    UpdateProfileRequest,
    UserResponse,
)
from app.schemas.finance import OnboardingRequest
from app.services.account_service import OnboardingService
from app.services.auth_service import AuthenticatedContext, AuthService, build_cycle_summary

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_session_cookie(response: Response, settings: Settings, raw_token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )


def _clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
    )


def _to_session_response(ctx: AuthenticatedContext) -> AuthSessionResponse:
    return AuthSessionResponse(
        user=UserResponse.model_validate(ctx.user),
        csrf_token=ctx.session.csrf_token,
        active_cycle=build_cycle_summary(ctx.user),
    )


@router.post("/register", response_model=AuthSessionResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit(get_auth_rate_limit)
def register(
    request: Request,
    response: Response,
    payload: RegisterRequest,
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthSessionResponse:
    ctx = auth_service.register(
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
        user_agent_hint=request.headers.get("user-agent"),
    )
    assert ctx.raw_cookie_token is not None
    _set_session_cookie(response, settings, ctx.raw_cookie_token)
    return _to_session_response(ctx)


@router.post("/login", response_model=AuthSessionResponse)
@limiter.limit(get_auth_rate_limit)
def login(
    request: Request,
    response: Response,
    payload: LoginRequest,
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthSessionResponse:
    ctx = auth_service.login(
        email=payload.email,
        password=payload.password,
        user_agent_hint=request.headers.get("user-agent"),
    )
    assert ctx.raw_cookie_token is not None
    _set_session_cookie(response, settings, ctx.raw_cookie_token)
    return _to_session_response(ctx)


@router.post("/logout", response_model=MessageResponse)
def logout(
    response: Response,
    ctx: AuthenticatedContext = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    auth_service.logout(ctx)
    _clear_session_cookie(response, settings)
    return MessageResponse(message="Signed out successfully.")


@router.get("/session", response_model=SessionCheckResponse)
def check_session(
    request: Request,
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(get_auth_service),
) -> SessionCheckResponse:
    """Browser bootstrap check returning 200 (zero console 401 noise when logged out)."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        return SessionCheckResponse(authenticated=False)
    try:
        ctx = auth_service.resolve_session(raw_token)
    except Exception:
        return SessionCheckResponse(authenticated=False)
    return SessionCheckResponse(authenticated=True, session=_to_session_response(ctx))


@router.get("/me", response_model=AuthSessionResponse)
def get_me(ctx: AuthenticatedContext = Depends(get_current_context)) -> AuthSessionResponse:
    return _to_session_response(ctx)


@router.post("/onboarding", response_model=AuthSessionResponse)
def complete_onboarding(
    payload: OnboardingRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    updated_user = OnboardingService(db).complete(ctx.user, payload)
    return AuthSessionResponse(
        user=UserResponse.model_validate(updated_user),
        csrf_token=ctx.session.csrf_token,
        active_cycle=build_cycle_summary(updated_user),
    )


@router.patch("/me", response_model=AuthSessionResponse)
def update_me(
    payload: UpdateProfileRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthSessionResponse:
    updated_user = auth_service.update_profile(ctx.user, payload)
    return AuthSessionResponse(
        user=UserResponse.model_validate(updated_user),
        csrf_token=ctx.session.csrf_token,
        active_cycle=build_cycle_summary(updated_user),
    )


@router.delete("/account", response_model=MessageResponse)
def delete_account(
    payload: DeleteAccountRequest,
    response: Response,
    ctx: AuthenticatedContext = Depends(require_csrf),
    settings: Settings = Depends(get_settings),
    auth_service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    auth_service.delete_account(ctx.user, password=payload.password)
    _clear_session_cookie(response, settings)
    return MessageResponse(message="Your account and all data have been permanently deleted.")
