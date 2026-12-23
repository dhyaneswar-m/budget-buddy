"""Transaction service — CRUD, undo/restore, refund/transfer semantics, dedup warning."""

from __future__ import annotations

import math

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.core.money import format_inr
from app.core.text_masking import derive_tx_kind, mask_sensitive_text, normalize_merchant
from app.models.entities import Category, Transaction
from app.repositories.account_repository import AccountRepository
from app.repositories.category_repository import CategoryRepository
from app.repositories.transaction_repository import TransactionFilter, TransactionRepository
from app.schemas.finance import (
    CategoryType,
    Direction,
    PaginatedTransactionsResponse,
    TransactionCreateRequest,
    TransactionCreateResult,
    TransactionResponse,
    TransactionUpdateRequest,
    TxKind,
)
from app.services.categorizer_service import CategorizerService, explanation_to_dict
from app.services.dedup_service import clean_bank_ref, make_ref_key


def to_transaction_response(
    tx: Transaction,
    categories_by_id: dict[str, Category],
    other_cat: Category | None,
) -> TransactionResponse:
    cat = categories_by_id.get(tx.category_id or "") or other_cat
    cat_type: CategoryType = "expense"
    if cat and cat.category_type in {"expense", "income", "transfer", "savings"}:
        cat_type = cat.category_type  # type: ignore[assignment]
    direction: Direction = "credit" if tx.direction == "credit" else "debit"
    raw_kind = tx.tx_kind
    if raw_kind == "income":
        tx_kind: TxKind = "income"
    elif raw_kind == "transfer":
        tx_kind = "transfer"
    elif raw_kind == "savings":
        tx_kind = "savings"
    elif raw_kind == "refund":
        tx_kind = "refund"
    else:
        tx_kind = "expense"

    return TransactionResponse(
        id=tx.id,
        account_id=tx.account_id,
        category_id=cat.id if cat else None,
        category_name=cat.name if cat else "Other",
        category_slug=cat.slug if cat else "other",
        category_color=cat.color_hex if cat else "#64748B",
        category_icon=cat.icon_name if cat else "tag",
        category_type=cat_type,
        import_batch_id=tx.import_batch_id,
        refund_of_transaction_id=tx.refund_of_transaction_id,
        tx_date=tx.tx_date,
        amount_paise=tx.amount_paise,
        direction=direction,
        tx_kind=tx_kind,
        merchant_raw=tx.merchant_raw,
        merchant_normalized=tx.merchant_normalized,
        note=tx.note,
        bank_ref=tx.bank_ref,
        source=tx.source,
        categorization_source=tx.categorization_source,
        ml_confidence=tx.ml_confidence,
        confidence_band=tx.confidence_band,
        needs_review=tx.needs_review,
        explanation_json=tx.explanation_json,
        is_one_off=tx.is_one_off,
        is_anomaly_dismissed=tx.is_anomaly_dismissed,
        occurrence_index=tx.occurrence_index,
        created_at=tx.created_at,
        updated_at=tx.updated_at,
    )


