"""4-layer Explainable Categorization service & per-user feedback loop.

Order (Spec §4.1):
  1. User's own `merchant_rules` (strictly scoped by `user_id` — NEVER shared!)
  2. Global curated Indian keyword rules (`ml/rules.py`)
  3. Calibrated TF-IDF char n-gram + Logistic Regression model (`ml/categorizer.py`)
  4. Fallback `"Other"` (with `needs_review = True` — asks the user instead of guessing!)

Note: Global ML model is trained ONLY on synthetic data (Decision #2).
User corrections affect ONLY that user via `merchant_rules` and are logged in `feedback`.
"""

from __future__ import annotations

import re
from dataclasses import asdict
from functools import lru_cache
from typing import Any

from ml.categorizer import TrainedBundle, load_bundle
from ml.rules import match_keyword_rule
from ml.text_normalizer import normalize_for_ml
from ml.types import (
    EvidenceItem,
    ExplanationComponent,
    ExplanationPayload,
    PredictionResult,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.text_masking import derive_tx_kind, mask_sensitive_text, normalize_merchant
from app.models.entities import Category, MerchantRule, Transaction
from app.repositories.category_repository import CategoryRepository
from app.repositories.rule_repository import RuleAndFeedbackRepository
from app.schemas.ml import (
    FeedbackCreateRequest,
    FeedbackResponse,
    MerchantRuleResponse,
    RecategorizeResponse,
    ReviewGroupItem,
    SuggestCategoryResponse,
)

# Common bank/UPI wrapper prefixes stripped when deriving a reusable merchant rule pattern.
_RULE_NOISE_RE = re.compile(
    r"(?i)\b(?:upi|imps|neft|rtgs|pos|ach|txn|ref|pay|payment|order|orderid|blr|mum|del|hyd|chn|pun)\b"
)
_UPI_HANDLE_RE = re.compile(r"@[a-z0-9._-]+", re.IGNORECASE)


@lru_cache(maxsize=1)
def get_ml_bundle() -> TrainedBundle | None:
    """Cache verified model artifact in memory; return None gracefully if untrained."""
    try:
        return load_bundle()
    except FileNotFoundError:
        return None


def explanation_to_dict(payload: ExplanationPayload) -> dict[str, Any]:
    return asdict(payload)


def derive_rule_pattern(merchant_raw: str) -> str:
    """Turn messy 'UPI-SWIGGY-8842@ybl' into clean per-user rule pattern 'swiggy'."""
    text = mask_sensitive_text(merchant_raw, preserve_ref_tokens=False).masked_text.lower()
    text = _UPI_HANDLE_RE.sub(" ", text)
    text = re.sub(r"\d{3,}", " ", text)
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = _RULE_NOISE_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) >= 3:
        return text[:120]
    return normalize_merchant(merchant_raw)


