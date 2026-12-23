"""CSV & SMS import orchestration service (chunked non-blocking 5k commit)."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import NotFoundError, ValidationAppError
from app.core.text_masking import derive_tx_kind, mask_sensitive_text, normalize_merchant
from app.core.time import now_utc
from app.models.base import new_uuid
from app.models.entities import Category, ImportBatch, Transaction
from app.repositories.account_repository import AccountRepository
from app.repositories.category_repository import CategoryRepository
from app.repositories.import_batch_repository import ImportBatchRepository
from app.repositories.transaction_repository import TransactionRepository
from app.schemas.finance import (
    CsvCommitResponse,
    CsvMappingSchema,
    CsvPreviewResponse,
    CsvPreviewRowSchema,
    CsvRowErrorSchema,
    ParsedSmsItemSchema,
    SmsConfirmRequest,
    SmsConfirmResponse,
    SmsParseResponse,
)
from app.services.categorizer_service import CategorizerService, explanation_to_dict
from app.services.csv_parser import (
    CsvColumnMapping,
    decode_csv_bytes,
    detect_column_mapping,
    parse_csv_rows,
    read_csv_table,
    sanitize_filename,
)
from app.services.dedup_service import (
    DedupCandidate,
    DedupDecision,
    classify_batch_duplicates,
    clean_bank_ref,
)
from app.services.sms_parser import parse_sms_batch
from app.services.transaction_service import to_transaction_response

logger = logging.getLogger(__name__)
CHUNK_SIZE = 500
MAX_PREVIEW_ROWS = 25
MAX_STORED_ERRORS = 100


def _to_parser_mapping(mapping: CsvMappingSchema) -> CsvColumnMapping:
    return CsvColumnMapping(
        date_col=mapping.date_col,
        merchant_col=mapping.merchant_col,
        amount_col=mapping.amount_col,
        debit_col=mapping.debit_col,
        credit_col=mapping.credit_col,
        direction_col=mapping.direction_col,
        bank_ref_col=mapping.bank_ref_col,
        category_col=mapping.category_col,
        note_col=mapping.note_col,
    )


def _to_schema_mapping(mapping: CsvColumnMapping | None) -> CsvMappingSchema | None:
    if mapping is None:
        return None
    return CsvMappingSchema(
        date_col=mapping.date_col,
        merchant_col=mapping.merchant_col,
        amount_col=mapping.amount_col,
        debit_col=mapping.debit_col,
        credit_col=mapping.credit_col,
        direction_col=mapping.direction_col,
        bank_ref_col=mapping.bank_ref_col,
        category_col=mapping.category_col,
        note_col=mapping.note_col,
    )


def _match_category_hint(
    hint: str | None,
    by_slug: dict[str, Category],
    by_name_lower: dict[str, Category],
    other_cat: Category,
) -> tuple[Category, str]:
    if not hint:
        return other_cat, "fallback_other"
    key = hint.strip().lower()
    matched = by_name_lower.get(key) or by_slug.get(key.replace(" & ", "_").replace(" ", "_"))
    if matched is not None:
        return matched, "user_manual"
    return other_cat, "fallback_other"


class ImportService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.txs = TransactionRepository(db)
        self.categories = CategoryRepository(db)
        self.accounts = AccountRepository(db)
        self.batches = ImportBatchRepository(db)

    def _compute_dedup_decisions(self, user_id: str, parsed_rows: list[Any]) -> list[Any]:
        if not parsed_rows:
            return []
        refs = {r.bank_ref for r in parsed_rows if r.bank_ref}
        existing_ref_keys = self.txs.get_existing_bank_ref_keys(user_id, refs)
        min_date = min(r.tx_date for r in parsed_rows)
        max_date = max(r.tx_date for r in parsed_rows)
        existing_counts = self.txs.get_existing_occurrence_counts(
            user_id, min_date=min_date, max_date=max_date
        )
        candidates = [
            DedupCandidate(
                row_index=r.row_number,
                tx_date=r.tx_date,
                amount_paise=r.amount_paise,
                direction=r.direction,
                merchant_normalized=r.merchant_normalized,
                bank_ref=r.bank_ref,
            )
            for r in parsed_rows
        ]
        return classify_batch_duplicates(
            candidates, existing_ref_keys=existing_ref_keys, existing_counts=existing_counts
        )

    def preview_csv(
        self,
        user_id: str,
        *,
        filename: str | None,
        raw_bytes: bytes,
        mapping_override: CsvMappingSchema | None = None,
    ) -> CsvPreviewResponse:
        safe_name = sanitize_filename(filename)
        try:
            text = decode_csv_bytes(raw_bytes)
            headers, rows = read_csv_table(text)
        except ValueError as exc:
            raise ValidationAppError(str(exc), code="CSV_INVALID") from exc

        detected = detect_column_mapping(headers)
        active_mapping = (
            _to_parser_mapping(mapping_override) if mapping_override is not None else detected
        )
        if active_mapping is None:
            return CsvPreviewResponse(
                filename=safe_name,
                headers=headers,
                suggested_mapping=None,
                total_data_rows=len(rows),
                valid_rows_count=0,
                new_rows_count=0,
                suspected_duplicate_count=0,
                exact_duplicate_count=0,
                error_rows_count=0,
                preview_rows=[],
                suspected_duplicates=[],
                errors=[],
            )

        parsed_rows, row_errors = parse_csv_rows(rows, active_mapping)
        decisions = self._compute_dedup_decisions(user_id, parsed_rows)

        preview_items: list[CsvPreviewRowSchema] = []
        suspected: list[CsvPreviewRowSchema] = []
        new_count = 0
        suspected_count = 0
        exact_count = 0

        for parsed, dec in zip(parsed_rows, decisions, strict=True):
            item = CsvPreviewRowSchema(
                row_number=parsed.row_number,
                tx_date=parsed.tx_date.isoformat(),
                amount_paise=parsed.amount_paise,
                direction=parsed.direction,
                merchant_raw=parsed.merchant_raw,
                merchant_normalized=parsed.merchant_normalized,
                bank_ref=parsed.bank_ref,
                category_hint=parsed.category_hint,
                dedup_status=dec.status,
                dedup_reason=dec.reason,
                occurrence_index=dec.occurrence_index,
                default_include=(dec.status == "new"),
            )
            if dec.status == "new":
                new_count += 1
            elif dec.status == "suspected_duplicate":
                suspected_count += 1
                if len(suspected) < 100:
                    suspected.append(item)
            else:
                exact_count += 1
            if len(preview_items) < MAX_PREVIEW_ROWS:
                preview_items.append(item)

        return CsvPreviewResponse(
            filename=safe_name,
            headers=headers,
            suggested_mapping=_to_schema_mapping(active_mapping),
            total_data_rows=len(rows),
            valid_rows_count=len(parsed_rows),
            new_rows_count=new_count,
            suspected_duplicate_count=suspected_count,
            exact_duplicate_count=exact_count,
            error_rows_count=len(row_errors),
            preview_rows=preview_items,
            suspected_duplicates=suspected,
            errors=[
                CsvRowErrorSchema(row_number=e.row_number, field=e.field, message=e.message)
                for e in row_errors[:MAX_STORED_ERRORS]
            ],
        )

    def create_csv_batch(
        self,
        user_id: str,
        *,
        filename: str | None,
        raw_bytes: bytes,
        mapping: CsvMappingSchema,
        account_id: str | None = None,
    ) -> tuple[CsvCommitResponse, list[dict[str, str]], list[Any]]:
        safe_name = sanitize_filename(filename)
        if account_id:
            if self.accounts.get_for_user(user_id, account_id) is None:
                raise NotFoundError("Selected account not found.")
        else:
            default_acct = self.accounts.get_default_for_user(user_id)
            if default_acct is None:
                raise ValidationAppError("Create an account before importing.")
            account_id = default_acct.id

        try:
            text = decode_csv_bytes(raw_bytes)
            _headers, rows = read_csv_table(text)
        except ValueError as exc:
            raise ValidationAppError(str(exc), code="CSV_INVALID") from exc

        parser_mapping = _to_parser_mapping(mapping)
        batch = self.batches.create(
            user_id,
            source_type="csv",
            filename_sanitized=safe_name,
            status="processing",
            total_rows=len(rows),
            column_mapping_json=mapping.model_dump(),
        )
        self.db.commit()
        return (
            CsvCommitResponse(batch_id=batch.id, status="processing", total_rows=len(rows)),
            rows,
            [parser_mapping, account_id],
        )

    def run_csv_import_job(
        self,
        session_factory: sessionmaker[Session],
        *,
        user_id: str,
        batch_id: str,
        account_id: str,
        rows: list[dict[str, str]],
        mapping: CsvColumnMapping,
        include_suspected_rows: set[int],
    ) -> None:
        """Execute chunked bulk insert in background so 5,000 rows never freeze the UI."""
        db = session_factory()
        try:
            batches = ImportBatchRepository(db)
            txs = TransactionRepository(db)
            categories = CategoryRepository(db)

            batch = batches.get_for_user(user_id, batch_id)
            if batch is None:
                return

            parsed_rows, row_errors = parse_csv_rows(rows, mapping)
            refs = {r.bank_ref for r in parsed_rows if r.bank_ref}
            existing_ref_keys = txs.get_existing_bank_ref_keys(user_id, refs)
            if parsed_rows:
                min_date = min(r.tx_date for r in parsed_rows)
                max_date = max(r.tx_date for r in parsed_rows)
                existing_counts = txs.get_existing_occurrence_counts(
                    user_id, min_date=min_date, max_date=max_date
                )
            else:
                existing_counts = {}

            candidates = [
                DedupCandidate(
                    row_index=r.row_number,
                    tx_date=r.tx_date,
                    amount_paise=r.amount_paise,
                    direction=r.direction,
                    merchant_normalized=r.merchant_normalized,
                    bank_ref=r.bank_ref,
                )
                for r in parsed_rows
            ]
            decisions = classify_batch_duplicates(
                candidates, existing_ref_keys=existing_ref_keys, existing_counts=existing_counts
            )

            cats = categories.list_for_user(user_id)
            by_id = {c.id: c for c in cats}
            by_slug = {c.slug: c for c in cats}
            by_name_lower = {c.name.lower(): c for c in cats}
            other_cat = by_slug.get("other")
            if other_cat is None:
                raise RuntimeError("Missing fallback 'other' category.")

            cat_svc = CategorizerService(db)
            cached_rules = cat_svc.rules_repo.list_active_rules(user_id)
            cached_lookups = (by_id, by_slug, other_cat)

            now = now_utc()
            insert_buffer: list[dict[str, Any]] = []
            imported = 0
            skipped_dups = 0
            processed = len(row_errors)

            for parsed, dec in zip(parsed_rows, decisions, strict=True):
                processed += 1
                should_insert = dec.status == "new" or (
                    dec.status == "suspected_duplicate"
                    and parsed.row_number in include_suspected_rows
                )
                if not should_insert:
                    skipped_dups += 1
                    continue

                hint_cat, hint_source = _match_category_hint(
                    parsed.category_hint, by_slug, by_name_lower, other_cat
                )
                if hint_source == "user_manual":
                    cat = hint_cat
                    cat_source = "user_manual"
                    ml_conf: float | None = None
                    conf_band: str | None = None
                    needs_review = False
                    exp_json: dict[str, Any] | None = {
                        "method": "csv_category_hint",
                        "headline": f"Used category '{cat.name}' from the imported CSV column.",
                        "formula": f"CSV category hint -> {cat.slug}",
                        "confidence": "high",
                        "confidence_score": 1.0,
                        "data_sufficiency": "sufficient",
                        "unit": "rule",
                        "total_value": 1.0,
                        "components": [
                            {
                                "label": f"CSV column value ({cat.name})",
                                "value": 1.0,
                                "direction": "positive",
                                "highlight_span": None,
                            }
                        ],
                        "evidence": [],
                        "caveats": ["Change anytime to teach a personal merchant rule."],
                    }
                else:
                    cat, pred = cat_svc.predict(
                        user_id,
                        parsed.merchant_raw,
                        record_rule_hit=True,
                        cached_rules=cached_rules,
                        cached_lookups=cached_lookups,
                    )
                    cat_source = pred.source
                    ml_conf = pred.confidence
                    conf_band = pred.confidence_band
                    needs_review = pred.needs_review
                    exp_json = explanation_to_dict(pred.explanation)

                insert_buffer.append(
                    {
                        "id": new_uuid(),
                        "user_id": user_id,
                        "account_id": account_id,
                        "category_id": cat.id,
                        "import_batch_id": batch_id,
                        "tx_date": parsed.tx_date,
                        "amount_paise": parsed.amount_paise,
                        "direction": parsed.direction,
                        "tx_kind": derive_tx_kind(cat.category_type, parsed.direction),
                        "merchant_raw": parsed.merchant_raw,
                        "merchant_normalized": parsed.merchant_normalized,
                        "note": parsed.note,
                        "bank_ref": parsed.bank_ref,
                        "source": "csv",
                        "categorization_source": cat_source,
                        "ml_confidence": ml_conf,
                        "confidence_band": conf_band,
                        "needs_review": needs_review,
                        "explanation_json": exp_json,
                        "is_one_off": False,
                        "is_anomaly_dismissed": False,
                        "occurrence_index": dec.occurrence_index,
                        "created_at": now,
                        "updated_at": now,
                    }
                )
                imported += 1

                if len(insert_buffer) >= CHUNK_SIZE:
                    txs.bulk_insert_mappings(insert_buffer)
                    batch.processed_rows = processed
                    batch.imported_rows = imported
                    batch.skipped_duplicate_rows = skipped_dups
                    batches.save(batch)
                    db.commit()
                    insert_buffer.clear()

            if insert_buffer:
                txs.bulk_insert_mappings(insert_buffer)
                insert_buffer.clear()

            batch.processed_rows = len(rows)
            batch.imported_rows = imported
            batch.skipped_duplicate_rows = skipped_dups
            batch.error_rows = len(row_errors)
            batch.error_report_json = {
                "errors": [
                    {"row_number": e.row_number, "field": e.field, "message": e.message}
                    for e in row_errors[:MAX_STORED_ERRORS]
                ]
            }
            batches.mark_completed(batch)
            db.commit()
            logger.info(
                "CSV import completed", extra={"event": "csv_import_done", "count": imported}
            )
        except Exception:
            db.rollback()
            logger.exception("CSV import failed", extra={"event": "csv_import_failed"})
            failed = ImportBatchRepository(db).get_for_user(user_id, batch_id)
            if failed is not None:
                failed.status = "failed"
                failed.completed_at = now_utc()
                failed.error_report_json = {
                    "errors": [
                        {"row_number": 0, "field": "file", "message": "Import failed unexpectedly."}
                    ]
                }
                db.add(failed)
                db.commit()
        finally:
            db.close()

    def get_batch(self, user_id: str, batch_id: str) -> ImportBatch:
        batch = self.batches.get_for_user(user_id, batch_id)
        if batch is None:
            raise NotFoundError("Import batch not found.")
        return batch

    def list_batches(self, user_id: str) -> list[ImportBatch]:
        return self.batches.list_for_user(user_id)

    def undo_batch(self, user_id: str, batch_id: str) -> ImportBatch:
        batch = self.batches.get_for_user(user_id, batch_id)
        if batch is None:
            raise NotFoundError("Import batch not found.")
        if batch.status == "undone":
            return batch
        self.txs.soft_delete_by_batch(user_id, batch_id)
        batch.status = "undone"
        self.batches.save(batch)
        self.db.commit()
        return batch

    def parse_sms(self, user_id: str, raw_text: str) -> SmsParseResponse:
        """Parse pasted SMS messages WITHOUT saving anything to the database."""
        parsed_items = parse_sms_batch(raw_text)
        valid_items = [
            p
            for p in parsed_items
            if p.status == "parsed"
            and p.tx_date
            and p.amount_paise
            and p.direction
            and p.merchant_normalized
        ]

        # Run dedup preview against existing user data so user sees duplicates before confirming.
        dec_map: dict[int, DedupDecision] = {}
        if valid_items:
            refs = {p.bank_ref for p in valid_items if p.bank_ref}
            existing_ref_keys = self.txs.get_existing_bank_ref_keys(user_id, refs)
            min_date = min(p.tx_date for p in valid_items if p.tx_date is not None)
            max_date = max(p.tx_date for p in valid_items if p.tx_date is not None)
            existing_counts = self.txs.get_existing_occurrence_counts(
                user_id, min_date=min_date, max_date=max_date
            )
            candidates = [
                DedupCandidate(
                    row_index=p.index,
                    tx_date=p.tx_date,  # type: ignore[arg-type]
                    amount_paise=p.amount_paise,  # type: ignore[arg-type]
                    direction=p.direction,  # type: ignore[arg-type]
                    merchant_normalized=p.merchant_normalized,  # type: ignore[arg-type]
                    bank_ref=p.bank_ref,
                )
                for p in valid_items
            ]
            for dec in classify_batch_duplicates(
                candidates, existing_ref_keys=existing_ref_keys, existing_counts=existing_counts
            ):
                dec_map[dec.row_index] = dec

        out: list[ParsedSmsItemSchema] = []
        parsed_count = 0
        ignored_count = 0
        for p in parsed_items:
            maybe_dec = dec_map.get(p.index)
            if p.status == "parsed":
                parsed_count += 1
            else:
                ignored_count += 1
            out.append(
                ParsedSmsItemSchema(
                    index=p.index,
                    status=p.status,
                    reason=p.reason,
                    masked_text=p.masked_text,
                    redaction_count=p.redaction_count,
                    tx_date=p.tx_date,
                    date_assumed=p.date_assumed,
                    amount_paise=p.amount_paise,
                    direction=p.direction,
                    is_refund=p.is_refund,
                    merchant_raw=p.merchant_raw,
                    merchant_normalized=p.merchant_normalized,
                    bank_ref=p.bank_ref,
                    dedup_status=maybe_dec.status if maybe_dec else None,
                    dedup_reason=maybe_dec.reason if maybe_dec else None,
                    warnings=p.warnings,
                )
            )
        return SmsParseResponse(items=out, parsed_count=parsed_count, ignored_count=ignored_count)

    def confirm_sms(self, user_id: str, payload: SmsConfirmRequest) -> SmsConfirmResponse:
        """Save only the user-confirmed SMS transactions inside a single undoable batch."""
        default_acct = self.accounts.get_default_for_user(user_id)
        if default_acct is None:
            raise ValidationAppError("Create an account before importing.")
        cats = self.categories.list_for_user(user_id)
        by_id = {c.id: c for c in cats}
        other_cat = next((c for c in cats if c.slug == "other"), None)
        if other_cat is None:
            raise NotFoundError("Fallback 'Other' category missing.")

        batch = self.batches.create(
            user_id,
            source_type="sms",
            filename_sanitized="pasted_sms",
            status="processing",
            total_rows=len(payload.items),
        )

        refs = {clean_bank_ref(item.bank_ref) for item in payload.items if item.bank_ref}
        refs_clean = {r for r in refs if r}
        existing_ref_keys = self.txs.get_existing_bank_ref_keys(user_id, refs_clean)
        min_date = min(item.tx_date for item in payload.items)
        max_date = max(item.tx_date for item in payload.items)
        existing_counts = self.txs.get_existing_occurrence_counts(
            user_id, min_date=min_date, max_date=max_date
        )

        candidates = [
            DedupCandidate(
                row_index=idx,
                tx_date=item.tx_date,
                amount_paise=item.amount_paise,
                direction=item.direction,
                merchant_normalized=normalize_merchant(item.merchant_raw),
                bank_ref=clean_bank_ref(item.bank_ref),
            )
            for idx, item in enumerate(payload.items)
        ]
        decisions = classify_batch_duplicates(
            candidates, existing_ref_keys=existing_ref_keys, existing_counts=existing_counts
        )

        created: list[Transaction] = []
        skipped_dups = 0
        for item, dec in zip(payload.items, decisions, strict=True):
            if dec.status == "exact_duplicate" or (
                dec.status == "suspected_duplicate" and not item.confirm_duplicate
            ):
                skipped_dups += 1
                continue
            acct_id = default_acct.id
            if item.account_id:
                acct = self.accounts.get_for_user(user_id, item.account_id)
                if acct is None:
                    raise NotFoundError("Selected account not found.")
                acct_id = acct.id
            cat_svc = CategorizerService(self.db)
            if item.category_id and item.category_id in by_id:
                cat = by_id[item.category_id]
                cat_source = "user_manual"
                ml_conf: float | None = None
                conf_band: str | None = None
                needs_review = False
                exp_json: dict[str, Any] | None = {
                    "method": "user_manual",
                    "headline": f"You selected {cat.name} while confirming this SMS.",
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
                    "caveats": [
                        "Manual choices are never overwritten by automatic categorisation."
                    ],
                }
            else:
                cat, pred = cat_svc.predict(user_id, item.merchant_raw, record_rule_hit=True)
                cat_source = pred.source
                ml_conf = pred.confidence
                conf_band = pred.confidence_band
                needs_review = pred.needs_review
                exp_json = explanation_to_dict(pred.explanation)
            masked_merchant = mask_sensitive_text(item.merchant_raw).masked_text[:240]
            masked_note = mask_sensitive_text(item.note).masked_text[:240] if item.note else None
            tx_kind = (
                "refund"
                if item.is_refund and item.direction == "credit"
                else derive_tx_kind(cat.category_type, item.direction)
            )
            tx = Transaction(
                user_id=user_id,
                account_id=acct_id,
                category_id=cat.id,
                import_batch_id=batch.id,
                tx_date=item.tx_date,
                amount_paise=item.amount_paise,
                direction=item.direction,
                tx_kind=tx_kind,
                merchant_raw=masked_merchant,
                merchant_normalized=normalize_merchant(masked_merchant),
                note=masked_note,
                bank_ref=clean_bank_ref(item.bank_ref),
                source="sms",
                categorization_source=cat_source,
                ml_confidence=ml_conf,
                confidence_band=conf_band,
                needs_review=needs_review,
                explanation_json=exp_json,
                occurrence_index=dec.occurrence_index,
            )
            self.txs.create(tx)
            created.append(tx)

        batch.processed_rows = len(payload.items)
        batch.imported_rows = len(created)
        batch.skipped_duplicate_rows = skipped_dups
        self.batches.mark_completed(batch)
        self.db.commit()

        return SmsConfirmResponse(
            batch_id=batch.id,
            imported_count=len(created),
            skipped_duplicate_count=skipped_dups,
            transactions=[to_transaction_response(tx, by_id, other_cat) for tx in created],
        )
