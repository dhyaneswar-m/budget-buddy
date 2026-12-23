"""Account & Category management services + onboarding."""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.models.entities import Account, Budget, Category, User
from app.repositories.account_repository import AccountRepository
from app.repositories.category_repository import CategoryRepository
from app.repositories.user_repository import UserRepository
from app.schemas.finance import (
    AccountCreateRequest,
    AccountUpdateRequest,
    CategoryCreateRequest,
    CategoryUpdateRequest,
    OnboardingRequest,
)


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return slug[:44] or "custom_category"


class AccountService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = AccountRepository(db)

    def list_accounts(self, user_id: str) -> list[Account]:
        return self.repo.list_for_user(user_id)

    def create_account(self, user_id: str, payload: AccountCreateRequest) -> Account:
        if self.repo.get_by_name(user_id, payload.name) is not None:
            raise ConflictError("An account with this name already exists.", "ACCOUNT_EXISTS")
        acct = self.repo.create(
            user_id,
            name=payload.name,
            account_type=payload.account_type,
            is_own_transfer_target=payload.is_own_transfer_target,
            opening_balance_paise=payload.opening_balance_paise,
            is_default=False,
        )
        self.db.commit()
        return acct

    def update_account(
        self, user_id: str, account_id: str, payload: AccountUpdateRequest
    ) -> Account:
        acct = self.repo.get_for_user(user_id, account_id)
        if acct is None:
            raise NotFoundError("Account not found.")
        updates = payload.model_dump(exclude_unset=True)
        if (
            "name" in updates
            and updates["name"] != acct.name
            and self.repo.get_by_name(user_id, updates["name"]) is not None
        ):
            raise ConflictError("An account with this name already exists.", "ACCOUNT_EXISTS")
        for key, value in updates.items():
            setattr(acct, key, value)
        self.repo.save(acct)
        self.db.commit()
        return acct

    def delete_account(self, user_id: str, account_id: str) -> None:
        acct = self.repo.get_for_user(user_id, account_id)
        if acct is None:
            raise NotFoundError("Account not found.")
        if acct.is_default:
            raise ValidationAppError("Your default account cannot be deleted.", "DEFAULT_ACCOUNT")
        try:
            self.repo.delete(acct)
            self.db.commit()
        except Exception as exc:
            self.db.rollback()
            raise ConflictError(
                "Cannot delete an account that still has transactions.", "ACCOUNT_IN_USE"
            ) from exc


class CategoryService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = CategoryRepository(db)

    def list_categories(self, user_id: str) -> list[Category]:
        return self.repo.list_for_user(user_id)

    def create_category(self, user_id: str, payload: CategoryCreateRequest) -> Category:
        base_slug = _slugify(payload.name)
        slug = base_slug
        counter = 2
        while self.repo.get_by_slug(user_id, slug) is not None:
            slug = f"{base_slug}_{counter}"
            counter += 1
        cat = self.repo.create(
            user_id,
            slug=slug,
            name=payload.name,
            category_type=payload.category_type,
            color_hex=payload.color_hex.upper(),
            icon_name=payload.icon_name,
        )
        self.db.commit()
        return cat

    def update_category(
        self, user_id: str, category_id: str, payload: CategoryUpdateRequest
    ) -> Category:
        cat = self.repo.get_for_user(user_id, category_id)
        if cat is None:
            raise NotFoundError("Category not found.")
        updates = payload.model_dump(exclude_unset=True)
        if "color_hex" in updates and updates["color_hex"] is not None:
            updates["color_hex"] = updates["color_hex"].upper()
        for key, value in updates.items():
            setattr(cat, key, value)
        self.repo.save(cat)
        self.db.commit()
        return cat

    def delete_category(self, user_id: str, category_id: str) -> None:
        cat = self.repo.get_for_user(user_id, category_id)
        if cat is None:
            raise NotFoundError("Category not found.")
        if cat.is_system:
            raise ValidationAppError("System categories cannot be deleted.", "SYSTEM_CATEGORY")
        fallback = self.repo.get_by_slug(user_id, "other")
        if fallback is None:
            raise NotFoundError("Fallback 'Other' category missing.")
        self.repo.reassign_transactions_and_delete(user_id, cat, fallback.id)
        self.db.commit()


class OnboardingService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.users = UserRepository(db)
        self.categories = CategoryRepository(db)

    def complete(self, user: User, payload: OnboardingRequest) -> User:
        user.monthly_income_paise = payload.monthly_income_paise
        user.income_day = payload.income_day
        user.budget_cycle_mode = payload.budget_cycle_mode
        user.monthly_savings_target_paise = payload.monthly_savings_target_paise
        user.monthly_total_budget_paise = payload.monthly_total_budget_paise
        user.onboarding_completed = True
        self.users.update(user)

        for item in payload.category_budgets:
            cat = self.categories.get_for_user(user.id, item.category_id)
            if cat is None:
                raise ValidationAppError("Selected budget category does not exist.")
            existing = (
                self.db.query(Budget)
                .filter(
                    Budget.user_id == user.id,
                    Budget.category_id == cat.id,
                    Budget.period_month == "default",
                )
                .one_or_none()
            )
            if existing is None:
                self.db.add(
                    Budget(
                        user_id=user.id,
                        category_id=cat.id,
                        period_month="default",
                        limit_paise=item.limit_paise,
                    )
                )
            else:
                existing.limit_paise = item.limit_paise
                self.db.add(existing)

        self.db.commit()
        self.db.refresh(user)
        return user
