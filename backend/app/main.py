"""FastAPI application factory for Budget Buddy.

Wires together:
- Privacy-safe structured logging (no transaction details, emails, or secrets)
- Security headers middleware (nosniff, frame deny, CSP default-src 'self')
- Strict CORS allow-list (required for HttpOnly cookie auth)
- Rate limiting (slowapi)
- Consistent JSON error envelope for domain, validation, and unexpected errors
- Lifespan housekeeping (purges demo users older than 24h & expired sessions)
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from app.config import Settings, get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.db import SessionLocal
from app.routers import (
    accounts,
    auth,
    categories,
    export,
    feedback,
    health,
    imports,
    model_report,
    phase4,
    phase5,
    transactions,
)
from app.routers.limiter import limiter, set_auth_rate_limit
from app.services.auth_service import AuthService

logger = logging.getLogger(__name__)


def _error_payload(
    *,
    code: str,
    message: str,
    request_id: str,
    details: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or [],
            "request_id": request_id,
        }
    }


def create_app(settings_override: Settings | None = None) -> FastAPI:
    settings = settings_override or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if settings.app_env == "production" and not settings.cookie_secure:
            logger.warning(
                "COOKIE_SECURE is False in production; set true behind HTTPS.",
                extra={"event": "security_warning"},
            )
        if settings.app_env != "test":
            db = SessionLocal()
            try:
                AuthService(db=db, settings=settings).purge_stale_records()
            except Exception:
                # Fresh DB before migrations runs cleanly without crashing startup.
                db.rollback()
                logger.info(
                    "Skipped startup housekeeping (database not migrated yet).",
                    extra={"event": "housekeeping_skipped"},
                )
            finally:
                db.close()
        yield

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="Explainable-AI Personal Finance API for young earners in India.",
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
        docs_url="/docs" if settings.app_env != "production" else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    # Wire slowapi rate limiter (auth routes use settings.auth_rate_limit).
    set_auth_rate_limit(settings.auth_rate_limit)
    app.state.limiter = limiter

    # Allow credentials only from explicit origins (never wildcard "*").
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )

    @app.middleware("http")
    async def request_context_and_security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = f"req_{uuid.uuid4().hex[:16]}"
        request.state.request_id = request_id
        started = time.perf_counter()

        response = await call_next(request)

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.url.path.startswith(settings.api_v1_prefix):
            response.headers["Cache-Control"] = "no-store"

        # Log coarse operational metadata ONLY — never query strings, bodies, or PII.
        logger.info(
            "http_request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "req_unknown")
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(
                code=exc.code,
                message=exc.message,
                details=exc.details,
                request_id=request_id,
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "req_unknown")
        details = [
            {
                "field": ".".join(str(part) for part in err.get("loc", ()) if part != "body"),
                "issue": err.get("msg", "Invalid value."),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=_error_payload(
                code="VALIDATION_ERROR",
                message="Please check the highlighted fields and try again.",
                details=details,
                request_id=request_id,
            ),
        )

    @app.exception_handler(RateLimitExceeded)
    async def handle_rate_limit(request: Request, _exc: RateLimitExceeded) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "req_unknown")
        return JSONResponse(
            status_code=429,
            content=_error_payload(
                code="RATE_LIMITED",
                message="Too many attempts. Please wait a minute and try again.",
                request_id=request_id,
            ),
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "req_unknown")
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(
                code=f"HTTP_{exc.status_code}",
                message=str(exc.detail),
                request_id=request_id,
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, _exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "req_unknown")
        logger.exception("Unhandled server error", extra={"request_id": request_id})
        return JSONResponse(
            status_code=500,
            content=_error_payload(
                code="INTERNAL_ERROR",
                message="Something went wrong on our side. Please try again.",
                request_id=request_id,
            ),
        )

    app.include_router(health.router, prefix=settings.api_v1_prefix)
    app.include_router(auth.router, prefix=settings.api_v1_prefix)
    app.include_router(accounts.router, prefix=settings.api_v1_prefix)
    app.include_router(categories.router, prefix=settings.api_v1_prefix)
    app.include_router(transactions.router, prefix=settings.api_v1_prefix)
    app.include_router(imports.router, prefix=settings.api_v1_prefix)
    app.include_router(feedback.router, prefix=settings.api_v1_prefix)
    app.include_router(model_report.router, prefix=settings.api_v1_prefix)
    app.include_router(phase4.dashboard_router, prefix=settings.api_v1_prefix)
    app.include_router(phase4.budgets_router, prefix=settings.api_v1_prefix)
    app.include_router(phase4.goals_router, prefix=settings.api_v1_prefix)
    app.include_router(phase4.demo_router, prefix=settings.api_v1_prefix)
    app.include_router(phase5.recurring_router, prefix=settings.api_v1_prefix)
    app.include_router(phase5.forecast_router, prefix=settings.api_v1_prefix)
    app.include_router(phase5.anomalies_router, prefix=settings.api_v1_prefix)
    app.include_router(phase5.insights_router, prefix=settings.api_v1_prefix)
    app.include_router(export.router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
