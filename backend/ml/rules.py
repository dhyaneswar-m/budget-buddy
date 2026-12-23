"""Curated Layer-2 keyword rules for common Indian merchants & payment patterns.

Order in Spec §4.1:
  user merchant_rules -> keyword rules (this file) -> ML model -> Other

Every rule has a unique `rule_id` so the "Why?" panel names the exact rule matched.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ml.types import EvidenceItem, ExplanationComponent, ExplanationPayload, PredictionResult


@dataclass(frozen=True, slots=True)
class KeywordRule:
    rule_id: str
    category_slug: str
    keywords: tuple[str, ...]
    confidence: float = 0.90


# Intentionally concise, high-precision patterns — unseen/regional/ambiguous
# merchants fall through to the TF-IDF + Logistic Regression ML model.
KEYWORD_RULES: tuple[KeywordRule, ...] = (
    KeywordRule("kw_income_salary", "income", ("salary", "payroll", "stipend")),
    KeywordRule("kw_rent_house", "rent", ("house rent", "flat rent", "room rent", "nobroker rent")),
    KeywordRule("kw_food_delivery", "food_dining", ("swiggy", "zomato", "domino", "mcdonald")),
    KeywordRule("kw_groceries_quick", "groceries", ("zepto", "blinkit", "bigbasket", "dmart")),
    KeywordRule("kw_transport_core", "transport", ("uber", "ola cabs", "irctc", "redbus", "metro")),
    KeywordRule(
        "kw_bills_telecom",
        "bills_recharge",
        ("airtel", "jio recharge", "bescom", "electricity bill", "act fibernet"),
    ),
    KeywordRule(
        "kw_subs_media", "subscriptions", ("netflix", "spotify", "youtube premium", "prime video")
    ),
    KeywordRule("kw_health_meds", "health", ("apollo pharmacy", "1mg", "pharmeasy", "hospital")),
    KeywordRule(
        "kw_education_core", "education", ("coursera", "udemy", "tuition fee", "college fee")
    ),
    KeywordRule(
        "kw_savings_invest",
        "investments_savings",
        ("mutual fund", "zerodha", "groww", "sip ", "ppf"),
    ),
    KeywordRule("kw_transfers_own", "transfers", ("own savings", "self transfer", "own account")),
    KeywordRule("kw_shopping_ecom", "shopping", ("myntra", "ajio", "nykaa", "flipkart")),
    KeywordRule("kw_entertainment_core", "entertainment", ("bookmyshow", "pvr cinema", "inox")),
)


def match_keyword_rule(raw_text: str) -> PredictionResult | None:
    """Return the first matching high-precision keyword rule, or None to fall through to ML."""
    lower = raw_text.lower()
    # Avoid misclassifying "swiggy instamart" as restaurant delivery (let ML/user decide).
    if "instamart" in lower:
        return None
    for rule in KEYWORD_RULES:
        for kw in rule.keywords:
            if kw in lower:
                start = lower.find(kw)
                end = start + len(kw)
                matched_clean = kw.strip()
                # Word-boundary sanity check for short tokens like 'ola' or 'pvr'.
                if len(matched_clean) <= 4 and not re.search(
                    rf"\b{re.escape(matched_clean)}\b", lower
                ):
                    continue
                explanation = ExplanationPayload(
                    method="keyword_rule",
                    headline=f'Matched keyword rule "{rule.rule_id}" for "{matched_clean}".',
                    formula=f'Rule match: contains "{matched_clean}" -> {rule.category_slug}',
                    confidence="high",
                    confidence_score=rule.confidence,
                    data_sufficiency="sufficient",
                    unit="rule",
                    total_value=1.0,
                    components=[
                        ExplanationComponent(
                            label=f'Rule "{rule.rule_id}" ("{matched_clean}")',
                            value=1.0,
                            direction="positive",
                            highlight_span=(start, end),
                        )
                    ],
                    evidence=[
                        EvidenceItem(type="keyword_rule", label=matched_clean, ref_id=rule.rule_id)
                    ],
                    caveats=[
                        "Keyword rules run after your personal merchant rules "
                        "and before the ML model."
                    ],
                )
                return PredictionResult(
                    category_slug=rule.category_slug,
                    source="keyword_rule",
                    confidence=rule.confidence,
                    confidence_band="high",
                    needs_review=False,
                    explanation=explanation,
                )
    return None
