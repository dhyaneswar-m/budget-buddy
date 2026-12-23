"""Privacy-safe structured logging.

Rule: NEVER log passwords, cookies, CSRF tokens, emails, SMS content, merchant
strings, or transaction amounts. Log only operational metadata (route, status,
latency, request_id, coarse event names).
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any


class JsonFormatter(logging.Formatter):
    """Render log records as compact single-line JSON without sensitive payloads."""

    _ALLOW_EXTRA = (
        "request_id",
        "method",
        "path",
        "status_code",
        "duration_ms",
        "event",
        "count",
    )

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in self._ALLOW_EXTRA:
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        return json.dumps(payload, ensure_ascii=True)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    # Silence noisy SQL/access logs that might echo bound parameters or emails.
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
