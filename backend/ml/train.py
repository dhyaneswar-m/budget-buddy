"""Training & honest evaluation pipeline for Budget Buddy's ML categorizer.

Run from `backend/`:
    python -m ml.train

Discipline enforced:
1. 3-way split strictly by `merchant_key` (train 60%, val 20%, test 20%).
2. `train` fits TF-IDF (char_wb 3-5) + LogisticRegression(C=2.0).
3. `val` fits ONLY single-scalar temperature `T` (calibration).
4. `test` is touched ONCE to measure:
   - Simple Majority baseline (DummyClassifier)
   - Word-unigram TF-IDF + LogReg baseline
   - ML-only (char_wb + LogReg + Temp Scaling) — WITHOUT rules!
   - Full Cascade (Keyword rules + ML) — reported SEPARATELY!
   - Per-class P/R/F1, Confusion Matrix, ECE & Brier before vs after calibration
   - Abstention rate & accuracy on non-abstained predictions
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import numpy as np
from scipy.optimize import minimize_scalar
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)

from ml.categorizer import (
    DEFAULT_HIGH_THRESHOLD,
    DEFAULT_LOW_THRESHOLD,
    REPORT_PATH,
    TrainedBundle,
    save_bundle,
)
from ml.explainer import softmax
from ml.rules import match_keyword_rule
from ml.synthetic_data import CATEGORIES, generate_synthetic_corpus, split_by_merchant_three_way
from ml.text_normalizer import normalize_for_ml


def _expected_calibration_error(
    probs: np.ndarray, y_true_idx: np.ndarray, n_bins: int = 10
) -> float:
    confidences = np.max(probs, axis=1)
    predictions = np.argmax(probs, axis=1)
    accuracies = (predictions == y_true_idx).astype(np.float64)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for low, high in zip(edges[:-1], edges[1:], strict=True):
        mask = (confidences > low) & (confidences <= high)
        if np.any(mask):
            ece += (float(np.sum(mask)) / len(confidences)) * abs(
                float(np.mean(accuracies[mask])) - float(np.mean(confidences[mask]))
            )
    return float(ece)


def _multiclass_brier(probs: np.ndarray, y_true_idx: np.ndarray, n_classes: int) -> float:
    one_hot = np.zeros((len(y_true_idx), n_classes), dtype=np.float64)
    one_hot[np.arange(len(y_true_idx)), y_true_idx] = 1.0
    return float(np.mean(np.sum((probs - one_hot) ** 2, axis=1)))


def _fit_temperature(val_logits: np.ndarray, y_val_idx: np.ndarray) -> float:
    """Fit single scalar T > 0 on validation split logits by minimizing NLL."""

    def nll(temp: float) -> float:
        probs = softmax(val_logits / temp)
        picked = np.clip(probs[np.arange(len(y_val_idx)), y_val_idx], 1e-12, 1.0)
        return float(-np.mean(np.log(picked)))

    res = minimize_scalar(nll, bounds=(0.2, 5.0), method="bounded")
    return float(res.x)


def train_and_evaluate(*, save_artifacts: bool = True) -> dict[str, Any]:
    samples = generate_synthetic_corpus(samples_per_merchant=12, seed=42)
    train_s, val_s, test_s = split_by_merchant_three_way(samples, seed=42)

    X_train_raw = [normalize_for_ml(s.text) for s in train_s]
    y_train = [s.category_slug for s in train_s]
    X_val_raw = [normalize_for_ml(s.text) for s in val_s]
    y_val = [s.category_slug for s in val_s]
    X_test_raw = [normalize_for_ml(s.text) for s in test_s]
    y_test = [s.category_slug for s in test_s]

    # --- Primary ML model (char_wb 3–5 n-grams + LogisticRegression) ---
    vectorizer = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        min_df=2,
        sublinear_tf=True,
    )
    X_train = vectorizer.fit_transform(X_train_raw)
    X_val = vectorizer.transform(X_val_raw)
    X_test = vectorizer.transform(X_test_raw)

    clf = LogisticRegression(alpha=0.5, max_iter=2000, random_state=42)
    clf.fit(X_train, y_train)
    classes = list(clf.classes_)
    class_to_idx = {c: i for i, c in enumerate(classes)}
    y_val_idx = np.array([class_to_idx[y] for y in y_val])
    y_test_idx = np.array([class_to_idx[y] for y in y_test])

    # Fit temperature strictly on validation merchants (NEVER on test!).
    val_logits = np.asarray(clf.decision_function(X_val), dtype=np.float64)
    temperature = _fit_temperature(val_logits, y_val_idx)

    # --- Untouched Held-Out Test Set Evaluation ---
    test_logits = np.asarray(clf.decision_function(X_test), dtype=np.float64)
    test_probs_raw = softmax(test_logits)
    test_probs_cal = softmax(test_logits / temperature)
    y_pred_ml = [classes[int(i)] for i in np.argmax(test_probs_cal, axis=1)]

    # Simple Baseline 1: Most frequent class
    dummy = DummyClassifier(strategy="most_frequent")
    dummy.fit(X_train, y_train)
    y_pred_dummy = list(dummy.predict(X_test))

    # Simple Baseline 2: Word-level TF-IDF + LogisticRegression
    word_vec = TfidfVectorizer(analyzer="word", ngram_range=(1, 1), min_df=2)
    Xw_tr = word_vec.fit_transform(X_train_raw)
    Xw_te = word_vec.transform(X_test_raw)
    word_clf = LogisticRegression(alpha=0.5, max_iter=1000, random_state=42)
    word_clf.fit(Xw_tr, y_train)
    y_pred_word = list(word_clf.predict(Xw_te))

    bundle = TrainedBundle(
        vectorizer=vectorizer,
        classifier=clf,
        temperature=temperature,
        high_threshold=DEFAULT_HIGH_THRESHOLD,
        low_threshold=DEFAULT_LOW_THRESHOLD,
        version="0.3.0-synthetic",
    )

    # Full Cascade Evaluation (Keyword rules + ML, NO user rules) — separate from ML-only!
    y_pred_cascade: list[str] = []
    y_pred_ml_abstained: list[str] = []
    rule_hits = 0
    abstained_count = 0
    non_abstain_correct = 0
    non_abstain_total = 0

    for sample, raw_ml_pred, prob_row in zip(test_s, y_pred_ml, test_probs_cal, strict=True):
        top_prob = float(np.max(prob_row))
        if top_prob < DEFAULT_LOW_THRESHOLD:
            abstained_count += 1
            y_pred_ml_abstained.append("other")
        else:
            y_pred_ml_abstained.append(raw_ml_pred)
            non_abstain_total += 1
            if raw_ml_pred == sample.category_slug:
                non_abstain_correct += 1

        rule_res = match_keyword_rule(sample.text)
        if rule_res is not None:
            rule_hits += 1
            y_pred_cascade.append(rule_res.category_slug)
        else:
            y_pred_cascade.append(raw_ml_pred)

    labels = list(CATEGORIES)
    p_arr, r_arr, f1_arr, sup_arr = precision_recall_fscore_support(
        y_test, y_pred_ml, labels=labels, zero_division=0
    )
    per_class = [
        {
            "category_slug": lbl,
            "precision": round(float(p_arr[i]), 4),
            "recall": round(float(r_arr[i]), 4),
            "f1": round(float(f1_arr[i]), 4),
            "support": int(sup_arr[i]),
        }
        for i, lbl in enumerate(labels)
    ]

    cm = confusion_matrix(y_test, y_pred_ml, labels=labels)

    m_train = {s.merchant_key for s in train_s}
    m_val = {s.merchant_key for s in val_s}
    m_test = {s.merchant_key for s in test_s}

    report: dict[str, Any] = {
        "model_version": bundle.version,
        "generated_at": datetime.now(UTC).isoformat(),
        "algorithm": (
            "TfidfVectorizer(char_wb 3-5, sublinear_tf) + "
            "LogisticRegression(alpha=0.5) + Temperature Scaling"
        ),
        "split_strategy": (
            "StratifiedGroupKFold(5) by merchant_key (60% train / 20% val / 20% test)"
        ),
        "merchant_counts": {
            "train": len(m_train),
            "val": len(m_val),
            "test": len(m_test),
            "overlap_train_test": len(m_train & m_test),
            "overlap_val_test": len(m_val & m_test),
        },
        "sample_counts": {
            "train": len(train_s),
            "val": len(val_s),
            "test": len(test_s),
        },
        "calibration": {
            "method": "single_scalar_temperature_scaling",
            "temperature": round(temperature, 4),
            "ece_before": round(_expected_calibration_error(test_probs_raw, y_test_idx), 4),
            "ece_after": round(_expected_calibration_error(test_probs_cal, y_test_idx), 4),
            "brier_before": round(_multiclass_brier(test_probs_raw, y_test_idx, len(classes)), 4),
            "brier_after": round(_multiclass_brier(test_probs_cal, y_test_idx, len(classes)), 4),
        },
        "thresholds": {
            "high": DEFAULT_HIGH_THRESHOLD,
            "medium": DEFAULT_LOW_THRESHOLD,
        },
        "baselines": {
            "majority_dummy": {
                "accuracy": round(float(accuracy_score(y_test, y_pred_dummy)), 4),
                "macro_f1": round(
                    float(f1_score(y_test, y_pred_dummy, average="macro", zero_division=0)), 4
                ),
            },
            "word_tfidf_logreg": {
                "accuracy": round(float(accuracy_score(y_test, y_pred_word)), 4),
                "macro_f1": round(
                    float(f1_score(y_test, y_pred_word, average="macro", zero_division=0)), 4
                ),
            },
        },
        "ml_only_metrics": {
            "accuracy": round(float(accuracy_score(y_test, y_pred_ml)), 4),
            "macro_f1": round(
                float(f1_score(y_test, y_pred_ml, average="macro", zero_division=0)), 4
            ),
            "weighted_f1": round(
                float(f1_score(y_test, y_pred_ml, average="weighted", zero_division=0)), 4
            ),
            "abstention_rate": round(abstained_count / max(len(test_s), 1), 4),
            "accuracy_when_confident": round(non_abstain_correct / max(non_abstain_total, 1), 4),
        },
        "cascade_with_keyword_rules_metrics": {
            "accuracy": round(float(accuracy_score(y_test, y_pred_cascade)), 4),
            "macro_f1": round(
                float(f1_score(y_test, y_pred_cascade, average="macro", zero_division=0)), 4
            ),
            "keyword_rule_coverage": round(rule_hits / max(len(test_s), 1), 4),
        },
        "labels": labels,
        "per_class": per_class,
        "confusion_matrix": cm.tolist(),
        "limitations": [
            "Trained and evaluated ONLY on synthetic Indian transaction templates — "
            "synthetic results do NOT prove real-world bank statement accuracy.",
            "Categories with descriptive words in merchant names (e.g., 'Rent', 'Salary', "
            "'Bill', 'Transfer') score much higher on unseen merchants than opaque brand names "
            "(e.g., 'Zomato', 'Nykaa', 'Rapido', 'Zepto').",
            "P2P UPI transfers to people's names (e.g., 'RAHUL KUMAR@ybl') cannot reliably "
            "separate Rent vs Family & Friends vs Split Bills from text alone.",
            "Global base model never ingests private user corrections; personalization stays "
            "strictly per-user inside merchant_rules.",
        ],
    }

    if save_artifacts:
        save_bundle(bundle)
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def main() -> None:
    report = train_and_evaluate(save_artifacts=True)
    print(
        json.dumps(
            {
                "model_version": report["model_version"],
                "merchant_overlap": report["merchant_counts"]["overlap_train_test"],
                "temperature": report["calibration"]["temperature"],
                "baselines": report["baselines"],
                "ml_only": report["ml_only_metrics"],
                "cascade_with_rules": report["cascade_with_keyword_rules_metrics"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