class TransactionService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.txs = TransactionRepository(db)
        self.categories = CategoryRepository(db)
        self.accounts = AccountRepository(db)

    def _category_map(self, user_id: str) -> tuple[dict[str, Category], Category | None]:
        cats = self.categories.list_for_user(user_id)
        by_id = {c.id: c for c in cats}
        other = next((c for c in cats if c.slug == "other"), None)
        return by_id, other

    def _resolve_account_id(self, user_id: str, requested_id: str | None) -> str:
        if requested_id:
            acct = self.accounts.get_for_user(user_id, requested_id)
            if acct is None:
                raise NotFoundError("Selected account not found.")
            return acct.id
        default_acct = self.accounts.get_default_for_user(user_id)
        if default_acct is None:
            raise ValidationAppError("Create an account before adding transactions.")
        return default_acct.id

    def _resolve_category(self, user_id: str, category_id: str | None) -> tuple[Category, str]:
        if category_id:
            cat = self.categories.get_for_user(user_id, category_id)
            if cat is None:
                raise NotFoundError("Selected category not found.")
            return cat, "user_manual"
        other = self.categories.get_by_slug(user_id, "other")
        if other is None:
            raise NotFoundError("Fallback 'Other' category missing.")
        # Phase 3 will run rule -> keyword -> ML categorization here when unset.
        return other, "fallback_other"

    def list_transactions(
        self,
        user_id: str,
        *,
        filters: TransactionFilter,
        page: int = 1,
        page_size: int = 25,
    ) -> PaginatedTransactionsResponse:
        rows, total = self.txs.list_paginated(
            user_id, filters=filters, page=page, page_size=page_size
        )
        by_id, other = self._category_map(user_id)
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
        return PaginatedTransactionsResponse(
            items=[to_transaction_response(row, by_id, other) for row in rows],
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
        )

    def get_transaction(self, user_id: str, tx_id: str) -> TransactionResponse:
        tx = self.txs.get_for_user(user_id, tx_id)
        if tx is None:
            raise NotFoundError("Transaction not found.")
        by_id, other = self._category_map(user_id)
        return to_transaction_response(tx, by_id, other)

    def create_manual(
        self, user_id: str, payload: TransactionCreateRequest
    ) -> TransactionCreateResult:
        account_id = self._resolve_account_id(user_id, payload.account_id)
        masked_merchant = mask_sensitive_text(payload.merchant_raw).masked_text[:240]
        merchant_norm = normalize_merchant(masked_merchant)
        masked_note = mask_sensitive_text(payload.note).masked_text[:240] if payload.note else None
        bank_ref = clean_bank_ref(payload.bank_ref)

        if payload.refund_of_transaction_id:
            orig = self.txs.get_for_user(user_id, payload.refund_of_transaction_id)
            if orig is None:
                raise NotFoundError("Original transaction for refund was not found.")

        if bank_ref is not None:
            existing_ref_keys = self.txs.get_existing_bank_ref_keys(user_id, {bank_ref})
            if make_ref_key(bank_ref, payload.direction, payload.amount_paise) in existing_ref_keys:
                raise ConflictError(
                    f"A {payload.direction} transaction with bank reference {bank_ref} "
                    "and the same amount already exists.",
                    "DUPLICATE_BANK_REF",
                )

        existing_count = self.txs.count_matching_manual(
            user_id,
            tx_date=payload.tx_date,
            amount_paise=payload.amount_paise,
            direction=payload.direction,
            merchant_normalized=merchant_norm,
        )
        # Warn inline on Quick Add when an identical same-day payment exists,
        # unless the user explicitly confirms adding another genuine payment.
        if existing_count > 0 and bank_ref is None and not payload.confirm_duplicate:
            return TransactionCreateResult(
                transaction=None,
                duplicate_warning=(
                    f"Found {existing_count} identical payment(s) of "
                    f"{format_inr(payload.amount_paise)} at {masked_merchant} on "
                    f"{payload.tx_date.isoformat()}. Add as another payment?"
                ),
                existing_match_count=existing_count,
            )

        if payload.category_id:
            cat, cat_source = self._resolve_category(user_id, payload.category_id)
            ml_conf: float | None = None
            conf_band: str | None = None
            needs_review = False
            explanation_json: dict[str, object] | None = {
                "method": "user_manual",
                "headline": f"You selected {cat.name} manually.",
                "formula": f"Manual choice -> {cat.slug}",
                "confidence": "high",
                "confidence_score": 1.0,
                "data_sufficiency": "sufficient",
                "unit": "rule",
                "total_value": 1.0,
                "components": [
                    {
                        "label": f"Manual category ({cat.name})",
                        "value": 1.0,
                        "direction": "positive",
                        "highlight_span": None,
                    }
                ],
                "evidence": [],
                "caveats": ["Manual choices are never overwritten by automatic categorisation."],
            }
        else:
            cat, pred = CategorizerService(self.db).predict(
                user_id, masked_merchant, record_rule_hit=True
            )
            cat_source = pred.source
            ml_conf = pred.confidence
            conf_band = pred.confidence_band
            needs_review = pred.needs_review
            explanation_json = explanation_to_dict(pred.explanation)

        tx_kind = derive_tx_kind(cat.category_type, payload.direction)
        tx = Transaction(
            user_id=user_id,
            account_id=account_id,
            category_id=cat.id,
            refund_of_transaction_id=payload.refund_of_transaction_id,
            tx_date=payload.tx_date,
            amount_paise=payload.amount_paise,
            direction=payload.direction,
            tx_kind=tx_kind,
            merchant_raw=masked_merchant,
            merchant_normalized=merchant_norm,
            note=masked_note,
            bank_ref=bank_ref,
            source="manual",
            categorization_source=cat_source,
            ml_confidence=ml_conf,
            confidence_band=conf_band,
            needs_review=needs_review,
            explanation_json=explanation_json,
            is_one_off=payload.is_one_off,
            occurrence_index=existing_count + 1,
        )
        try:
            self.txs.create(tx)
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("Duplicate bank reference number.", "DUPLICATE_BANK_REF") from exc

        by_id, other = self._category_map(user_id)
        return TransactionCreateResult(
            transaction=to_transaction_response(tx, by_id, other),
            existing_match_count=existing_count,
        )

    def update_transaction(
        self, user_id: str, tx_id: str, payload: TransactionUpdateRequest
    ) -> TransactionResponse:
        tx = self.txs.get_for_user(user_id, tx_id)
        if tx is None:
            raise NotFoundError("Transaction not found.")

        updates = payload.model_dump(exclude_unset=True)
        if "account_id" in updates and updates["account_id"] is not None:
            tx.account_id = self._resolve_account_id(user_id, updates["account_id"])
        if "category_id" in updates and updates["category_id"] is not None:
            cat = self.categories.get_for_user(user_id, updates["category_id"])
            if cat is None:
                raise NotFoundError("Selected category not found.")
            tx.category_id = cat.id
            tx.categorization_source = "user_manual"
            tx.needs_review = False
        if "merchant_raw" in updates and updates["merchant_raw"] is not None:
            tx.merchant_raw = mask_sensitive_text(updates["merchant_raw"]).masked_text[:240]
            tx.merchant_normalized = normalize_merchant(tx.merchant_raw)
        if "note" in updates:
            note_val = updates["note"]
            tx.note = mask_sensitive_text(note_val).masked_text[:240] if note_val else None
        if "bank_ref" in updates:
            tx.bank_ref = clean_bank_ref(updates["bank_ref"])
        if "tx_date" in updates and updates["tx_date"] is not None:
            tx.tx_date = updates["tx_date"]
        if "amount_paise" in updates and updates["amount_paise"] is not None:
            tx.amount_paise = updates["amount_paise"]
        if "direction" in updates and updates["direction"] is not None:
            tx.direction = updates["direction"]
        if "is_one_off" in updates and updates["is_one_off"] is not None:
            tx.is_one_off = updates["is_one_off"]
        if "is_anomaly_dismissed" in updates and updates["is_anomaly_dismissed"] is not None:
            tx.is_anomaly_dismissed = updates["is_anomaly_dismissed"]
        if "refund_of_transaction_id" in updates:
            ref_id = updates["refund_of_transaction_id"]
            if ref_id is not None and self.txs.get_for_user(user_id, ref_id) is None:
                raise NotFoundError("Original transaction for refund was not found.")
            tx.refund_of_transaction_id = ref_id

        # Recompute accounting kind whenever category or direction changes.
        active_cat = self.categories.get_for_user(user_id, tx.category_id or "")
        tx.tx_kind = derive_tx_kind(
            active_cat.category_type if active_cat else "expense", tx.direction
        )

        try:
            self.txs.save(tx)
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError("Duplicate bank reference number.", "DUPLICATE_BANK_REF") from exc

        by_id, other = self._category_map(user_id)
        return to_transaction_response(tx, by_id, other)

    def soft_delete_transaction(self, user_id: str, tx_id: str) -> None:
        tx = self.txs.get_for_user(user_id, tx_id)
        if tx is None:
            raise NotFoundError("Transaction not found.")
        self.txs.soft_delete(tx)
        self.db.commit()

    def restore_transaction(self, user_id: str, tx_id: str) -> TransactionResponse:
        tx = self.txs.get_for_user(user_id, tx_id, include_deleted=True)
        if tx is None:
            raise NotFoundError("Transaction not found.")
        if tx.deleted_at is None:
            by_id, other = self._category_map(user_id)
            return to_transaction_response(tx, by_id, other)
        try:
            self.txs.restore(tx)
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ConflictError(
                "Cannot restore: another active transaction uses the same bank reference.",
                "DUPLICATE_BANK_REF",
            ) from exc
        by_id, other = self._category_map(user_id)
        return to_transaction_response(tx, by_id, other)
