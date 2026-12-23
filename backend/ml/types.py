"""Pure dataclasses shared by the ML package (zero web/DB dependencies)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ConfidenceBand = Literal["high", "medium", "low"]
PredictionSource = Literal["user_rule", "keyword_rule", "ml_model", "fallback_other"]
DataSufficiency = Literal["sufficient", "limited", "insufficient"]


@dataclass(frozen=True, slots=True)
class ExplanationComponent:
    label: str
    value: float
    direction: Literal["positive", "negative", "neutral"]
    highlight_span: tuple[int, int] | None = None


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    type: str
    label: str
    ref_id: str | None = None


@dataclass(frozen=True, slots=True)
class ExplanationPayload:
    method: str
    headline: str
    formula: str
    confidence: ConfidenceBand
    confidence_score: float
    data_sufficiency: DataSufficiency
    unit: str  # "logit" | "rule"
    total_value: float
    components: list[ExplanationComponent]
    evidence: list[EvidenceItem]
    caveats: list[str] = field(default_factory=list)
    suggested_category_slug: str | None = None
    calibrated_probabilities: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PredictionResult:
    category_slug: str
    source: PredictionSource
    confidence: float
    confidence_band: ConfidenceBand
    needs_review: bool
    explanation: ExplanationPayload
    suggested_category_slug: str | None = None
