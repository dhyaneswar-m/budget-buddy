"""Import batch repository — tracks async 5k CSV progress & batch undo."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import now_utc
from app.models.entities import ImportBatch


class ImportBatchRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self,
        user_id: str,
        *,
        source_type: str,
        filename_sanitized: str | None,
        status: str,
        total_rows: int,
        column_mapping_json: dict[str, Any] | None = None,
        error_report_json: dict[str, Any] | None = None,
        error_rows: int = 0,
    ) -> ImportBatch:
        batch = ImportBatch(
            user_id=user_id,
            source_type=source_type,
            filename_sanitized=filename_sanitized,
            status=status,
            total_rows=total_rows,
            error_rows=error_rows,
            column_mapping_json=column_mapping_json,
            error_report_json=error_report_json,
        )
        self.db.add(batch)
        self.db.flush()
        return batch

    def get_for_user(self, user_id: str, batch_id: str) -> ImportBatch | None:
        stmt = select(ImportBatch).where(
            ImportBatch.user_id == user_id,
            ImportBatch.id == batch_id,
        )
        return self.db.scalar(stmt)

    def list_for_user(self, user_id: str, limit: int = 20) -> list[ImportBatch]:
        stmt = (
            select(ImportBatch)
            .where(ImportBatch.user_id == user_id)
            .order_by(ImportBatch.created_at.desc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def save(self, batch: ImportBatch) -> ImportBatch:
        self.db.add(batch)
        self.db.flush()
        return batch

    def mark_completed(self, batch: ImportBatch) -> None:
        batch.status = "completed"
        batch.completed_at = now_utc()
        self.db.add(batch)
        self.db.flush()
