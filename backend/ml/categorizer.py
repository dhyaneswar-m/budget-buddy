"""Calibrated TF-IDF char n-gram + Logistic Regression categorizer.

Handles:
- Loading & SHA-256 verification of the saved model artifact
- Single-text prediction with exact temperature-scaled probability & explanation
- Confidence banding (High / Medium / Low -> abstains to 'other' and asks user)
- Re-checking probability identity directly from the linear model weights
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from ml.explainer import build_ml_explanation, softmax
from ml.text_normalizer import normalize_for_ml
from ml.types import ConfidenceBand, PredictionResult

ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"
MODEL_PATH = ARTIFACTS_DIR / "model.joblib"
HASH_PATH = ARTIFACTS_DIR / "model.sha256"
REPORT_PATH = ARTIFACTS_DIR / "model_report.json"

DEFAULT_HIGH_THRESHOLD = 0.70
DEFAULT_LOW_THRESHOLD = 0.45


@dataclass(frozen=True, slots=True)
class TrainedBundle:
    vectorizer: TfidfVectorizer
    classifier: LogisticRegression
    temperature: float
    high_threshold: float
    low_threshold: float
    version: str

    def predict_proba_calibrated(self, texts: list[str]) -> np.ndarray:
        cleaned = [normalize_for_ml(t) for t in texts]
        vec = self.vectorizer.transform(cleaned)
        raw_logits = np.asarray(self.classifier.decision_function(vec), dtype=np.float64)
        scaled = raw_logits / float(self.temperature)
        return softmax(scaled)

    def predict_one(self, raw_text: str) -> PredictionResult:
        """Predict category + exact calibrated explanation for a single merchant string."""
        normalized = normalize_for_ml(raw_text)
        vec = self.vectorizer.transform([normalized])
        matched_features = int(vec.nnz)
        probs = self.predict_proba_calibrated([raw_text])[0]
        top_idx = int(np.argmax(probs))
        top_prob = float(probs[top_idx])
        top_class = str(self.classifier.classes_[top_idx])

        # Out-of-vocabulary safety guard: if fewer than 3 known character n-grams match
        # a non-trivial string (e.g. random letters "QXZVPLMK"), abstain instead of
        # letting a single stray bigram like "k·" force a confident-looking guess.
        is_oov = len(normalized) >= 4 and matched_features < 3

        if is_oov or top_prob < self.low_threshold:
            band: ConfidenceBand = "low"
            abstained = True
        elif top_prob >= self.high_threshold:
            band = "high"
            abstained = False
        else:
            band = "medium"
            abstained = False

        explanation, _ = build_ml_explanation(
            raw_text=raw_text,
            vectorizer=self.vectorizer,
            classifier=self.classifier,
            temperature=self.temperature,
            target_class_slug=top_class,
            confidence_band=band,
            high_threshold=self.high_threshold,
            low_threshold=self.low_threshold,
            abstained=abstained,
        )
        if is_oov:
            explanation.caveats.append(
                f"Only {matched_features} known character pattern(s) matched — "
                "too sparse to guess reliably."
            )

        # Low-confidence predictions MUST ask the user instead of guessing.
        if abstained:
            return PredictionResult(
                category_slug="other",
                source="fallback_other",
                confidence=round(top_prob, 6),
                confidence_band="low",
                needs_review=True,
                explanation=explanation,
                suggested_category_slug=top_class,
            )

        return PredictionResult(
            category_slug=top_class,
            source="ml_model",
            confidence=round(top_prob, 6),
            confidence_band=band,
            needs_review=False,
            explanation=explanation,
            suggested_category_slug=top_class,
        )


def compute_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_bundle(
    bundle: TrainedBundle, *, model_path: Path = MODEL_PATH, hash_path: Path = HASH_PATH
) -> None:
    model_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "vectorizer": bundle.vectorizer,
        "classifier": bundle.classifier,
        "temperature": bundle.temperature,
        "high_threshold": bundle.high_threshold,
        "low_threshold": bundle.low_threshold,
        "version": bundle.version,
    }
    joblib.dump(payload, model_path)
    hash_path.write_text(compute_sha256(model_path), encoding="utf-8")


def load_bundle(*, model_path: Path = MODEL_PATH, hash_path: Path = HASH_PATH) -> TrainedBundle:
    """Load model artifact ONLY after verifying its SHA-256 digest."""
    if not model_path.exists() or not hash_path.exists():
        raise FileNotFoundError(
            "ML model artifact not found. Run `python -m ml.train` inside backend/ first."
        )
    expected = hash_path.read_text(encoding="utf-8").strip().lower()
    actual = compute_sha256(model_path).lower()
    if actual != expected:
        raise ValueError("ML model artifact SHA-256 mismatch — refusing to load tampered file.")
    raw: dict[str, Any] = joblib.load(model_path)
    return TrainedBundle(
        vectorizer=raw["vectorizer"],
        classifier=raw["classifier"],
        temperature=float(raw["temperature"]),
        high_threshold=float(raw["high_threshold"]),
        low_threshold=float(raw["low_threshold"]),
        version=str(raw["version"]),
    )


def load_model_report(*, report_path: Path = REPORT_PATH) -> dict[str, Any]:
    if not report_path.exists():
        raise FileNotFoundError("Model report JSON not found. Run `python -m ml.train`.")
    data: dict[str, Any] = json.loads(report_path.read_text(encoding="utf-8"))
    return data
