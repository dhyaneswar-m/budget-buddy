"""Pydantic v2 schemas for ML suggestions, explanations, feedback, and rules."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SuggestCategoryRequest(BaseModel):
    merchant_raw: str = Field(min_length=1, max_length=240)
    direction: Literal["debit", "credit"] = "debit"


class SuggestCategoryResponse(BaseModel):
    category_id: str
    category_slug: str
    category_name: str
    category_color: str
    suggested_category_slug: str | None = None
    suggested_category_name: str | None = None
    source: str
    confidence: float
    confidence_band: Literal["high", "medium", "low"]
    needs_review: bool
    explanation: dict[str, Any]


class FeedbackCreateRequest(BaseModel):
    transaction_id: str | None = None
    merchant_raw: str = Field(min_length=1, max_length=240)
    corrected_category_id: str
    rule_pattern: str | None = Field(default=None, max_length=120)
    match_type: Literal["exact", "contains"] = "contains"
    apply_to_existing: bool = True


class MerchantRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    category_id: str
    category_slug: str
    category_name: str
    pattern: str
    match_type: Literal["exact", "contains"]
    priority: int
    hit_count: int
    source: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class FeedbackResponse(BaseModel):
    id: str
    transaction_id: str | None
    merchant_normalized: str
    text_masked: str
    predicted_category_slug: str | None
    predicted_confidence: float | None
    predicted_source: str | None
    corrected_category_slug: str
    created_rule_id: str | None
    rule_pattern: str | None = None
    updated_existing_count: int = 0
    created_at: datetime


class RecategorizeResponse(BaseModel):
    scanned_count: int
    updated_count: int
    skipped_user_chosen_count: int
    needs_review_count: int


class ReviewGroupItem(BaseModel):
    """Low-confidence transactions grouped by derived merchant pattern.

    Correcting one group creates a single personal merchant rule and updates
    every matching non-manual row for this user.
    """

    group_key: str
    sample_merchant_raw: str
    merchant_normalized: str
    transaction_count: int
    total_amount_paise: int
    earliest_date: date
    latest_date: date
    sample_transaction_id: str
    suggested_category_slug: str | None = None
    suggested_category_name: str | None = None
    direction_summary: Literal["debit", "credit", "mixed"] = "debit"
