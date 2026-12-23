"""Unit tests proving ML honesty, split hygiene, calibration match, and explanation math."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from ml.categorizer import load_bundle, load_model_report, save_bundle
from ml.explainer import build_ml_explanation, softmax
from ml.rules import match_keyword_rule
from ml.synthetic_data import (
    CATEGORIES,
    generate_synthetic_corpus,
    split_by_merchant_three_way,
)
from ml.text_normalizer import normalize_for_ml


def test_three_way_merchant_split_zero_overlap_and_all_classes_present() -> None:
    samples = generate_synthetic_corpus(samples_per_merchant=12, seed=42)
    train, val, test = split_by_merchant_three_way(samples, seed=42)

    m_tr = {s.merchant_key for s in train}
    m_val = {s.merchant_key for s in val}
    m_te = {s.merchant_key for s in test}
    assert not (m_tr & m_val)
    assert not (m_tr & m_te)
    assert not (m_val & m_te)

    # Every single one of the 15 categories must be represented in test!
    test_classes = {s.category_slug for s in test}
    assert test_classes == set(CATEGORIES)


def test_explanation_components_sum_to_exact_calibrated_logit_and_probability() -> None:
    """Prove 'Why?' explains the EXACT same temperature-scaled model that predicts."""
    bundle = load_bundle()
    test_inputs = [
        "UPI-UDUPI DARSHINI-8842@ybl",
        "MYSTERY SHOPPING MART 9912",
        "HOUSE RENT TO OWNER 2210",
        "XYZQWERTY UNKNOWN VENDOR",
    ]
    classes = list(bundle.classifier.classes_)

    for text in test_inputs:
        probs = bundle.predict_proba_calibrated([text])[0]
        reconstructed_logits = np.zeros(len(classes), dtype=np.float64)

        for idx, cls_slug in enumerate(classes):
            exp, exact_logit = build_ml_explanation(
                raw_text=text,
                vectorizer=bundle.vectorizer,
                classifier=bundle.classifier,
                temperature=bundle.temperature,
                target_class_slug=str(cls_slug),
                confidence_band="medium",
                high_threshold=bundle.high_threshold,
                low_threshold=bundle.low_threshold,
                abstained=False,
            )
            # Invariant 1: displayed components sum to displayed total_value.
            assert abs(sum(c.value for c in exp.components) - exp.total_value) < 1e-5
            # Invariant 2: displayed total matches exact temperature-scaled logit.
            assert abs(exp.total_value - exact_logit) < 1e-4
            reconstructed_logits[idx] = exp.total_value

        # Invariant 3: softmax over reconstructed logits matches calibrated probabilities!
        reconstructed_probs = softmax(reconstructed_logits)
        assert np.allclose(reconstructed_probs, probs, atol=1e-4)


def test_low_confidence_input_abstains_instead_of_guessing() -> None:
    bundle = load_bundle()
    pred = bundle.predict_one("ZZQQXXJJ 99441122")
    assert pred.confidence_band == "low"
    assert pred.needs_review is True
    assert pred.category_slug == "other"
    assert pred.source == "fallback_other"
    assert pred.suggested_category_slug is not None


def test_normalizer_strips_long_upi_digits() -> None:
    cleaned = normalize_for_ml("UPI-SWIGGY-884219@ybl")
    assert "884219" not in cleaned
    assert "swiggy" in cleaned


def test_keyword_rule_names_exact_rule_and_skips_instamart() -> None:
    res = match_keyword_rule("UPI-SWIGGY-8842@ybl")
    assert res is not None
    assert res.source == "keyword_rule"
    assert res.category_slug == "food_dining"
    assert "kw_food_delivery" in res.explanation.headline

    assert match_keyword_rule("SWIGGY INSTAMART BASKET") is None


def test_tampered_model_artifact_is_rejected(tmp_path: Path) -> None:
    bundle = load_bundle()
    model_file = tmp_path / "m.joblib"
    hash_file = tmp_path / "m.sha256"
    save_bundle(bundle, model_path=model_file, hash_path=hash_file)
    # Tamper with one byte.
    data = bytearray(model_file.read_bytes())
    data[-1] ^= 0xFF
    model_file.write_bytes(bytes(data))
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        load_bundle(model_path=model_file, hash_path=hash_file)


def test_saved_model_report_has_separate_ml_and_rule_metrics() -> None:
    report = load_model_report()
    assert report["merchant_counts"]["overlap_train_test"] == 0
    assert report["merchant_counts"]["overlap_val_test"] == 0
    assert "ml_only_metrics" in report
    assert "cascade_with_keyword_rules_metrics" in report
    assert "baselines" in report
    assert all(row["support"] > 0 for row in report["per_class"])
