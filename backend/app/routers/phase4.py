"""Phase 4 routers: dashboard, budgets, goals, and isolated demo provisioning."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.routers.auth import _set_session_cookie, _to_session_response
from app.routers.deps import get_current_context, require_csrf
from app.routers.limiter import get_auth_rate_limit, limiter
from app.schemas.auth import AuthSessionResponse, MessageResponse
from app.schemas.phase4 import (
    BudgetsOverviewResponse,
    BudgetsUpsertRequest,
    DashboardResponse,
    DismissAlertRequest,
    GoalCreateRequest,
    GoalResponse,
    GoalsSummaryResponse,
    GoalUpdateRequest,
)
from app.services.auth_service import AuthenticatedContext
from app.services.budget_service import BudgetService, GoalService
from app.services.dashboard_service import DashboardService
from app.services.demo_service import DemoService

dashboard_router = APIRouter(tags=["dashboard"])
budgets_router = APIRouter(prefix="/budgets", tags=["budgets"])
goals_router = APIRouter(prefix="/goals", tags=["goals"])
demo_router = APIRouter(tags=["demo"])


@dashboard_router.get("/dashboard", response_model=DashboardResponse)
def get_dashboard(
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> DashboardResponse:
    return DashboardService(db).build_dashboard(ctx.user)


@budgets_router.get("", response_model=BudgetsOverviewResponse)
def get_budgets(
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> BudgetsOverviewResponse:
    return BudgetService(db).get_overview(ctx.user)


@budgets_router.put("", response_model=BudgetsOverviewResponse)
def upsert_budgets(
    payload: BudgetsUpsertRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> BudgetsOverviewResponse:
    return BudgetService(db).upsert_budgets(ctx.user, payload)


@budgets_router.post("/{budget_id}/dismiss-alert", response_model=MessageResponse)
def dismiss_budget_alert(
    budget_id: str,
    payload: DismissAlertRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> MessageResponse:
    BudgetService(db).dismiss_alert(ctx.user.id, budget_id, payload.level)
    return MessageResponse(message="Alert dismissed.")


@goals_router.get("", response_model=GoalsSummaryResponse)
def list_goals(
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> GoalsSummaryResponse:
    return GoalService(db).get_summary(ctx.user)


@goals_router.post("", response_model=GoalResponse, status_code=status.HTTP_201_CREATED)
def create_goal(
    payload: GoalCreateRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> GoalResponse:
    return GoalService(db).create_goal(ctx.user.id, payload)


@goals_router.patch("/{goal_id}", response_model=GoalResponse)
def update_goal(
    goal_id: str,
    payload: GoalUpdateRequest,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> GoalResponse:
    return GoalService(db).update_goal(ctx.user.id, goal_id, payload)


@goals_router.delete("/{goal_id}", response_model=MessageResponse)
def delete_goal(
    goal_id: str,
    ctx: AuthenticatedContext = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> MessageResponse:
    GoalService(db).delete_goal(ctx.user.id, goal_id)
    return MessageResponse(message="Goal deleted.")


@demo_router.post("/demo", response_model=AuthSessionResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit(get_auth_rate_limit)
def create_demo_account(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    ctx = DemoService(db, settings).create_demo_session(
        user_agent_hint=request.headers.get("user-agent")
    )
    assert ctx.raw_cookie_token is not None
    _set_session_cookie(response, settings, ctx.raw_cookie_token)
    return _to_session_response(ctx)
