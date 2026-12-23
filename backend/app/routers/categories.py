"""Categories endpoints under /api/v1/categories."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.routers.deps import get_current_context, require_csrf
from app.schemas.auth import MessageResponse
from app.schemas.finance import CategoryCreateRequest, CategoryResponse, CategoryUpdateRequest
from app.services.account_service import CategoryService
from app.services.auth_service import AuthenticatedContext

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("", response_model=list[CategoryResponse])
def list_categories(
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[CategoryResponse]:
    rows = CategoryService(db).list_categories(ctx.user.id)
    return [CategoryResponse.model_validate(row) for row in rows]


@router.post("", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreateRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> CategoryResponse:
    row = CategoryService(db).create_category(ctx.user.id, payload)
    return CategoryResponse.model_validate(row)


@router.patch("/{category_id}", response_model=CategoryResponse)
def update_category(
    category_id: str,
    payload: CategoryUpdateRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> CategoryResponse:
    row = CategoryService(db).update_category(ctx.user.id, category_id, payload)
    return CategoryResponse.model_validate(row)


@router.delete("/{category_id}", response_model=MessageResponse)
def delete_category(
    category_id: str,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> MessageResponse:
    CategoryService(db).delete_category(ctx.user.id, category_id)
    return MessageResponse(message="Category deleted; existing transactions moved to Other.")
