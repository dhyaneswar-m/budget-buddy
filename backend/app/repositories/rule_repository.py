"""Repositories for user-scoped merchant_rules and feedback (strict isolation)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Feedback, MerchantRule


class RuleAndFeedbackRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_active_rules(self, user_id: str) -> list[MerchantRule]:
        stmt = (
            select(MerchantRule)
            .where(MerchantRule.user_id == user_id, MerchantRule.is_active.is_(True))
            .order_by(MerchantRule.priority.desc(), MerchantRule.updated_at.desc())
        )
        return list(self.db.scalars(stmt).all())

    def list_all_rules(self, user_id: str) -> list[MerchantRule]:
        stmt = (
            select(MerchantRule)
            .where(MerchantRule.user_id == user_id)
            .order_by(MerchantRule.updated_at.desc())
        )
        return list(self.db.scalars(stmt).all())

    def get_rule_for_user(self, user_id: str, rule_id: str) -> MerchantRule | None:
        stmt = select(MerchantRule).where(
            MerchantRule.user_id == user_id, MerchantRule.id == rule_id
        )
        return self.db.scalar(stmt)

    def upsert_rule(
        self,
        user_id: str,
        *,
        pattern: str,
        match_type: str,
        category_id: str,
        source: str = "user_correction",
        priority: int = 100,
    ) -> MerchantRule:
        stmt = select(MerchantRule).where(
            MerchantRule.user_id == user_id,
            MerchantRule.match_type == match_type,
            MerchantRule.pattern == pattern,
        )
        existing = self.db.scalar(stmt)
        if existing is not None:
            existing.category_id = category_id
            existing.is_active = True
            existing.source = source
            existing.priority = priority
            self.db.add(existing)
            self.db.flush()
            return existing

        rule = MerchantRule(
            user_id=user_id,
            category_id=category_id,
            pattern=pattern,
            match_type=match_type,
            priority=priority,
            source=source,
            is_active=True,
        )
        self.db.add(rule)
        self.db.flush()
        return rule

    def increment_hit(self, rule: MerchantRule) -> None:
        rule.hit_count += 1
        self.db.add(rule)
        self.db.flush()

    def delete_rule(self, rule: MerchantRule) -> None:
        self.db.delete(rule)
        self.db.flush()

    def create_feedback(
        self,
        user_id: str,
        *,
        transaction_id: str | None,
        merchant_normalized: str,
        text_masked: str,
        predicted_category_slug: str | None,
        predicted_confidence: float | None,
        predicted_source: str | None,
        corrected_category_slug: str,
        created_rule_id: str | None,
    ) -> Feedback:
        fb = Feedback(
            user_id=user_id,
            transaction_id=transaction_id,
            merchant_normalized=merchant_normalized,
            text_masked=text_masked,
            predicted_category_slug=predicted_category_slug,
            predicted_confidence=predicted_confidence,
            predicted_source=predicted_source,
            corrected_category_slug=corrected_category_slug,
            created_rule_id=created_rule_id,
        )
        self.db.add(fb)
        self.db.flush()
        return fb

    def list_feedback(self, user_id: str, limit: int = 50) -> list[Feedback]:
        stmt = (
            select(Feedback)
            .where(Feedback.user_id == user_id)
            .order_by(Feedback.created_at.desc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())
