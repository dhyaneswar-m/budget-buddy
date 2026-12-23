"""Repositories for budgets and goals (every query strictly scoped to `user_id`)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Budget, Goal


class BudgetRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_for_user(self, user_id: str) -> list[Budget]:
        stmt = select(Budget).where(Budget.user_id == user_id)
        return list(self.db.scalars(stmt).all())

    def get_for_user(self, user_id: str, budget_id: str) -> Budget | None:
        stmt = select(Budget).where(Budget.user_id == user_id, Budget.id == budget_id)
        return self.db.scalar(stmt)

    def upsert(
        self,
        user_id: str,
        *,
        category_id: str,
        period_month: str,
        limit_paise: int,
    ) -> Budget:
        stmt = select(Budget).where(
            Budget.user_id == user_id,
            Budget.category_id == category_id,
            Budget.period_month == period_month,
        )
        existing = self.db.scalar(stmt)
        if existing is not None:
            existing.limit_paise = limit_paise
            # Reset dismissed flags when the user updates the limit.
            existing.alert_80_dismissed = False
            existing.alert_100_dismissed = False
            self.db.add(existing)
            self.db.flush()
            return existing

        row = Budget(
            user_id=user_id,
            category_id=category_id,
            period_month=period_month,
            limit_paise=limit_paise,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def save(self, row: Budget) -> Budget:
        self.db.add(row)
        self.db.flush()
        return row


class GoalRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_for_user(self, user_id: str) -> list[Goal]:
        stmt = (
            select(Goal)
            .where(Goal.user_id == user_id)
            .order_by(Goal.priority.asc(), Goal.created_at.asc())
        )
        return list(self.db.scalars(stmt).all())

    def get_for_user(self, user_id: str, goal_id: str) -> Goal | None:
        stmt = select(Goal).where(Goal.user_id == user_id, Goal.id == goal_id)
        return self.db.scalar(stmt)

    def create(self, goal: Goal) -> Goal:
        self.db.add(goal)
        self.db.flush()
        return goal

    def save(self, goal: Goal) -> Goal:
        self.db.add(goal)
        self.db.flush()
        return goal

    def delete(self, goal: Goal) -> None:
        self.db.delete(goal)
        self.db.flush()
