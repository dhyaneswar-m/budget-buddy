"""Transactions endpoints under /api/v1/transactions."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.repositories.transaction_repository import TransactionFilter
from app.routers.deps import get_current_context, require_csrf
from app.schemas.auth import MessageResponse
from app.schemas.finance import (
    PaginatedTransactionsResponse,
    TransactionCreateRequest,
    TransactionCreateResult,
    TransactionResponse,
    TransactionUpdateRequest,
)
from app.schemas.ml import (
    RecategorizeResponse,
    ReviewGroupItem,
    SuggestCategoryRequest,
    SuggestCategoryResponse,
)
from app.services.auth_service import AuthenticatedContext
from app.services.categorizer_service import CategorizerService
from app.services.transaction_service import TransactionService

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.get("", response_model=PaginatedTransactionsResponse)
def list_transactions(
    q: str | None = Query(default=None, max_length=100),
    category_id: str | None = Query(default=None),
    account_id: str | None = Query(default=None),
    direction: str | None = Query(default=None, pattern=r"^(debit|credit)$"),
    tx_kind: str | None = Query(
        default=None, pattern=r"^(expense|income|transfer|savings|refund)$"
    ),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    needs_review: bool | None = Query(default=None),
    is_one_off: bool | None = Query(default=None),
    min_paise: int | None = Query(default=None, ge=0),
    max_paise: int | None = Query(default=None, ge=0),
    sort: str = Query(
        default="date_desc", pattern=r"^(date_desc|date_asc|amount_desc|amount_asc)$"
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> PaginatedTransactionsResponse:
    filters = TransactionFilter(
        q=q,
        category_id=category_id,
        account_id=account_id,
        direction=direction,
        tx_kind=tx_kind,
        date_from=date_from,
        date_to=date_to,
        needs_review=needs_review,
        is_one_off=is_one_off,
        min_paise=min_paise,
        max_paise=max_paise,
        sort=sort,
    )
    return TransactionService(db).list_transactions(
        ctx.user.id, filters=filters, page=page, page_size=page_size
    )


@router.post("", response_model=TransactionCreateResult, status_code=status.HTTP_201_CREATED)
def create_transaction(
    payload: TransactionCreateRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> TransactionCreateResult:
    return TransactionService(db).create_manual(ctx.user.id, payload)


@router.post("/suggest-category", response_model=SuggestCategoryResponse)
def suggest_category(
    payload: SuggestCategoryRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SuggestCategoryResponse:
    """Real-time category suggestion + exact explanation as user types."""
    del payload.direction  # Reserved for direction-aware rules/models.
    return CategorizerService(db).suggest(ctx.user.id, payload.merchant_raw)


@router.post("/recategorize", response_model=RecategorizeResponse)
def recategorize_transactions(
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> RecategorizeResponse:
    """Categorise existing DB rows while NEVER overwriting user-chosen categories."""
    return CategorizerService(db).recategorize_auto_transactions(ctx.user.id)


@router.get("/review-groups", response_model=list[ReviewGroupItem])
def list_review_groups(
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[ReviewGroupItem]:
    """Return low-confidence rows grouped by merchant so one correction handles all."""
    return CategorizerService(db).list_review_groups(ctx.user.id)


@router.get("/{tx_id}", response_model=TransactionResponse)
def get_transaction(
    tx_id: str,
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    return TransactionService(db).get_transaction(ctx.user.id, tx_id)


@router.patch("/{tx_id}", response_model=TransactionResponse)
def update_transaction(
    tx_id: str,
    payload: TransactionUpdateRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    return TransactionService(db).update_transaction(ctx.user.id, tx_id, payload)


@router.delete("/{tx_id}", response_model=MessageResponse)
def delete_transaction(
    tx_id: str,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> MessageResponse:
    TransactionService(db).soft_delete_transaction(ctx.user.id, tx_id)
    return MessageResponse(message="Transaction deleted. You can undo this action.")


@router.post("/{tx_id}/restore", response_model=TransactionResponse)
def restore_transaction(
    tx_id: str,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> TransactionResponse:
    return TransactionService(db).restore_transaction(ctx.user.id, tx_id)
