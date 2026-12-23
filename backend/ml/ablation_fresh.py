"""Zero-tuning ablation on the fresh 75-merchant unseen holdout.

Measures the saved `v0.4.0-synthetic` char n-gram model AND the Word TF-IDF
baseline (trained on the exact same `train` split, NO tuning, NO refitting of
the saved bundle) under two input modes:
  1. `merchant_name_only` — bank/UPI templates WITHOUT descriptive user notes
  2. `merchant_name_plus_note` — merchant name paired with a category note
  3. `bare_variant_only` — raw merchant name variant alone (no wrapper, no note)

Run from `backend/`:
    .venv\\Scripts\\python.exe -m ml.ablation_fresh
"""

from __future__ import annotations

import json
import random
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score

from ml.categorizer import DEFAULT_LOW_THRESHOLD, load_bundle
from ml.synthetic_data import (
    _CATEGORY_NOTES,
    _CITIES,
    CATEGORIES,
    FRESH_UNSEEN_CATALOG,
    SyntheticSample,
    generate_synthetic_corpus,
    split_train_val_by_merchant,
)
from ml.text_normalizer import normalize_for_ml

# Bank/UPI templates that do NOT include a user note.
_NO_NOTE_TEMPLATES: tuple[str, ...] = (
    "UPI-{name}-{num}@ybl",
    "UPI/{num}/{name}",
    "POS {num} {name} BLR",
    "IMPS/{num}/{name}/PAY",
    "{name} {city}",
    "ACH/{name}/{num}",
    "{name}",
)


def build_fresh_ablation_sets(seed: int = 999) -> dict[str, list[SyntheticSample]]:
    """Build matched evaluation sets from FRESH_UNSEEN_CATALOG (0% overlap)."""
    rng = random.Random(seed)  # noqa: S311 — reproducible evaluation seed
    name_only_wrapped: list[SyntheticSample] = []
    name_plus_note: list[SyntheticSample] = []
    bare_variant: list[SyntheticSample] = []

    for cat in CATEGORIES:
        notes = _CATEGORY_NOTES[cat]
        for merchant_key, variants in FRESH_UNSEEN_CATALOG[cat]:
            for v in variants:
                bare_variant.append(
                    SyntheticSample(text=v, category_slug=cat, merchant_key=merchant_key)
                )
            for _ in range(8):
                name = rng.choice(variants)
                tmpl = rng.choice(_NO_NOTE_TEMPLATES)
                num = str(rng.randint(1000, 999999))
                city = rng.choice(_CITIES)
                note = rng.choice(notes)
                raw_no_note = tmpl.format(name=name, num=num, city=city)
                raw_with_note = f"{name} - {note}"
                case_pick = rng.random()
                if case_pick < 0.35:
                    raw_no_note = raw_no_note.upper()
                    raw_with_note = raw_with_note.upper()
                elif case_pick < 0.65:
                    raw_no_note = raw_no_note.lower()
                    raw_with_note = raw_with_note.lower()
                name_only_wrapped.append(
                    SyntheticSample(text=raw_no_note, category_slug=cat, merchant_key=merchant_key)
                )
                name_plus_note.append(
                    SyntheticSample(
                        text=raw_with_note, category_slug=cat, merchant_key=merchant_key
                    )
                )

    return {
        "merchant_name_only_wrapped": name_only_wrapped,
        "merchant_name_plus_note": name_plus_note,
        "bare_variant_only": bare_variant,
    }


def _score_bundle(bundle: Any, samples: list[SyntheticSample]) -> dict[str, Any]:
    y_true = [s.category_slug for s in samples]
    probs = bundle.predict_proba_calibrated([s.text for s in samples])
    classes = list(bundle.classifier.classes_)
    y_pred = [str(classes[int(i)]) for i in np.argmax(probs, axis=1)]
    max_p = np.max(probs, axis=1)
    abstained = int(np.sum(max_p < DEFAULT_LOW_THRESHOLD))
    conf_mask = max_p >= DEFAULT_LOW_THRESHOLD
    conf_total = int(np.sum(conf_mask))
    conf_correct = int(
        sum(1 for ok, p, t in zip(conf_mask, y_pred, y_true, strict=True) if ok and p == t)
    )
    return {
        "samples": len(samples),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "abstention_rate": round(abstained / max(len(samples), 1), 4),
        "accuracy_when_confident": round(conf_correct / max(conf_total, 1), 4),
    }


def _score_word_baseline(
    word_vec: TfidfVectorizer,
    word_clf: LogisticRegression,
    samples: list[SyntheticSample],
) -> dict[str, Any]:
    y_true = [s.category_slug for s in samples]
    X_te = word_vec.transform([normalize_for_ml(s.text) for s in samples])
    y_pred = list(word_clf.predict(X_te))
    return {
        "samples": len(samples),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
    }


def run_ablation() -> dict[str, Any]:
    # Load frozen v0.4.0 bundle (SHA-256 verified, zero retraining or tuning).
    bundle = load_bundle()

    # Exact same train split & Word TF-IDF baseline configuration as train.py.
    corpus = generate_synthetic_corpus(samples_per_merchant=10, seed=42)
    train_s, _val_s = split_train_val_by_merchant(corpus, seed=42)
    X_train_raw = [normalize_for_ml(s.text) for s in train_s]
    y_train = [s.category_slug for s in train_s]

    word_vec = TfidfVectorizer(analyzer="word", ngram_range=(1, 1), min_df=2)
    Xw_tr = word_vec.fit_transform(X_train_raw)
    word_clf = LogisticRegression(alpha=0.35, max_iter=1000, random_state=42)
    word_clf.fit(Xw_tr, y_train)

    eval_sets = build_fresh_ablation_sets(seed=999)
    results: dict[str, Any] = {
        "model_version": bundle.version,
        "note": "Zero tuning / zero retraining. Frozen v0.4.0 bundle vs Word TF-IDF baseline.",
        "sets": {},
    }
    for name, samples in eval_sets.items():
        results["sets"][name] = {
            "char_ngram_model": _score_bundle(bundle, samples),
            "word_tfidf_baseline": _score_word_baseline(word_vec, word_clf, samples),
        }
    return results


if __name__ == "__main__":
    print(json.dumps(run_ablation(), indent=2))
