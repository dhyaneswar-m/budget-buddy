"""CSV & SMS import endpoints under /api/v1/import."""

from __future__ import annotations

import json

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Request, UploadFile, status
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import ValidationAppError
from app.db import get_db, get_session_factory
from app.routers.deps import get_current_context, require_csrf
from app.routers.limiter import limiter
from app.schemas.finance import (
    CsvCommitResponse,
    CsvMappingSchema,
    CsvPreviewResponse,
    ImportBatchResponse,
    SmsConfirmRequest,
    SmsConfirmResponse,
    SmsParseRequest,
    SmsParseResponse,
)
from app.services.auth_service import AuthenticatedContext
from app.services.csv_parser import MAX_CSV_BYTES
from app.services.import_service import ImportService

router = APIRouter(prefix="/import", tags=["import"])


def _validate_csv_upload(file: UploadFile) -> None:
    name = (file.filename or "").lower()
    if name and not name.endswith((".csv", ".txt")):
        raise ValidationAppError("Please upload a .csv file.", code="UNSUPPORTED_FILE_TYPE")


async def _read_bounded(file: UploadFile) -> bytes:
    data = await file.read(MAX_CSV_BYTES + 1)
    if len(data) > MAX_CSV_BYTES:
        raise ValidationAppError("CSV file exceeds the 5 MB size limit.", code="FILE_TOO_LARGE")
    return data


@router.post("/csv/preview", response_model=CsvPreviewResponse)
@limiter.limit("20/minute")
async def preview_csv(
    request: Request,
    file: UploadFile = File(...),
    mapping_json: str | None = Form(default=None),
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> CsvPreviewResponse:
    del request
    _validate_csv_upload(file)
    raw_bytes = await _read_bounded(file)

    mapping_override: CsvMappingSchema | None = None
    if mapping_json:
        try:
            mapping_override = CsvMappingSchema.model_validate(json.loads(mapping_json))
        except Exception as exc:
            raise ValidationAppError(
                "Invalid column mapping JSON.", code="INVALID_MAPPING"
            ) from exc

    return ImportService(db).preview_csv(
        ctx.user.id,
        filename=file.filename,
        raw_bytes=raw_bytes,
        mapping_override=mapping_override,
    )


@router.post("/csv/commit", response_model=CsvCommitResponse, status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("20/minute")
async def commit_csv(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    mapping_json: str = Form(...),
    account_id: str | None = Form(default=None),
    include_suspected_json: str = Form(default="[]"),
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> CsvCommitResponse:
    del request
    _validate_csv_upload(file)
    raw_bytes = await _read_bounded(file)

    try:
        mapping = CsvMappingSchema.model_validate(json.loads(mapping_json))
    except Exception as exc:
        raise ValidationAppError("Invalid column mapping JSON.", code="INVALID_MAPPING") from exc

    try:
        raw_included = json.loads(include_suspected_json)
        include_suspected = (
            {int(n) for n in raw_included} if isinstance(raw_included, list) else set()
        )
    except Exception as exc:
        raise ValidationAppError(
            "Invalid duplicate override list.", code="INVALID_OVERRIDES"
        ) from exc

    service = ImportService(db)
    response, rows, extras = service.create_csv_batch(
        ctx.user.id,
        filename=file.filename,
        raw_bytes=raw_bytes,
        mapping=mapping,
        account_id=account_id,
    )
    parser_mapping, resolved_account_id = extras[0], str(extras[1])

    background_tasks.add_task(
        service.run_csv_import_job,
        session_factory,
        user_id=ctx.user.id,
        batch_id=response.batch_id,
        account_id=resolved_account_id,
        rows=rows,
        mapping=parser_mapping,
        include_suspected_rows=include_suspected,
    )
    return response


@router.get("/batches", response_model=list[ImportBatchResponse])
def list_batches(
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[ImportBatchResponse]:
    rows = ImportService(db).list_batches(ctx.user.id)
    return [ImportBatchResponse.model_validate(row) for row in rows]


@router.get("/batches/{batch_id}", response_model=ImportBatchResponse)
def get_batch(
    batch_id: str,
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> ImportBatchResponse:
    row = ImportService(db).get_batch(ctx.user.id, batch_id)
    return ImportBatchResponse.model_validate(row)


@router.post("/batches/{batch_id}/undo", response_model=ImportBatchResponse)
def undo_batch(
    batch_id: str,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> ImportBatchResponse:
    row = ImportService(db).undo_batch(ctx.user.id, batch_id)
    return ImportBatchResponse.model_validate(row)


@router.post("/sms/parse", response_model=SmsParseResponse)
@limiter.limit("30/minute")
def parse_sms(
    request: Request,
    payload: SmsParseRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SmsParseResponse:
    """Parse pasted bank/UPI SMS text with PII masking; NEVER saves to database."""
    del request
    return ImportService(db).parse_sms(ctx.user.id, payload.raw_text)


@router.post("/sms/confirm", response_model=SmsConfirmResponse, status_code=status.HTTP_201_CREATED)
def confirm_sms(
    payload: SmsConfirmRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SmsConfirmResponse:
    return ImportService(db).confirm_sms(ctx.user.id, payload)
