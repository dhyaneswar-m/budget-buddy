"""Category repository — every query strictly scoped to `user_id`."""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.entities import Category, Transaction


class CategoryRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_for_user(self, user_id: str) -> list[Category]:
        stmt = (
            select(Category)
            .where(Category.user_id == user_id)
            .order_by(Category.sort_order.asc(), Category.name.asc())
        )
        return list(self.db.scalars(stmt).all())

    def get_for_user(self, user_id: str, category_id: str) -> Category | None:
        stmt = select(Category).where(Category.user_id == user_id, Category.id == category_id)
        return self.db.scalar(stmt)

    def get_by_slug(self, user_id: str, slug: str) -> Category | None:
        stmt = select(Category).where(Category.user_id == user_id, Category.slug == slug)
        return self.db.scalar(stmt)

    def create(
        self,
        user_id: str,
        *,
        slug: str,
        name: str,
        category_type: str,
        color_hex: str,
        icon_name: str,
        sort_order: int = 200,
    ) -> Category:
        cat = Category(
            user_id=user_id,
            slug=slug,
            name=name.strip(),
            category_type=category_type,
            color_hex=color_hex,
            icon_name=icon_name,
            is_system=False,
            sort_order=sort_order,
        )
        self.db.add(cat)
        self.db.flush()
        return cat

    def save(self, category: Category) -> Category:
        self.db.add(category)
        self.db.flush()
        return category

    def reassign_transactions_and_delete(
        self, user_id: str, category: Category, fallback_id: str
    ) -> None:
        """Move any transactions using `category` to `Other` before deleting it."""
        self.db.execute(
            update(Transaction)
            .where(Transaction.user_id == user_id, Transaction.category_id == category.id)
            .values(category_id=fallback_id)
        )
        self.db.delete(category)
        self.db.flush()