def _match_user_rule(
    raw_text: str,
    rules: list[MerchantRule],
    cats_by_id: dict[str, Category],
) -> tuple[PredictionResult, MerchantRule] | None:
    norm_text = normalize_for_ml(raw_text)
    raw_lower = mask_sensitive_text(raw_text, preserve_ref_tokens=False).masked_text.lower()

    # Exact matches take priority over contains; longest pattern wins ties.
    exact_matches: list[MerchantRule] = []
    contains_matches: list[MerchantRule] = []

    for rule in rules:
        pat = rule.pattern.strip().lower()
        if not pat:
            continue
        if rule.match_type == "exact":
            if norm_text == pat or raw_lower == pat or normalize_merchant(raw_text) == pat:
                exact_matches.append(rule)
        elif pat in norm_text or pat in raw_lower:
            contains_matches.append(rule)

    matched_rule: MerchantRule | None = None
    if exact_matches:
        matched_rule = sorted(
            exact_matches, key=lambda r: (r.priority, len(r.pattern)), reverse=True
        )[0]
    elif contains_matches:
        matched_rule = sorted(
            contains_matches, key=lambda r: (r.priority, len(r.pattern)), reverse=True
        )[0]

    if matched_rule is None:
        return None

    cat = cats_by_id.get(matched_rule.category_id)
    if cat is None:
        return None

    span_start = raw_lower.find(matched_rule.pattern.lower())
    span = (span_start, span_start + len(matched_rule.pattern)) if span_start >= 0 else None
    explanation = ExplanationPayload(
        method="user_merchant_rule",
        headline=(
            f'Matched your personal rule "{matched_rule.pattern}" ({matched_rule.match_type}) '
            f"-> {cat.name}."
        ),
        formula=f'User rule ({matched_rule.match_type}): "{matched_rule.pattern}" -> {cat.slug}',
        confidence="high",
        confidence_score=1.0,
        data_sufficiency="sufficient",
        unit="rule",
        total_value=1.0,
        components=[
            ExplanationComponent(
                label=f'Your rule "{matched_rule.pattern}" ({matched_rule.match_type})',
                value=1.0,
                direction="positive",
                highlight_span=span,
            )
        ],
        evidence=[
            EvidenceItem(
                type="user_rule",
                label=matched_rule.pattern,
                ref_id=matched_rule.id,
            )
        ],
        caveats=[
            "This rule applies ONLY to your account "
            f"(used {matched_rule.hit_count} time(s) before)."
        ],
    )
    return (
        PredictionResult(
            category_slug=cat.slug,
            source="user_rule",
            confidence=1.0,
            confidence_band="high",
            needs_review=False,
            explanation=explanation,
            suggested_category_slug=cat.slug,
        ),
        matched_rule,
    )


