"""Typed application exceptions and consistent JSON error envelope.

All API errors follow:
    {
      "error": {
        "code": "...",
        "message": "...",
        "details": [...],
        "request_id": "..."
      }
    }
This makes frontend error handling predictable and prevents leaking stack traces.
"""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base error raised by services/routers and rendered cleanly by middleware."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []


class ConflictError(AppError):
    def __init__(self, message: str, code: str = "CONFLICT") -> None:
        super().__init__(status_code=409, code=code, message=message)


class UnauthorizedError(AppError):
    def __init__(
        self, message: str = "Authentication required.", code: str = "UNAUTHORIZED"
    ) -> None:
        super().__init__(status_code=401, code=code, message=message)


class ForbiddenError(AppError):
    def __init__(
        self, message: str = "You do not have permission for this action.", code: str = "FORBIDDEN"
    ) -> None:
        super().__init__(status_code=403, code=code, message=message)


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found.", code: str = "NOT_FOUND") -> None:
        super().__init__(status_code=404, code=code, message=message)


class ValidationAppError(AppError):
    def __init__(
        self,
        message: str,
        code: str = "VALIDATION_ERROR",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(status_code=422, code=code, message=message, details=details)
