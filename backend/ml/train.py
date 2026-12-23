"""Training, validation-only selection, and fresh-unseen evaluation pipeline (v0.4.0).

Run from `backend/`:
    python -m ml.train --compare-old <path-to-old-v030-model.joblib>

Discipline enforced:
1. `MERCHANT_CATALOG` (375 merchants) splits by `merchant_key` into train (80%) / val (20%).
2. Hyperparameters (`ngram_range`, `alpha`) are chosen strictly on `val` macro-F1.
3. Temperature scalar `T` is fitted strictly on `val` logits (minimizing NLL).
4. `FRESH_UNSEEN_CATALOG` (75 brand-new merchants, 0% overlap with BOTH old v0.3.0
   and new v0.4.0 train/val) is evaluated ONCE at the end — for both the OLD model
   (with legacy v0.3.0 normalizer) and the NEW model (with UPI-wrapper stripping).
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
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
from ml.synthetic_data import (
    CATEGORIES,
    SyntheticSample,
    generate_fresh_unseen_test_set,
    generate_synthetic_corpus,
    split_train_val_by_merchant,
)
from ml.text_normalizer import normalize_for_ml, normalize_legacy_v030

# Small, transparent validation-only grid (never inspected against fresh test!).
VAL_GRID: tuple[tuple[tuple[int, int], float], ...] = (
    ((3, 5), 0.50),
    ((3, 5), 0.25),
    ((3, 5), 1.00),
    ((2, 4), 0.50),
    ((2, 5), 0.35),
)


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
    def nll(temp: float) -> float:
        probs = softmax(val_logits / temp)
        picked = np.clip(probs[np.arange(len(y_val_idx)), y_val_idx], 1e-12, 1.0)
        return float(-np.mean(np.log(picked)))

    res = minimize_scalar(nll, bounds=(0.2, 5.0), method="bounded")
    return float(res.x)


def _evaluate_model_on_set(
    *,
    vectorizer: TfidfVectorizer,
    classifier: LogisticRegression,
    temperature: float,
    samples: list[SyntheticSample],
    normalizer_fn: Any,
) -> dict[str, Any]:
    classes = list(classifier.classes_)
    class_to_idx = {c: i for i, c in enumerate(classes)}
    y_true = [s.category_slug for s in samples]
    y_true_idx = np.array([class_to_idx[y] for y in y_true])

    X_raw = [normalizer_fn(s.text) for s in samples]
    X_vec = vectorizer.transform(X_raw)
    raw_logits = np.asarray(classifier.decision_function(X_vec), dtype=np.float64)
    probs_raw = softmax(raw_logits)
    probs_cal = softmax(raw_logits / float(temperature))
    y_pred_ml = [str(classes[int(i)]) for i in np.argmax(probs_cal, axis=1)]

    y_pred_cascade: list[str] = []
    abstained = 0
    conf_correct = 0
    conf_total = 0
    rule_hits = 0

    for sample, pred_ml, prob_row in zip(samples, y_pred_ml, probs_cal, strict=True):
        top_prob = float(np.max(prob_row))
        if top_prob < DEFAULT_LOW_THRESHOLD:
            abstained += 1
        else:
            conf_total += 1
            if pred_ml == sample.category_slug:
                conf_correct += 1
        rule_res = match_keyword_rule(sample.text)
        if rule_res is not None:
            rule_hits += 1
            y_pred_cascade.append(rule_res.category_slug)
        else:
            y_pred_cascade.append(pred_ml)

    return {
        "y_pred_ml": y_pred_ml,
        "accuracy": round(float(accuracy_score(y_true, y_pred_ml)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred_ml, average="macro", zero_division=0)), 4),
        "weighted_f1": round(
            float(f1_score(y_true, y_pred_ml, average="weighted", zero_division=0)), 4
        ),
        "abstention_rate": round(abstained / max(len(samples), 1), 4),
        "accuracy_when_confident": round(conf_correct / max(conf_total, 1), 4),
        "ece_before": round(_expected_calibration_error(probs_raw, y_true_idx), 4),
        "ece_after": round(_expected_calibration_error(probs_cal, y_true_idx), 4),
        "brier_before": round(_multiclass_brier(probs_raw, y_true_idx, len(classes)), 4),
        "brier_after": round(_multiclass_brier(probs_cal, y_true_idx, len(classes)), 4),
        "cascade_accuracy": round(float(accuracy_score(y_true, y_pred_cascade)), 4),
        "cascade_macro_f1": round(
            float(f1_score(y_true, y_pred_cascade, average="macro", zero_division=0)), 4
        ),
        "keyword_rule_coverage": round(rule_hits / max(len(samples), 1), 4),
    }


def train_and_evaluate(
    *,
    save_artifacts: bool = True,
    compare_old_path: Path | None = None,
) -> dict[str, Any]:
    corpus = generate_synthetic_corpus(samples_per_merchant=10, seed=42)
    train_s, val_s = split_train_val_by_merchant(corpus, seed=42)
    fresh_test_s = generate_fresh_unseen_test_set(samples_per_merchant=8, seed=999)

    X_train_raw = [normalize_for_ml(s.text) for s in train_s]
    y_train = [s.category_slug for s in train_s]
    X_val_raw = [normalize_for_ml(s.text) for s in val_s]
    y_val = [s.category_slug for s in val_s]

    # --- Select hyperparameters STRICTLY on validation merchants ---
    best_val_f1 = -1.0
    best_cfg: tuple[tuple[int, int], float] = VAL_GRID[0]
    val_trials: list[dict[str, Any]] = []
    best_vec: TfidfVectorizer | None = None
    best_clf: LogisticRegression | None = None

    for ngram_range, alpha in VAL_GRID:
        vec = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=ngram_range,
            min_df=2,
            sublinear_tf=True,
        )
        X_tr = vec.fit_transform(X_train_raw)
        X_va = vec.transform(X_val_raw)
        clf = LogisticRegression(alpha=alpha, max_iter=2000, random_state=42)
        clf.fit(X_tr, y_train)
        pred_va = list(clf.predict(X_va))
        va_f1 = float(f1_score(y_val, pred_va, average="macro", zero_division=0))
        va_acc = float(accuracy_score(y_val, pred_va))
        val_trials.append(
            {
                "ngram_range": list(ngram_range),
                "alpha": alpha,
                "val_accuracy": round(va_acc, 4),
                "val_macro_f1": round(va_f1, 4),
            }
        )
        if va_f1 > best_val_f1:
            best_val_f1 = va_f1
            best_cfg = (ngram_range, alpha)
            best_vec = vec
            best_clf = clf

    assert best_vec is not None and best_clf is not None
    classes = list(best_clf.classes_)
    class_to_idx = {c: i for i, c in enumerate(classes)}
    y_val_idx = np.array([class_to_idx[y] for y in y_val])

    # Fit scalar temperature T strictly on validation logits.
    val_logits = np.asarray(
        best_clf.decision_function(best_vec.transform(X_val_raw)), dtype=np.float64
    )
    temperature = _fit_temperature(val_logits, y_val_idx)

    bundle = TrainedBundle(
        vectorizer=best_vec,
        classifier=best_clf,
        temperature=temperature,
        high_threshold=DEFAULT_HIGH_THRESHOLD,
        low_threshold=DEFAULT_LOW_THRESHOLD,
        version="0.4.0-synthetic",
    )

    # --- Evaluate ONCE on the fresh 75-merchant unseen benchmark ---
    new_eval = _evaluate_model_on_set(
        vectorizer=best_vec,
        classifier=best_clf,
        temperature=temperature,
        samples=fresh_test_s,
        normalizer_fn=normalize_for_ml,
    )
    y_fresh = [s.category_slug for s in fresh_test_s]

    # Baselines fitted on same train split and evaluated on same fresh unseen test set.
    dummy = DummyClassifier(strategy="most_frequent")
    dummy.fit(best_vec.transform(X_train_raw), y_train)
    y_pred_dummy = list(
        dummy.predict(best_vec.transform([normalize_for_ml(s.text) for s in fresh_test_s]))
    )

    word_vec = TfidfVectorizer(analyzer="word", ngram_range=(1, 1), min_df=2)
    Xw_tr = word_vec.fit_transform(X_train_raw)
    Xw_te = word_vec.transform([normalize_for_ml(s.text) for s in fresh_test_s])
    word_clf = LogisticRegression(alpha=best_cfg[1], max_iter=1000, random_state=42)
    word_clf.fit(Xw_tr, y_train)
    y_pred_word = list(word_clf.predict(Xw_te))

    comparison_vs_previous: dict[str, Any] | None = None
    if compare_old_path is not None and compare_old_path.exists():
        old_raw: dict[str, Any] = joblib.load(compare_old_path)
        old_eval = _evaluate_model_on_set(
            vectorizer=old_raw["vectorizer"],
            classifier=old_raw["classifier"],
            temperature=float(old_raw["temperature"]),
            samples=fresh_test_s,
            normalizer_fn=normalize_legacy_v030,
        )
        comparison_vs_previous = {
            "evaluation_set": (
                "fresh_unseen_75_merchants (0% overlap with v0.3.0 & v0.4.0 train/val)"
            ),
            "previous_version": str(old_raw.get("version", "0.3.0-synthetic")),
            "previous_ml_only": {
                "accuracy": old_eval["accuracy"],
                "macro_f1": old_eval["macro_f1"],
                "abstention_rate": old_eval["abstention_rate"],
                "accuracy_when_confident": old_eval["accuracy_when_confident"],
                "ece_after": old_eval["ece_after"],
            },
            "new_ml_only": {
                "accuracy": new_eval["accuracy"],
                "macro_f1": new_eval["macro_f1"],
                "abstention_rate": new_eval["abstention_rate"],
                "accuracy_when_confident": new_eval["accuracy_when_confident"],
                "ece_after": new_eval["ece_after"],
            },
            "previous_cascade_accuracy": old_eval["cascade_accuracy"],
            "new_cascade_accuracy": new_eval["cascade_accuracy"],
            "delta_accuracy": round(new_eval["accuracy"] - old_eval["accuracy"], 4),
            "delta_macro_f1": round(new_eval["macro_f1"] - old_eval["macro_f1"], 4),
        }

    labels = list(CATEGORIES)
    p_arr, r_arr, f1_arr, sup_arr = precision_recall_fscore_support(
        y_fresh, new_eval["y_pred_ml"], labels=labels, zero_division=0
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
    cm = confusion_matrix(y_fresh, new_eval["y_pred_ml"], labels=labels)

    m_train = {s.merchant_key for s in train_s}
    m_val = {s.merchant_key for s in val_s}
    m_fresh = {s.merchant_key for s in fresh_test_s}

    report: dict[str, Any] = {
        "model_version": bundle.version,
        "generated_at": datetime.now(UTC).isoformat(),
        "algorithm": (
            f"UPI-stripped TfidfVectorizer(char_wb {best_cfg[0][0]}-{best_cfg[0][1]}, "
            f"sublinear_tf) + LogisticRegression(alpha={best_cfg[1]}) + Temperature Scaling"
        ),
        "split_strategy": (
            "StratifiedGroupKFold(5) train/val on 375 merchants; "
            "final score on fresh 75-merchant unseen holdout"
        ),
        "validation_selection": {
            "selected_ngram_range": list(best_cfg[0]),
            "selected_alpha": best_cfg[1],
            "trials": val_trials,
        },
        "merchant_counts": {
            "train": len(m_train),
            "val": len(m_val),
            "test": len(m_fresh),
            "overlap_train_test": len(m_train & m_fresh),
            "overlap_val_test": len(m_val & m_fresh),
        },
        "sample_counts": {
            "train": len(train_s),
            "val": len(val_s),
            "test": len(fresh_test_s),
        },
        "calibration": {
            "method": "single_scalar_temperature_scaling",
            "temperature": round(temperature, 4),
            "ece_before": new_eval["ece_before"],
            "ece_after": new_eval["ece_after"],
            "brier_before": new_eval["brier_before"],
            "brier_after": new_eval["brier_after"],
        },
        "thresholds": {
            "high": DEFAULT_HIGH_THRESHOLD,
            "medium": DEFAULT_LOW_THRESHOLD,
        },
        "baselines": {
            "majority_dummy": {
                "accuracy": round(float(accuracy_score(y_fresh, y_pred_dummy)), 4),
                "macro_f1": round(
                    float(f1_score(y_fresh, y_pred_dummy, average="macro", zero_division=0)), 4
                ),
            },
            "word_tfidf_logreg": {
                "accuracy": round(float(accuracy_score(y_fresh, y_pred_word)), 4),
                "macro_f1": round(
                    float(f1_score(y_fresh, y_pred_word, average="macro", zero_division=0)), 4
                ),
            },
        },
        "ml_only_metrics": {
            "accuracy": new_eval["accuracy"],
            "macro_f1": new_eval["macro_f1"],
            "weighted_f1": new_eval["weighted_f1"],
            "abstention_rate": new_eval["abstention_rate"],
            "accuracy_when_confident": new_eval["accuracy_when_confident"],
        },
        "cascade_with_keyword_rules_metrics": {
            "accuracy": new_eval["cascade_accuracy"],
            "macro_f1": new_eval["cascade_macro_f1"],
            "keyword_rule_coverage": new_eval["keyword_rule_coverage"],
        },
        "comparison_vs_previous": comparison_vs_previous,
        "labels": labels,
        "per_class": per_class,
        "confusion_matrix": cm.tolist(),
        "limitations": [
            "Trained and evaluated ONLY on synthetic Indian transaction templates — "
            "synthetic results do NOT prove real-world bank statement accuracy.",
            "UPI handles (@paytm, @ybl) and rail wrappers (UPI, IMPS, /pay) are stripped "
            "before ML so the model avoids shortcutting on payment apps.",
            "Opaque unseen brand names without descriptive words remain hard to classify "
            "from text alone; low-confidence predictions ask the user instead of guessing.",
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
    parser = argparse.ArgumentParser()
    parser.add_argument("--compare-old", type=Path, default=None)
    args = parser.parse_args()
    report = train_and_evaluate(save_artifacts=True, compare_old_path=args.compare_old)
    print(
        json.dumps(
            {
                "model_version": report["model_version"],
                "validation_selected": report["validation_selection"]["selected_ngram_range"],
                "selected_alpha": report["validation_selection"]["selected_alpha"],
                "temperature": report["calibration"]["temperature"],
                "ml_only_fresh": report["ml_only_metrics"],
                "cascade_fresh": report["cascade_with_keyword_rules_metrics"],
                "comparison_vs_previous": report["comparison_vs_previous"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
