"""Accounts endpoints under /api/v1/accounts."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.routers.deps import get_current_context, require_csrf
from app.schemas.auth import MessageResponse
from app.schemas.finance import AccountCreateRequest, AccountResponse, AccountUpdateRequest
from app.services.account_service import AccountService
from app.services.auth_service import AuthenticatedContext

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.get("", response_model=list[AccountResponse])
def list_accounts(
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[AccountResponse]:
    rows = AccountService(db).list_accounts(ctx.user.id)
    return [AccountResponse.model_validate(row) for row in rows]


@router.post("", response_model=AccountResponse, status_code=status.HTTP_201_CREATED)
def create_account(
    payload: AccountCreateRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> AccountResponse:
    row = AccountService(db).create_account(ctx.user.id, payload)
    return AccountResponse.model_validate(row)


@router.patch("/{account_id}", response_model=AccountResponse)
def update_account(
    account_id: str,
    payload: AccountUpdateRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> AccountResponse:
    row = AccountService(db).update_account(ctx.user.id, account_id, payload)
    return AccountResponse.model_validate(row)


@router.delete("/{account_id}", response_model=MessageResponse)
def delete_account(
    account_id: str,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> MessageResponse:
    AccountService(db).delete_account(ctx.user.id, account_id)
    return MessageResponse(message="Account deleted.")
