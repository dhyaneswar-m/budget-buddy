"""Phase 5 routers: recurring payments, forecast, anomalies, insights, and what-if."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.routers.deps import get_current_context, require_csrf
from app.schemas.auth import MessageResponse
from app.schemas.phase5 import (
    AnomaliesListResponse,
    ForecastResponse,
    InsightsOverviewResponse,
    RecurringListResponse,
    RecurringPaymentResponse,
    RecurringStatusUpdateRequest,
    SimulateRequest,
    SimulateResponse,
)
from app.services.anomaly_service import AnomalyService
from app.services.auth_service import AuthenticatedContext
from app.services.budget_service import resolve_user_cycle
from app.services.forecast_service import ForecastService
from app.services.insight_service import InsightService
from app.services.recurring_service import RecurringService

recurring_router = APIRouter(prefix="/recurring", tags=["recurring"])
forecast_router = APIRouter(tags=["forecast"])
anomalies_router = APIRouter(prefix="/anomalies", tags=["anomalies"])
insights_router = APIRouter(prefix="/insights", tags=["insights"])


@recurring_router.get("", response_model=RecurringListResponse)
def list_recurring(
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> RecurringListResponse:
    cycle = resolve_user_cycle(ctx.user)
    return RecurringService(db).list_overview(ctx.user, cycle=cycle)


@recurring_router.post("/detect", response_model=RecurringListResponse)
def detect_recurring(
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> RecurringListResponse:
    svc = RecurringService(db)
    added = svc.detect_and_upsert(ctx.user.id)
    cycle = resolve_user_cycle(ctx.user)
    return svc.list_overview(ctx.user, cycle=cycle, newly_detected_count=added)


@recurring_router.patch("/{rec_id}", response_model=RecurringPaymentResponse)
def update_recurring_status(
    rec_id: str,
    payload: RecurringStatusUpdateRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> RecurringPaymentResponse:
    cycle = resolve_user_cycle(ctx.user)
    return RecurringService(db).update_status(ctx.user, rec_id, payload.status, cycle=cycle)


@forecast_router.get("/forecast", response_model=ForecastResponse)
def get_forecast(
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> ForecastResponse:
    return ForecastService(db).get_forecast(ctx.user)


@forecast_router.post("/simulate", response_model=SimulateResponse)
def simulate_what_if(
    payload: SimulateRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> SimulateResponse:
    return ForecastService(db).simulate(ctx.user, payload)


@anomalies_router.get("", response_model=AnomaliesListResponse)
def list_anomalies(
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> AnomaliesListResponse:
    return AnomalyService(db).detect_for_user(ctx.user)


@anomalies_router.post("/{tx_id}/dismiss", response_model=MessageResponse)
def dismiss_anomaly(
    tx_id: str,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> MessageResponse:
    AnomalyService(db).dismiss_anomaly(ctx.user.id, tx_id)
    return MessageResponse(message="Marked as expected.")


@insights_router.get("", response_model=InsightsOverviewResponse)
def list_insights(
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> InsightsOverviewResponse:
    return InsightService(db).refresh_and_list(ctx.user)


@insights_router.post("/{insight_id}/dismiss", response_model=MessageResponse)
def dismiss_insight(
    insight_id: str,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> MessageResponse:
    InsightService(db).dismiss_insight(ctx.user.id, insight_id)
    return MessageResponse(message="Insight dismissed.")
