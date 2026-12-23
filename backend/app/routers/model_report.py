"""Honest ML model evaluation report endpoint (/api/v1/model-report)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from ml.categorizer import load_model_report

from app.core.errors import NotFoundError

router = APIRouter(tags=["model-report"])


@router.get("/model-report")
def get_model_report() -> dict[str, Any]:
    try:
        return load_model_report()
    except FileNotFoundError as exc:
        raise NotFoundError(str(exc), code="MODEL_NOT_TRAINED") from exc
