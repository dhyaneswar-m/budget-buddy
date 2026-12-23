"""Unusual spending detector using per-category Median & MAD (Spec §4.4).

Uses leave-one-out Median and Median Absolute Deviation (MAD) so a huge spike
does not distort its own baseline. Falls back cleanly when MAD == 0 (identical
past orders) or skips honestly when a category has < 4 past transactions.
"""

from __future__ import annotations

import statistics
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.core.money import format_inr
from app.core.time import BudgetCycle, today_ist
from app.models.entities import Transaction, User
from app.repositories.category_repository import CategoryRepository
from app.schemas.phase5 import AnomaliesListResponse, AnomalyItemResponse
from app.services.budget_service import resolve_user_cycle


def detect_anomalies_pure(
    cycle_txs: list[Transaction],
    history_txs: list[Transaction],
    cats_by_id: dict[str, tuple[str, str]],  # cat_id -> (name, color)
) -> AnomaliesListResponse:
    """Detect unusual expense amounts with exact additive Why components."""
    by_cat_hist: dict[str, list[Transaction]] = {}
    for tx in history_txs:
        if tx.tx_kind == "expense" and not tx.is_one_off:
            by_cat_hist.setdefault(tx.category_id or "other", []).append(tx)

    skipped_cats: list[str] = []
    seen_skipped: set[str] = set()
    items: list[AnomalyItemResponse] = []

    for tx in cycle_txs:
        if tx.tx_kind != "expense" or tx.is_anomaly_dismissed or tx.is_one_off:
            continue
        cat_key = tx.category_id or "other"
        cat_name, cat_color = cats_by_id.get(cat_key, ("Other", "#64748B"))

        # Leave-one-out baseline so the spike itself never pulls the median/MAD up.
        peers = [t.amount_paise for t in by_cat_hist.get(cat_key, []) if t.id != tx.id]
        if len(peers) < 4:
            if cat_name not in seen_skipped:
                seen_skipped.add(cat_name)
                skipped_cats.append(cat_name)
            continue

        median_val = int(statistics.median(peers))
        if median_val <= 0:
            continue
        abs_devs = [abs(p - median_val) for p in peers]
        mad_val = int(statistics.median(abs_devs))
        excess = tx.amount_paise - median_val
        ratio = round(tx.amount_paise / median_val, 1)

        if excess < 50_000 or ratio < 2.0:
            continue

        used_fallback = mad_val == 0
        if used_fallback:
            fallback_scale = max(int(median_val * 0.25), 50_000)
            if tx.amount_paise < median_val + 2 * fallback_scale:
                continue
            mod_z: float | None = None
            reason_note = (
                f"Past {cat_name} orders were nearly identical (MAD = ₹0), so a "
                f"fallback spread of {format_inr(fallback_scale)} (25% / ₹500 min) was used."
            )
        else:
            mod_z = round(0.6745 * excess / mad_val, 2)
            if mod_z < 3.5:
                continue
            reason_note = (
                f"Modified z-score is {mod_z} (threshold ≥ 3.5) using MAD = {format_inr(mad_val)}."
            )

        headline = (
            f"{format_inr(tx.amount_paise)} on {cat_name} is {ratio}× your typical "
            f"{format_inr(median_val)} order."
        )
        explanation = {
            "method": "median_mad_anomaly",
            "headline": headline,
            "formula": (
                f"{format_inr(median_val)} typical + {format_inr(excess)} above typical = "
                f"{format_inr(tx.amount_paise)} ({ratio}×)"
            ),
            "confidence": "high" if len(peers) >= 10 else "medium",
            "confidence_score": 0.85 if len(peers) >= 10 else 0.65,
            "data_sufficiency": "sufficient" if len(peers) >= 10 else "limited",
            "unit": "INR",
            "total_value": round(tx.amount_paise / 100, 2),
            "components": [
                {
                    "label": f"Typical {cat_name} order (median of {len(peers)})",
                    "value": round(median_val / 100, 2),
                    "direction": "positive",
                    "highlight_span": None,
                },
                {
                    "label": "Amount above typical",
                    "value": round(excess / 100, 2),
                    "direction": "negative",
                    "highlight_span": None,
                },
            ],
            "evidence": [
                {
                    "type": "peer_count",
                    "label": f"Compared against {len(peers)} past {cat_name} transaction(s)",
                    "ref_id": tx.id,
                }
            ],
            "caveats": [
                reason_note,
                "Mark as expected if this was an intentional one-off or group bill.",
            ],
        }

        items.append(
            AnomalyItemResponse(
                transaction_id=tx.id,
                tx_date=tx.tx_date,
                merchant_raw=tx.merchant_raw,
                category_id=tx.category_id,
                category_name=cat_name,
                category_color=cat_color,
                amount_paise=tx.amount_paise,
                typical_median_paise=median_val,
                mad_paise=mad_val,
                ratio_to_typical=ratio,
                modified_z_score=mod_z,
                used_fallback=used_fallback,
                headline=headline,
                explanation=explanation,
            )
        )

    items.sort(key=lambda a: a.amount_paise - a.typical_median_paise, reverse=True)
    return AnomaliesListResponse(items=items, skipped_low_history_categories=skipped_cats)


class AnomalyService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.categories = CategoryRepository(db)

    def detect_for_user(
        self,
        user: User,
        *,
        cycle: BudgetCycle | None = None,
        ref_date: date | None = None,
    ) -> AnomaliesListResponse:
        as_of = ref_date or today_ist()
        active_cycle = cycle or resolve_user_cycle(user, as_of)
        end_bound = min(as_of, active_cycle.end)
        history_txs = list(
            self.db.scalars(
                select(Transaction).where(
                    Transaction.user_id == user.id,
                    Transaction.deleted_at.is_(None),
                    Transaction.tx_kind == "expense",
                    Transaction.tx_date <= end_bound,
                )
            ).all()
        )
        cycle_txs = [t for t in history_txs if active_cycle.start <= t.tx_date <= end_bound]
        cats = {c.id: (c.name, c.color_hex) for c in self.categories.list_for_user(user.id)}
        return detect_anomalies_pure(cycle_txs, history_txs, cats)

    def dismiss_anomaly(self, user_id: str, tx_id: str) -> None:
        tx = self.db.scalar(
            select(Transaction).where(
                Transaction.user_id == user_id,
                Transaction.id == tx_id,
                Transaction.deleted_at.is_(None),
            )
        )
        if tx is None:
            raise NotFoundError("Transaction not found.")
        tx.is_anomaly_dismissed = True
        self.db.add(tx)
        self.db.commit()
