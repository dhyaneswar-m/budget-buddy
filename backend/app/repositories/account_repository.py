"""Account repository — every query strictly scoped to `user_id`."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Account


class AccountRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_for_user(self, user_id: str) -> list[Account]:
        stmt = (
            select(Account)
            .where(Account.user_id == user_id)
            .order_by(Account.is_default.desc(), Account.name.asc())
        )
        return list(self.db.scalars(stmt).all())

    def get_for_user(self, user_id: str, account_id: str) -> Account | None:
        stmt = select(Account).where(Account.user_id == user_id, Account.id == account_id)
        return self.db.scalar(stmt)

    def get_default_for_user(self, user_id: str) -> Account | None:
        stmt = (
            select(Account)
            .where(Account.user_id == user_id)
            .order_by(Account.is_default.desc(), Account.created_at.asc())
        )
        return self.db.scalar(stmt)

    def get_by_name(self, user_id: str, name: str) -> Account | None:
        stmt = select(Account).where(Account.user_id == user_id, Account.name == name.strip())
        return self.db.scalar(stmt)

    def create(
        self,
        user_id: str,
        *,
        name: str,
        account_type: str,
        is_own_transfer_target: bool = True,
        opening_balance_paise: int = 0,
        is_default: bool = False,
    ) -> Account:
        acct = Account(
            user_id=user_id,
            name=name.strip(),
            account_type=account_type,
            is_own_transfer_target=is_own_transfer_target,
            opening_balance_paise=opening_balance_paise,
            is_default=is_default,
        )
        self.db.add(acct)
        self.db.flush()
        return acct

    def save(self, account: Account) -> Account:
        self.db.add(account)
        self.db.flush()
        return account

    def delete(self, account: Account) -> None:
        self.db.delete(account)
        self.db.flush()
