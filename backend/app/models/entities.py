"""Portable SQLAlchemy 2.x ORM models for Budget Buddy (12 tables).

Money rule: EVERY monetary column ends in `_paise` and uses `BigInteger`
(64-bit signed in both SQLite and PostgreSQL — PG `Integer` would overflow
at ₹2.14 crore).

Privacy/scoping rule: EVERY user-owned table has a non-null `user_id` FK with
`ON DELETE CASCADE` so account deletion permanently purges all user rows in one
atomic database operation.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import now_utc
from app.models.base import Base, PortableJSON, TimestampMixin, new_uuid


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("income_day >= 1 AND income_day <= 31", name="ck_users_income_day"),
        CheckConstraint(
            "budget_cycle_mode IN ('calendar', 'income_day')",
            name="ck_users_budget_cycle_mode",
        ),
        CheckConstraint(
            "monthly_income_paise IS NULL OR monthly_income_paise >= 0",
            name="ck_users_income_non_negative",
        ),
        CheckConstraint(
            "monthly_savings_target_paise >= 0",
            name="ck_users_savings_non_negative",
        ),
        CheckConstraint(
            "monthly_total_budget_paise IS NULL OR monthly_total_budget_paise >= 0",
            name="ck_users_budget_non_negative",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    onboarding_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    monthly_income_paise: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    income_day: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)
    # Decision #1: default to calendar month; income_day cycle is optional.
    budget_cycle_mode: Mapped[str] = mapped_column(String(16), default="calendar", nullable=False)
    monthly_savings_target_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    monthly_total_budget_paise: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    timezone: Mapped[str] = mapped_column(String(40), default="Asia/Kolkata", nullable=False)


class UserSession(Base):
    """Server-side opaque session store (supports instant logout & purge)."""

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    csrf_token: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    user_agent_hint: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_accounts_user_name"),
        CheckConstraint(
            "account_type IN ('bank', 'upi', 'cash', 'savings', 'credit_card')",
            name="ck_accounts_type",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    account_type: Mapped[str] = mapped_column(String(20), default="bank", nullable=False)
    is_own_transfer_target: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    opening_balance_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("user_id", "slug", name="uq_categories_user_slug"),
        CheckConstraint(
            "category_type IN ('expense', 'income', 'transfer', 'savings')",
            name="ck_categories_type",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slug: Mapped[str] = mapped_column(String(48), nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    category_type: Mapped[str] = mapped_column(String(16), nullable=False)
    color_hex: Mapped[str] = mapped_column(String(7), nullable=False)
    icon_name: Mapped[str] = mapped_column(String(32), default="tag", nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=100, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class ImportBatch(Base):
    """Tracks CSV/SMS/demo batch imports, progress for 5k rows, and batch undo."""

    __tablename__ = "import_batches"
    __table_args__ = (
        CheckConstraint("source_type IN ('csv', 'sms', 'demo')", name="ck_import_source_type"),
        CheckConstraint(
            "status IN ('preview', 'processing', 'completed', 'failed', 'undone')",
            name="ck_import_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)
    filename_sanitized: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="preview", nullable=False)
    total_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    imported_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    skipped_duplicate_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    column_mapping_json: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)
    error_report_json: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RecurringPayment(TimestampMixin, Base):
    __tablename__ = "recurring_payments"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "merchant_normalized", "cadence", name="uq_recurring_user_merchant_cadence"
        ),
        CheckConstraint("expected_amount_paise > 0", name="ck_recurring_amount_positive"),
        CheckConstraint(
            "cadence IN ('weekly', 'biweekly', 'monthly', 'quarterly', 'yearly')",
            name="ck_recurring_cadence",
        ),
        CheckConstraint(
            "status IN ('suggested', 'confirmed', 'rejected')",
            name="ck_recurring_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )
    merchant_display: Mapped[str] = mapped_column(String(120), nullable=False)
    merchant_normalized: Mapped[str] = mapped_column(String(120), nullable=False)
    expected_amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    amount_tolerance_pct: Mapped[float] = mapped_column(Float, default=0.10, nullable=False)
    cadence: Mapped[str] = mapped_column(String(16), nullable=False)
    interval_days: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    last_paid_date: Mapped[date] = mapped_column(Date, nullable=False)
    next_expected_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    annual_cost_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="suggested", nullable=False)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False)


class Transaction(TimestampMixin, Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="ck_tx_amount_positive"),
        CheckConstraint("direction IN ('debit', 'credit')", name="ck_tx_direction"),
        CheckConstraint(
            "tx_kind IN ('expense', 'income', 'transfer', 'savings', 'refund')",
            name="ck_tx_kind",
        ),
        CheckConstraint("source IN ('manual', 'csv', 'sms', 'demo')", name="ck_tx_source"),
        CheckConstraint(
            "categorization_source IN ('user_manual', 'user_rule', 'keyword_rule', "
            "'ml_model', 'fallback_other')",
            name="ck_tx_cat_source",
        ),
        CheckConstraint(
            "confidence_band IS NULL OR confidence_band IN ('high', 'medium', 'low')",
            name="ck_tx_confidence_band",
        ),
        Index("ix_tx_user_date", "user_id", "tx_date", "id"),
        Index("ix_tx_user_cat_date", "user_id", "category_id", "tx_date"),
        Index(
            "ix_tx_user_dedup",
            "user_id",
            "tx_date",
            "amount_paise",
            "direction",
            "merchant_normalized",
        ),
        Index("ix_tx_user_review", "user_id", "needs_review"),
        Index("ix_tx_user_batch", "user_id", "import_batch_id"),
        # Partial unique index: exact dedup matches (user, bank_ref, direction, amount_paise)
        # so a debit and its refund/reversal sharing the same UTR/RRN are BOTH allowed.
        Index(
            "ux_tx_user_bank_ref",
            "user_id",
            "bank_ref",
            "direction",
            "amount_paise",
            unique=True,
            sqlite_where=text("bank_ref IS NOT NULL AND deleted_at IS NULL"),
            postgresql_where=text("bank_ref IS NOT NULL AND deleted_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    category_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )
    import_batch_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("import_batches.id", ondelete="SET NULL"), nullable=True
    )
    recurring_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("recurring_payments.id", ondelete="SET NULL"), nullable=True
    )
    refund_of_transaction_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )

    tx_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    tx_kind: Mapped[str] = mapped_column(String(12), nullable=False)
    merchant_raw: Mapped[str] = mapped_column(String(240), nullable=False)
    merchant_normalized: Mapped[str] = mapped_column(String(120), nullable=False)
    note: Mapped[str | None] = mapped_column(String(240), nullable=True)
    bank_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)

    categorization_source: Mapped[str] = mapped_column(
        String(20), default="fallback_other", nullable=False
    )
    ml_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_band: Mapped[str | None] = mapped_column(String(8), nullable=True)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    explanation_json: Mapped[dict[str, Any] | None] = mapped_column(PortableJSON, nullable=True)

    is_one_off: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_anomaly_dismissed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    occurrence_index: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MerchantRule(TimestampMixin, Base):
    __tablename__ = "merchant_rules"
    __table_args__ = (
        UniqueConstraint("user_id", "match_type", "pattern", name="uq_rules_user_pattern"),
        CheckConstraint("match_type IN ('exact', 'contains')", name="ck_rules_match_type"),
        CheckConstraint("source IN ('user_correction', 'user_custom')", name="ck_rules_source"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("categories.id", ondelete="CASCADE"), nullable=False
    )
    pattern: Mapped[str] = mapped_column(String(120), nullable=False)
    match_type: Mapped[str] = mapped_column(String(12), default="contains", nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    source: Mapped[str] = mapped_column(String(20), default="user_correction", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Budget(TimestampMixin, Base):
    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("user_id", "category_id", "period_month", name="uq_budgets_user_cat_mo"),
        CheckConstraint("limit_paise > 0", name="ck_budgets_limit_positive"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("categories.id", ondelete="CASCADE"), nullable=False
    )
    period_month: Mapped[str] = mapped_column(String(7), nullable=False)  # YYYY-MM or 'default'
    limit_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    alert_80_dismissed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    alert_100_dismissed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Goal(TimestampMixin, Base):
    __tablename__ = "goals"
    __table_args__ = (
        CheckConstraint("target_paise > 0", name="ck_goals_target_positive"),
        CheckConstraint("current_paise >= 0", name="ck_goals_current_non_negative"),
        CheckConstraint("status IN ('active', 'achieved', 'paused')", name="ck_goals_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    target_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    current_paise: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    priority: Mapped[int] = mapped_column(SmallInteger, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)


class Insight(Base):
    __tablename__ = "insights"
    __table_args__ = (
        UniqueConstraint("user_id", "cycle_key", "dedup_key", name="uq_insights_user_cycle_dedup"),
        CheckConstraint("confidence IN ('high', 'medium', 'low')", name="ck_insights_confidence"),
        CheckConstraint("status IN ('active', 'dismissed', 'acted')", name="ck_insights_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cycle_key: Mapped[str] = mapped_column(String(10), nullable=False)
    insight_type: Mapped[str] = mapped_column(String(32), nullable=False)
    dedup_key: Mapped[str] = mapped_column(String(100), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    summary_template: Mapped[str] = mapped_column(Text, nullable=False)
    summary_rewritten: Mapped[str | None] = mapped_column(Text, nullable=True)
    comparison_period: Mapped[str] = mapped_column(String(60), nullable=False)
    impact_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    confidence: Mapped[str] = mapped_column(String(8), nullable=False)
    action_label: Mapped[str] = mapped_column(String(80), nullable=False)
    action_target: Mapped[str] = mapped_column(String(120), nullable=False)
    explanation_json: Mapped[dict[str, Any]] = mapped_column(PortableJSON, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    merchant_normalized: Mapped[str] = mapped_column(String(120), nullable=False)
    text_masked: Mapped[str] = mapped_column(String(240), nullable=False)
    predicted_category_slug: Mapped[str | None] = mapped_column(String(48), nullable=True)
    predicted_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    predicted_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    corrected_category_slug: Mapped[str] = mapped_column(String(48), nullable=False)
    created_rule_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("merchant_rules.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, nullable=False
    )
