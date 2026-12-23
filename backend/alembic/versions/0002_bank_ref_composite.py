"""Widen ux_tx_user_bank_ref to (user_id, bank_ref, direction, amount_paise).

Why? A debit and its refund/reversal (or partial refund) frequently share the
exact same UTR/RRN. Matching on bank_ref alone blocked genuine refunds.

Revision ID: 0002_bank_ref_composite
Revises: b55a91ec6270
Create Date: 2026-12-23 13:38:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_bank_ref_composite"
down_revision: str | None = "b55a91ec6270"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("transactions", schema=None) as batch_op:
        batch_op.drop_index(
            "ux_tx_user_bank_ref",
            sqlite_where=sa.text("bank_ref IS NOT NULL AND deleted_at IS NULL"),
            postgresql_where=sa.text("bank_ref IS NOT NULL AND deleted_at IS NULL"),
        )
        batch_op.create_index(
            "ux_tx_user_bank_ref",
            ["user_id", "bank_ref", "direction", "amount_paise"],
            unique=True,
            sqlite_where=sa.text("bank_ref IS NOT NULL AND deleted_at IS NULL"),
            postgresql_where=sa.text("bank_ref IS NOT NULL AND deleted_at IS NULL"),
        )


def downgrade() -> None:
    with op.batch_alter_table("transactions", schema=None) as batch_op:
        batch_op.drop_index(
            "ux_tx_user_bank_ref",
            sqlite_where=sa.text("bank_ref IS NOT NULL AND deleted_at IS NULL"),
            postgresql_where=sa.text("bank_ref IS NOT NULL AND deleted_at IS NULL"),
        )
        batch_op.create_index(
            "ux_tx_user_bank_ref",
            ["user_id", "bank_ref"],
            unique=True,
            sqlite_where=sa.text("bank_ref IS NOT NULL AND deleted_at IS NULL"),
            postgresql_where=sa.text("bank_ref IS NOT NULL AND deleted_at IS NULL"),
        )
