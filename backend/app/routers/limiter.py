"""Rate limiter instance shared by routers (configured via .env)."""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import get_settings

_settings = get_settings()
_current_auth_limit: str = _settings.auth_rate_limit

limiter = Limiter(
    key_func=get_remote_address,
    enabled=_settings.rate_limit_enabled,
    storage_uri=_settings.rate_limit_storage_uri,
)


def set_auth_rate_limit(limit: str) -> None:
    global _current_auth_limit
    _current_auth_limit = limit


def get_auth_rate_limit() -> str:
    return _current_auth_limit
