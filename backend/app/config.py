"""Application configuration loaded from environment variables / .env file.

Using pydantic-settings keeps secrets out of source code and fails fast on
invalid config values at startup instead of silently misbehaving at runtime.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "Budget Buddy"
    api_v1_prefix: str = "/api/v1"

    # SQLite for local dev; swap DATABASE_URL to postgresql+psycopg://... for prod.
    database_url: str = "sqlite:///./data/budget_buddy.db"

    # Explicit allow-list (browsers reject "*" when credentials/cookies are sent).
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Secure must be True behind HTTPS in production.
    # For local http://localhost dev it can be set False in .env.
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    session_cookie_name: str = "bb_session"
    session_ttl_hours: int = 168  # 7 days

    # Auth rate limiting protects against brute-force password guessing.
    rate_limit_enabled: bool = True
    auth_rate_limit: str = "10/minute"
    rate_limit_storage_uri: str = "memory://"

    # Demo accounts older than 24 hours are automatically purged.
    demo_user_ttl_hours: int = 24

    # Optional LLM rewriter is OFF by default so the app runs fully offline.
    llm_enabled: bool = False
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""

    log_level: str = "INFO"

    @field_validator("session_ttl_hours", "demo_user_ttl_hours")
    @classmethod
    def _positive_hours(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("Retention/TTL hours must be positive.")
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cache settings so every dependency reads the same validated snapshot."""
    return Settings()
