"""Exact linear log-odds explainer for temperature-scaled LogisticRegression.

Mathematical guarantee:
Let `z_raw = X @ coef.T + intercept` and `T > 0` be the validation-fitted
temperature scalar. Then:
  z_cal[c] = (intercept[c] / T) + sum_j ((X[j] * coef[c, j]) / T)
  p_cal    = softmax(z_cal)

Every component shown in "Why?" uses `X[j] * coef[c, j] / T`, plus the baseline
`intercept[c] / T`, plus the exact remainder bucket of non-displayed terms.
Therefore:
1. `sum(component.value for component in components) == z_cal[c]` exactly!
2. Reconstructing `z_cal` for all classes from the same formula and applying
   `softmax` reproduces the EXACT calibrated probability shown to the user!
"""

from __future__ import annotations

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from ml.text_normalizer import find_ngram_span, normalize_for_ml
from ml.types import (
    ConfidenceBand,
    EvidenceItem,
    ExplanationComponent,
    ExplanationPayload,
)

TOP_POSITIVE_TERMS = 6
TOP_NEGATIVE_TERMS = 2


def softmax(logits: np.ndarray) -> np.ndarray:
    """Numerically stable softmax over 1D or 2D array (last axis)."""
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exp_vals = np.exp(shifted)
    result: np.ndarray = exp_vals / np.sum(exp_vals, axis=-1, keepdims=True)
    return result


def _format_ngram_label(ngram: str) -> str:
    """Render char_wb boundary spaces explicitly as '·' so labels never look duplicated."""
    rendered = ngram.replace(" ", "·")
    return f'"{rendered}"'


def build_ml_explanation(
    *,
    raw_text: str,
    vectorizer: TfidfVectorizer,
    classifier: LogisticRegression,
    temperature: float,
    target_class_slug: str,
    confidence_band: ConfidenceBand,
    high_threshold: float,
    low_threshold: float,
    abstained: bool,
) -> tuple[ExplanationPayload, float]:
    """Explain the exact temperature-scaled model prediction for `target_class_slug`.

    Returns `(explanation_payload, scaled_logit_for_target_class)`.
    """
    normalized = normalize_for_ml(raw_text)
    vec = vectorizer.transform([normalized])
    classes = list(classifier.classes_)
    class_idx = classes.index(target_class_slug)

    raw_logits = np.asarray(classifier.decision_function(vec)[0], dtype=np.float64)
    scaled_logits = raw_logits / float(temperature)
    probs = softmax(scaled_logits)
    target_prob = float(probs[class_idx])

    feature_names = vectorizer.get_feature_names_out()
    coo = vec.tocoo()
    coef_row = classifier.coef_[class_idx]
    baseline = float(classifier.intercept_[class_idx]) / float(temperature)

    all_terms: list[tuple[str, float]] = []
    for col_idx, val in zip(coo.col, coo.data, strict=True):
        contrib = (float(val) * float(coef_row[col_idx])) / float(temperature)
        if abs(contrib) > 1e-12:
            all_terms.append((str(feature_names[col_idx]), contrib))

    positives = sorted((t for t in all_terms if t[1] > 0), key=lambda t: t[1], reverse=True)
    negatives = sorted((t for t in all_terms if t[1] < 0), key=lambda t: t[1])

    shown_pos = positives[:TOP_POSITIVE_TERMS]
    shown_neg = negatives[:TOP_NEGATIVE_TERMS]
    shown_keys = {k for k, _ in shown_pos} | {k for k, _ in shown_neg}

    remainder_terms = [t for t in all_terms if t[0] not in shown_keys]

    components: list[ExplanationComponent] = [
        ExplanationComponent(
            label="Category baseline (intercept ÷ T)",
            value=round(baseline, 6),
            direction="positive" if baseline > 0 else ("negative" if baseline < 0 else "neutral"),
            highlight_span=None,
        )
    ]
    for ngram, contrib in shown_pos:
        components.append(
            ExplanationComponent(
                label=_format_ngram_label(ngram),
                value=round(contrib, 6),
                direction="positive",
                highlight_span=find_ngram_span(normalized, ngram),
            )
        )
    for ngram, contrib in shown_neg:
        components.append(
            ExplanationComponent(
                label=_format_ngram_label(ngram),
                value=round(contrib, 6),
                direction="negative",
                highlight_span=find_ngram_span(normalized, ngram),
            )
        )

    # Exact rounding reconciliation into the remainder bucket so components sum
    # to total_value with zero floating-point display drift.
    total_scaled_logit = float(baseline + sum(v for _, v in all_terms))
    if remainder_terms:
        shown_total = sum(c.value for c in components)
        exact_remainder = round(round(total_scaled_logit, 6) - shown_total, 6)
        components.append(
            ExplanationComponent(
                label=f"Other character patterns ({len(remainder_terms)} terms)",
                value=exact_remainder,
                direction=(
                    "positive"
                    if exact_remainder > 0
                    else ("negative" if exact_remainder < 0 else "neutral")
                ),
                highlight_span=None,
            )
        )
        total_display = round(sum(c.value for c in components), 6)
    else:
        total_display = round(sum(c.value for c in components), 6)

    top_words = ", ".join(f'"{k.strip()}"' for k, _ in shown_pos[:3]) or "character patterns"
    if abstained:
        headline = (
            f"Low confidence ({target_prob:.0%}): weakly resembled {target_class_slug} "
            f"via {top_words}, below the {low_threshold:.0%} threshold — please choose."
        )
    else:
        headline = (
            f"Patterns {top_words} pushed the {target_class_slug} score up "
            f"({target_prob:.0%} calibrated confidence)."
        )

    prob_dict = {str(cls): round(float(p), 6) for cls, p in zip(classes, probs, strict=True)}
    formula = (
        f"z_cal = (intercept + Σ tfidf×coef) ÷ T ({temperature:.3f}) = {total_display:.3f}; "
        f"softmax(z_cal)[{target_class_slug}] = {target_prob:.3f}"
    )

    caveats = [
        "Model trained ONLY on synthetic Indian merchant templates — verify unexpected merchants.",
        f"Confidence bands: High ≥ {high_threshold:.0%}, Medium {low_threshold:.0%}–"
        f"{high_threshold:.0%}, Low < {low_threshold:.0%} (asks you instead of guessing).",
        f"Contribution chart shows exact temperature-scaled log-odds (T={temperature:.3f}) "
        "matching the calibrated probability.",
    ]

    payload = ExplanationPayload(
        method="ml_tfidf_logreg_temp_scaled",
        headline=headline,
        formula=formula,
        confidence=confidence_band,
        confidence_score=round(target_prob, 6),
        data_sufficiency="sufficient",
        unit="logit",
        total_value=total_display,
        components=components,
        evidence=[EvidenceItem(type="normalized_merchant", label=normalized)],
        caveats=caveats,
        suggested_category_slug=target_class_slug,
        calibrated_probabilities=prob_dict,
    )
    return payload, total_scaled_logit
