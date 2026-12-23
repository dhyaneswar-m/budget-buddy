"""User repository — database access only, zero HTTP or business logic."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.core.categories_seed import SYSTEM_CATEGORIES
from app.models.entities import Account, Category, User


class UserRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, user_id: str) -> User | None:
        return self.db.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email.strip().lower())
        return self.db.scalar(stmt)

    def create(
        self,
        *,
        email: str,
        password_hash: str,
        display_name: str,
        is_demo: bool = False,
    ) -> User:
        user = User(
            email=email.strip().lower(),
            password_hash=password_hash,
            display_name=display_name.strip(),
            is_demo=is_demo,
        )
        self.db.add(user)
        self.db.flush()  # Populate user.id before seeding child records.

        # Seed default account and the 15 system categories scoped strictly to this user.
        self.db.add(
            Account(
                user_id=user.id,
                name="Primary Bank (UPI)",
                account_type="upi",
                is_own_transfer_target=True,
                is_default=True,
            )
        )
        for seed in SYSTEM_CATEGORIES:
            self.db.add(
                Category(
                    user_id=user.id,
                    slug=seed.slug,
                    name=seed.name,
                    category_type=seed.category_type,
                    color_hex=seed.color_hex,
                    icon_name=seed.icon_name,
                    is_system=True,
                    sort_order=seed.sort_order,
                )
            )
        self.db.flush()
        return user

    def update(self, user: User) -> User:
        self.db.add(user)
        self.db.flush()
        return user

    def delete_user(self, user_id: str) -> None:
        # ON DELETE CASCADE removes sessions, accounts, categories, transactions, etc.
        stmt = delete(User).where(User.id == user_id)
        self.db.execute(stmt)
        self.db.flush()

    def purge_expired_demo_users(self, cutoff_utc: datetime) -> int:
        """Delete isolated demo accounts created before `cutoff_utc` (Decision #4)."""
        stmt = delete(User).where(User.is_demo.is_(True), User.created_at < cutoff_utc)
        result = self.db.execute(stmt)
        self.db.flush()
        return int(result.rowcount or 0) if isinstance(result, CursorResult) else 0

    def count_categories_for_user(self, user_id: str) -> int:
        stmt = select(func.count(Category.id)).where(Category.user_id == user_id)
        return int(self.db.scalar(stmt) or 0)