class CategorizerService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.categories = CategoryRepository(db)
        self.rules_repo = RuleAndFeedbackRepository(db)

    def _category_lookups(
        self, user_id: str
    ) -> tuple[dict[str, Category], dict[str, Category], Category]:
        cats = self.categories.list_for_user(user_id)
        by_id = {c.id: c for c in cats}
        by_slug = {c.slug: c for c in cats}
        other = by_slug.get("other")
        if other is None:
            raise NotFoundError("Fallback 'Other' category missing.")
        return by_id, by_slug, other

    def predict(
        self,
        user_id: str,
        raw_text: str,
        *,
        record_rule_hit: bool = False,
        cached_rules: list[MerchantRule] | None = None,
        cached_lookups: tuple[dict[str, Category], dict[str, Category], Category] | None = None,
    ) -> tuple[Category, PredictionResult]:
        by_id, by_slug, other = cached_lookups or self._category_lookups(user_id)
        rules = (
            cached_rules if cached_rules is not None else self.rules_repo.list_active_rules(user_id)
        )

        # Layer 1: User's own merchant rules (strictly scoped to user_id).
        user_match = _match_user_rule(raw_text, rules, by_id)
        if user_match is not None:
            res, matched_rule = user_match
            if record_rule_hit:
                self.rules_repo.increment_hit(matched_rule)
            return by_slug.get(res.category_slug, other), res

        # Layer 2: Global high-precision keyword rules.
        kw_match = match_keyword_rule(raw_text)
        if kw_match is not None:
            return by_slug.get(kw_match.category_slug, other), kw_match

        # Layer 3: Synthetic-trained calibrated TF-IDF + LogisticRegression.
        bundle = get_ml_bundle()
        if bundle is not None:
            ml_res = bundle.predict_one(raw_text)
            return by_slug.get(ml_res.category_slug, other), ml_res

        # Layer 4: Safe fallback when no model artifact exists yet.
        fallback_exp = ExplanationPayload(
            method="fallback_other",
            headline="No matching rule or trained ML model — defaulted to Other.",
            formula="fallback -> other",
            confidence="low",
            confidence_score=0.0,
            data_sufficiency="insufficient",
            unit="rule",
            total_value=0.0,
            components=[],
            evidence=[],
            caveats=["Please choose a category manually."],
        )
        return (
            other,
            PredictionResult(
                category_slug="other",
                source="fallback_other",
                confidence=0.0,
                confidence_band="low",
                needs_review=True,
                explanation=fallback_exp,
            ),
        )

    def suggest(self, user_id: str, raw_text: str) -> SuggestCategoryResponse:
        _, by_slug, _ = self._category_lookups(user_id)
        cat, res = self.predict(user_id, raw_text, record_rule_hit=False)
        suggested_cat = (
            by_slug.get(res.suggested_category_slug) if res.suggested_category_slug else None
        )
        return SuggestCategoryResponse(
            category_id=cat.id,
            category_slug=cat.slug,
            category_name=cat.name,
            category_color=cat.color_hex,
            suggested_category_slug=res.suggested_category_slug,
            suggested_category_name=suggested_cat.name if suggested_cat else None,
            source=res.source,
            confidence=res.confidence,
            confidence_band=res.confidence_band,
            needs_review=res.needs_review,
            explanation=explanation_to_dict(res.explanation),
        )

    def recategorize_auto_transactions(self, user_id: str) -> RecategorizeResponse:
        """Re-run categorization ONLY on rows the user has NOT manually chosen.

        Never overwrites `categorization_source IN ('user_manual', 'user_rule')`.
        """
        lookups = self._category_lookups(user_id)
        rules = self.rules_repo.list_active_rules(user_id)
        all_txs = list(
            self.db.scalars(
                select(Transaction).where(
                    Transaction.user_id == user_id,
                    Transaction.deleted_at.is_(None),
                )
            ).all()
        )
        scanned = len(all_txs)
        updated = 0
        skipped_user = 0
        needs_review = 0

        for tx in all_txs:
            if tx.categorization_source in {"user_manual", "user_rule"}:
                skipped_user += 1
                continue
            cat, res = self.predict(
                user_id,
                tx.merchant_raw,
                record_rule_hit=True,
                cached_rules=rules,
                cached_lookups=lookups,
            )
            tx.category_id = cat.id
            tx.tx_kind = derive_tx_kind(cat.category_type, tx.direction)
            tx.categorization_source = res.source
            tx.ml_confidence = res.confidence
            tx.confidence_band = res.confidence_band
            tx.needs_review = res.needs_review
            tx.explanation_json = explanation_to_dict(res.explanation)
            self.db.add(tx)
            updated += 1
            if res.needs_review:
                needs_review += 1

        self.db.commit()
        return RecategorizeResponse(
            scanned_count=scanned,
            updated_count=updated,
            skipped_user_chosen_count=skipped_user,
            needs_review_count=needs_review,
        )

    def submit_correction(self, user_id: str, payload: FeedbackCreateRequest) -> FeedbackResponse:
        """Record correction in `feedback` and upsert a per-user `merchant_rule` immediately."""
        by_id, _, _ = self._category_lookups(user_id)
        target_cat = by_id.get(payload.corrected_category_id)
        if target_cat is None:
            raise NotFoundError("Corrected category not found.")

        masked_text = mask_sensitive_text(payload.merchant_raw).masked_text[:240]
        merchant_norm = normalize_merchant(masked_text)

        predicted_slug: str | None = None
        predicted_conf: float | None = None
        predicted_source: str | None = None

        linked_tx: Transaction | None = None
        if payload.transaction_id:
            linked_tx = self.db.scalar(
                select(Transaction).where(
                    Transaction.user_id == user_id,
                    Transaction.id == payload.transaction_id,
                    Transaction.deleted_at.is_(None),
                )
            )
            if linked_tx is None:
                raise NotFoundError("Transaction not found.")
            prev_cat = by_id.get(linked_tx.category_id or "")
            predicted_slug = prev_cat.slug if prev_cat else None
            predicted_conf = linked_tx.ml_confidence
            predicted_source = linked_tx.categorization_source
        else:
            pred_cat, pred_res = self.predict(user_id, masked_text, record_rule_hit=False)
            predicted_slug = pred_cat.slug
            predicted_conf = pred_res.confidence
            predicted_source = pred_res.source

        raw_pattern = (payload.rule_pattern or "").strip().lower()
        pattern = raw_pattern if raw_pattern else derive_rule_pattern(masked_text)
        priority = 200 if payload.match_type == "exact" else 100

        rule = self.rules_repo.upsert_rule(
            user_id,
            pattern=pattern,
            match_type=payload.match_type,
            category_id=target_cat.id,
            source="user_correction",
            priority=priority,
        )

        updated_count = 0
        if linked_tx is not None:
            linked_tx.category_id = target_cat.id
            linked_tx.tx_kind = derive_tx_kind(target_cat.category_type, linked_tx.direction)
            linked_tx.categorization_source = "user_manual"
            linked_tx.ml_confidence = 1.0
            linked_tx.confidence_band = "high"
            linked_tx.needs_review = False
            linked_tx.explanation_json = {
                "method": "user_manual_correction",
                "headline": (
                    f'You corrected this to {target_cat.name} and created rule "{pattern}".'
                ),
                "formula": f'User override -> {target_cat.slug} (saved rule "{pattern}")',
                "confidence": "high",
                "confidence_score": 1.0,
                "data_sufficiency": "sufficient",
                "unit": "rule",
                "total_value": 1.0,
                "components": [
                    {
                        "label": f'Your correction ("{pattern}")',
                        "value": 1.0,
                        "direction": "positive",
                        "highlight_span": None,
                    }
                ],
                "evidence": [{"type": "user_rule", "label": pattern, "ref_id": rule.id}],
                "caveats": ["Applies only to your account — never affects other users."],
            }
            self.db.add(linked_tx)
            updated_count += 1

        if payload.apply_to_existing:
            other_txs = list(
                self.db.scalars(
                    select(Transaction).where(
                        Transaction.user_id == user_id,
                        Transaction.deleted_at.is_(None),
                        Transaction.categorization_source.notin_(["user_manual"]),
                    )
                ).all()
            )
            for candidate in other_txs:
                if linked_tx is not None and candidate.id == linked_tx.id:
                    continue
                if (
                    pattern in normalize_for_ml(candidate.merchant_raw)
                    or pattern in candidate.merchant_normalized
                    or derive_rule_pattern(candidate.merchant_raw) == pattern
                ):
                    candidate.category_id = target_cat.id
                    candidate.tx_kind = derive_tx_kind(
                        target_cat.category_type, candidate.direction
                    )
                    candidate.categorization_source = "user_rule"
                    candidate.ml_confidence = 1.0
                    candidate.confidence_band = "high"
                    candidate.needs_review = False
                    candidate.explanation_json = {
                        "method": "user_merchant_rule",
                        "headline": f'Matched your personal rule "{pattern}" -> {target_cat.name}.',
                        "formula": (
                            f'User rule ({payload.match_type}): "{pattern}" -> {target_cat.slug}'
                        ),
                        "confidence": "high",
                        "confidence_score": 1.0,
                        "data_sufficiency": "sufficient",
                        "unit": "rule",
                        "total_value": 1.0,
                        "components": [
                            {
                                "label": f'Your rule "{pattern}"',
                                "value": 1.0,
                                "direction": "positive",
                                "highlight_span": None,
                            }
                        ],
                        "evidence": [{"type": "user_rule", "label": pattern, "ref_id": rule.id}],
                        "caveats": ["Applies only to your account."],
                    }
                    self.db.add(candidate)
                    updated_count += 1

        # Count every transaction handled by this rule (the corrected row + bulk-matched rows)
        # so Profile accurately reflects "applied to N transaction(s)" instead of staying at 0.
        if updated_count > 0:
            rule.hit_count += updated_count
            self.db.add(rule)

        fb = self.rules_repo.create_feedback(
            user_id,
            transaction_id=payload.transaction_id,
            merchant_normalized=merchant_norm,
            text_masked=masked_text,
            predicted_category_slug=predicted_slug,
            predicted_confidence=predicted_conf,
            predicted_source=predicted_source,
            corrected_category_slug=target_cat.slug,
            created_rule_id=rule.id,
        )
        self.db.commit()
        return FeedbackResponse(
            id=fb.id,
            transaction_id=fb.transaction_id,
            merchant_normalized=fb.merchant_normalized,
            text_masked=fb.text_masked,
            predicted_category_slug=fb.predicted_category_slug,
            predicted_confidence=fb.predicted_confidence,
            predicted_source=fb.predicted_source,
            corrected_category_slug=fb.corrected_category_slug,
            created_rule_id=fb.created_rule_id,
            rule_pattern=pattern,
            updated_existing_count=updated_count,
            created_at=fb.created_at,
        )

    def list_review_groups(self, user_id: str) -> list[ReviewGroupItem]:
        """Group low-confidence (`needs_review=True`) rows by merchant rule pattern."""
        _, by_slug, _ = self._category_lookups(user_id)
        rows = list(
            self.db.scalars(
                select(Transaction)
                .where(
                    Transaction.user_id == user_id,
                    Transaction.deleted_at.is_(None),
                    Transaction.needs_review.is_(True),
                )
                .order_by(Transaction.tx_date.desc(), Transaction.created_at.desc())
            ).all()
        )
        buckets: dict[str, list[Transaction]] = {}
        for tx in rows:
            key = derive_rule_pattern(tx.merchant_raw)
            buckets.setdefault(key, []).append(tx)

        groups: list[ReviewGroupItem] = []
        for group_key, txs in buckets.items():
            head = txs[0]
            dirs = {t.direction for t in txs}
            dir_summary = (
                "debit" if dirs == {"debit"} else ("credit" if dirs == {"credit"} else "mixed")
            )
            exp = head.explanation_json or {}
            sug_slug = exp.get("suggested_category_slug") if isinstance(exp, dict) else None
            sug_slug_str = str(sug_slug) if isinstance(sug_slug, str) else None
            sug_cat = by_slug.get(sug_slug_str) if sug_slug_str else None
            groups.append(
                ReviewGroupItem(
                    group_key=group_key,
                    sample_merchant_raw=head.merchant_raw,
                    merchant_normalized=head.merchant_normalized,
                    transaction_count=len(txs),
                    total_amount_paise=sum(t.amount_paise for t in txs),
                    earliest_date=min(t.tx_date for t in txs),
                    latest_date=max(t.tx_date for t in txs),
                    sample_transaction_id=head.id,
                    suggested_category_slug=sug_slug_str,
                    suggested_category_name=sug_cat.name if sug_cat else None,
                    direction_summary=dir_summary,
                )
            )
        groups.sort(key=lambda g: (g.transaction_count, g.total_amount_paise), reverse=True)
        return groups

    def list_rules(self, user_id: str) -> list[MerchantRuleResponse]:
        by_id, _, _ = self._category_lookups(user_id)
        rows = self.rules_repo.list_all_rules(user_id)
        out: list[MerchantRuleResponse] = []
        for r in rows:
            cat = by_id.get(r.category_id)
            out.append(
                MerchantRuleResponse(
                    id=r.id,
                    category_id=r.category_id,
                    category_slug=cat.slug if cat else "other",
                    category_name=cat.name if cat else "Other",
                    pattern=r.pattern,
                    match_type="exact" if r.match_type == "exact" else "contains",
                    priority=r.priority,
                    hit_count=r.hit_count,
                    source=r.source,
                    is_active=r.is_active,
                    created_at=r.created_at,
                    updated_at=r.updated_at,
                )
            )
        return out

    def delete_rule(self, user_id: str, rule_id: str) -> None:
        rule = self.rules_repo.get_rule_for_user(user_id, rule_id)
        if rule is None:
            raise NotFoundError("Merchant rule not found.")
        self.rules_repo.delete_rule(rule)
        self.db.commit()

    def list_feedback(self, user_id: str) -> list[FeedbackResponse]:
        rows = self.rules_repo.list_feedback(user_id)
        return [
            FeedbackResponse(
                id=fb.id,
                transaction_id=fb.transaction_id,
                merchant_normalized=fb.merchant_normalized,
                text_masked=fb.text_masked,
                predicted_category_slug=fb.predicted_category_slug,
                predicted_confidence=fb.predicted_confidence,
                predicted_source=fb.predicted_source,
                corrected_category_slug=fb.corrected_category_slug,
                created_rule_id=fb.created_rule_id,
                created_at=fb.created_at,
            )
            for fb in rows
        ]
