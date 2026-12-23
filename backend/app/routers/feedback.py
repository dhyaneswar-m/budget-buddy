"""User correction feedback & personal merchant rule endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.routers.deps import get_current_context, require_csrf
from app.schemas.auth import MessageResponse
from app.schemas.ml import FeedbackCreateRequest, FeedbackResponse, MerchantRuleResponse
from app.services.auth_service import AuthenticatedContext
from app.services.categorizer_service import CategorizerService

router = APIRouter(tags=["feedback"])


@router.post("/feedback", response_model=FeedbackResponse, status_code=status.HTTP_201_CREATED)
def submit_feedback(
    payload: FeedbackCreateRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> FeedbackResponse:
    """Record a user correction and create a strictly per-user merchant rule immediately."""
    return CategorizerService(db).submit_correction(ctx.user.id, payload)


@router.get("/feedback", response_model=list[FeedbackResponse])
def list_feedback(
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[FeedbackResponse]:
    return CategorizerService(db).list_feedback(ctx.user.id)


@router.get("/merchant-rules", response_model=list[MerchantRuleResponse])
def list_merchant_rules(
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[MerchantRuleResponse]:
    return CategorizerService(db).list_rules(ctx.user.id)


@router.delete("/merchant-rules/{rule_id}", response_model=MessageResponse)
def delete_merchant_rule(
    rule_id: str,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> MessageResponse:
    CategorizerService(db).delete_rule(ctx.user.id, rule_id)
    return MessageResponse(message="Merchant rule removed.")
