"""Transaction repository — EVERY query takes `user_id` as its first argument.

Why? Making `user_id` mandatory at the repository layer structurally prevents
accidental cross-user reads, updates, deletes, or duplicate leaks (IDOR).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import func, insert, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.core.time import now_utc
from app.models.entities import Transaction
from app.services.dedup_service import DedupKey, RefKey


@dataclass(frozen=True, slots=True)
class TransactionFilter:
    q: str | None = None
    category_id: str | None = None
    account_id: str | None = None
    direction: str | None = None
    tx_kind: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    needs_review: bool | None = None
    is_one_off: bool | None = None
    min_paise: int | None = None
    max_paise: int | None = None
    sort: str = "date_desc"


class TransactionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_for_user(
        self, user_id: str, tx_id: str, *, include_deleted: bool = False
    ) -> Transaction | None:
        stmt = select(Transaction).where(Transaction.user_id == user_id, Transaction.id == tx_id)
        if not include_deleted:
            stmt = stmt.where(Transaction.deleted_at.is_(None))
        return self.db.scalar(stmt)

    def list_paginated(
        self,
        user_id: str,
        *,
        filters: TransactionFilter,
        page: int = 1,
        page_size: int = 25,
    ) -> tuple[list[Transaction], int]:
        conditions: list[Any] = [
            Transaction.user_id == user_id,
            Transaction.deleted_at.is_(None),
        ]
        if filters.q:
            pattern = f"%{filters.q.strip().lower()}%"
            conditions.append(
                or_(
                    func.lower(Transaction.merchant_raw).like(pattern),
                    func.lower(func.coalesce(Transaction.note, "")).like(pattern),
                    func.lower(func.coalesce(Transaction.bank_ref, "")).like(pattern),
                )
            )
        if filters.category_id:
            conditions.append(Transaction.category_id == filters.category_id)
        if filters.account_id:
            conditions.append(Transaction.account_id == filters.account_id)
        if filters.direction:
            conditions.append(Transaction.direction == filters.direction)
        if filters.tx_kind:
            conditions.append(Transaction.tx_kind == filters.tx_kind)
        if filters.date_from:
            conditions.append(Transaction.tx_date >= filters.date_from)
        if filters.date_to:
            conditions.append(Transaction.tx_date <= filters.date_to)
        if filters.needs_review is not None:
            conditions.append(Transaction.needs_review.is_(filters.needs_review))
        if filters.is_one_off is not None:
            conditions.append(Transaction.is_one_off.is_(filters.is_one_off))
        if filters.min_paise is not None:
            conditions.append(Transaction.amount_paise >= filters.min_paise)
        if filters.max_paise is not None:
            conditions.append(Transaction.amount_paise <= filters.max_paise)

        total = int(self.db.scalar(select(func.count(Transaction.id)).where(*conditions)) or 0)

        order_by_map = {
            "date_desc": (
                Transaction.tx_date.desc(),
                Transaction.created_at.desc(),
                Transaction.id.desc(),
            ),
            "date_asc": (
                Transaction.tx_date.asc(),
                Transaction.created_at.asc(),
                Transaction.id.asc(),
            ),
            "amount_desc": (Transaction.amount_paise.desc(), Transaction.tx_date.desc()),
            "amount_asc": (Transaction.amount_paise.asc(), Transaction.tx_date.desc()),
        }
        order_cols = order_by_map.get(filters.sort, order_by_map["date_desc"])

        offset = (page - 1) * page_size
        stmt = (
            select(Transaction)
            .where(*conditions)
            .order_by(*order_cols)
            .offset(offset)
            .limit(page_size)
        )
        return list(self.db.scalars(stmt).all()), total

    def create(self, tx: Transaction) -> Transaction:
        self.db.add(tx)
        self.db.flush()
        return tx

    def bulk_insert_mappings(self, rows: list[dict[str, Any]]) -> None:
        """Fast single-statement chunk insert used by 5,000-row CSV imports."""
        if not rows:
            return
        self.db.execute(insert(Transaction), rows)
        self.db.flush()

    def save(self, tx: Transaction) -> Transaction:
        self.db.add(tx)
        self.db.flush()
        return tx

    def soft_delete(self, tx: Transaction) -> None:
        tx.deleted_at = now_utc()
        self.db.add(tx)
        self.db.flush()

    def restore(self, tx: Transaction) -> None:
        tx.deleted_at = None
        self.db.add(tx)
        self.db.flush()

    def soft_delete_by_batch(self, user_id: str, batch_id: str) -> int:
        stmt = (
            update(Transaction)
            .where(
                Transaction.user_id == user_id,
                Transaction.import_batch_id == batch_id,
                Transaction.deleted_at.is_(None),
            )
            .values(deleted_at=now_utc())
        )
        result = self.db.execute(stmt)
        self.db.flush()
        return int(result.rowcount or 0) if isinstance(result, CursorResult) else 0

    def get_existing_bank_ref_keys(self, user_id: str, refs: set[str]) -> set[RefKey]:
        """Return existing (bank_ref, direction, amount_paise) tuples for composite dedup."""
        if not refs:
            return set()
        found: set[RefKey] = set()
        # Chunk IN clauses below SQLite's parameter bind limit (999 on older builds).
        ref_list = list(refs)
        for start in range(0, len(ref_list), 400):
            chunk = ref_list[start : start + 400]
            stmt = select(
                Transaction.bank_ref, Transaction.direction, Transaction.amount_paise
            ).where(
                Transaction.user_id == user_id,
                Transaction.deleted_at.is_(None),
                Transaction.bank_ref.in_(chunk),
            )
            for ref, direction, amount_paise in self.db.execute(stmt).all():
                if ref:
                    found.add((str(ref), str(direction), int(amount_paise)))
        return found

    def get_existing_occurrence_counts(
        self,
        user_id: str,
        *,
        min_date: date,
        max_date: date,
    ) -> dict[DedupKey, int]:
        stmt = (
            select(
                Transaction.tx_date,
                Transaction.amount_paise,
                Transaction.direction,
                Transaction.merchant_normalized,
                func.count(Transaction.id),
            )
            .where(
                Transaction.user_id == user_id,
                Transaction.deleted_at.is_(None),
                Transaction.tx_date >= min_date,
                Transaction.tx_date <= max_date,
            )
            .group_by(
                Transaction.tx_date,
                Transaction.amount_paise,
                Transaction.direction,
                Transaction.merchant_normalized,
            )
        )
        counts: dict[DedupKey, int] = {}
        for tx_date, amount_paise, direction, merchant_norm, cnt in self.db.execute(stmt).all():
            counts[(tx_date, int(amount_paise), str(direction), str(merchant_norm))] = int(cnt)
        return counts

    def count_matching_manual(
        self,
        user_id: str,
        *,
        tx_date: date,
        amount_paise: int,
        direction: str,
        merchant_normalized: str,
    ) -> int:
        stmt = select(func.count(Transaction.id)).where(
            Transaction.user_id == user_id,
            Transaction.deleted_at.is_(None),
            Transaction.tx_date == tx_date,
            Transaction.amount_paise == amount_paise,
            Transaction.direction == direction,
            Transaction.merchant_normalized == merchant_normalized,
        )
        return int(self.db.scalar(stmt) or 0)
