"""Recurring payment detection & authoritative 'still due this cycle' math.

Key invariant (shared by Safe-to-Spend AND Forecast):
If a confirmed recurring payment has already been paid during the active budget
cycle, its `still_due_this_cycle_paise` MUST be ₹0 — never double-counted!
"""

from __future__ import annotations

import calendar
import statistics
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationAppError
from app.core.money import format_inr
from app.core.time import BudgetCycle, today_ist
from app.models.entities import Category, RecurringPayment, Transaction, User
from app.repositories.category_repository import CategoryRepository
from app.schemas.phase5 import (
    RecurringCadence,
    RecurringListResponse,
    RecurringPaymentResponse,
    RecurringStatus,
)

# Cadence detection bands (in days).
_CADENCE_BANDS: tuple[tuple[RecurringCadence, int, int, int, int], ...] = (
    # (cadence, min_gap, max_gap, nominal_days, periods_per_year)
    ("weekly", 6, 8, 7, 52),
    ("biweekly", 12, 16, 14, 26),
    ("monthly", 26, 35, 30, 12),
    ("quarterly", 82, 100, 91, 4),
    ("yearly", 350, 380, 365, 1),
)
_ANNUAL_FACTOR: dict[str, int] = {
    "weekly": 52,
    "biweekly": 26,
    "monthly": 12,
    "quarterly": 4,
    "yearly": 1,
}


def _add_months_clamped(anchor: date, months: int) -> date:
    total = anchor.year * 12 + (anchor.month - 1) + months
    y, m0 = divmod(total, 12)
    m = m0 + 1
    last_day = calendar.monthrange(y, m)[1]
    return date(y, m, min(anchor.day, last_day))


def advance_due_date(anchor: date, cadence: str) -> date:
    if cadence == "weekly":
        return anchor + timedelta(days=7)
    if cadence == "biweekly":
        return anchor + timedelta(days=14)
    if cadence == "monthly":
        return _add_months_clamped(anchor, 1)
    if cadence == "quarterly":
        return _add_months_clamped(anchor, 3)
    return _add_months_clamped(anchor, 12)


def _match_cadence(median_gap: float) -> tuple[RecurringCadence, int, int] | None:
    for cadence, lo, hi, nominal, factor in _CADENCE_BANDS:
        if lo <= median_gap <= hi:
            return cadence, nominal, factor
    return None


def _tx_matches_recurring(tx: Transaction, rec: RecurringPayment) -> bool:
    """True if `tx` is a payment fulfilling recurring obligation `rec`."""
    if tx.recurring_id == rec.id:
        return True
    tx_norm = (tx.merchant_normalized or "").strip().lower()
    rec_norm = (rec.merchant_normalized or "").strip().lower()
    if not tx_norm or not rec_norm:
        return False
    merchant_match = tx_norm == rec_norm or rec_norm in tx_norm or tx_norm in rec_norm
    if not merchant_match:
        return False
    tol_pct = max(float(rec.amount_tolerance_pct), 0.20)
    tol_paise = max(int(rec.expected_amount_paise * tol_pct), 10_000)  # min ₹100
    return abs(tx.amount_paise - rec.expected_amount_paise) <= tol_paise


@dataclass(frozen=True, slots=True)
class RecurringDueStatus:
    recurring: RecurringPayment
    already_paid_this_cycle: bool
    still_due_paise: int
    matched_tx_date: date | None


def evaluate_recurring_due_for_cycle(
    confirmed_items: list[RecurringPayment],
    cycle_debits: list[Transaction],
    cycle: BudgetCycle,
    *,
    paused_ids: set[str] | None = None,
) -> tuple[list[RecurringDueStatus], int]:
    """Single source of truth for whether each confirmed recurring bill is still due.

    Used identically by `budget_service.get_cycle_totals()` (Safe-to-Spend & Dashboard)
    and `forecast_service.compute_cycle_forecast()` (Forecast & What-If).
    """
    paused = paused_ids or set()
    statuses: list[RecurringDueStatus] = []
    total_due = 0

    for rec in confirmed_items:
        if rec.id in paused:
            statuses.append(
                RecurringDueStatus(
                    recurring=rec,
                    already_paid_this_cycle=False,
                    still_due_paise=0,
                    matched_tx_date=None,
                )
            )
            continue

        # Check actual expense debit transactions already recorded inside this budget cycle.
        # SIPs/savings and own-account transfers NEVER count as recurring bills.
        matching_txs = [
            tx
            for tx in cycle_debits
            if tx.tx_kind == "expense"
            and cycle.start <= tx.tx_date <= cycle.end
            and _tx_matches_recurring(tx, rec)
        ]
        if rec.cadence in {"weekly", "biweekly"}:
            step = 7 if rec.cadence == "weekly" else 14
            expected_dates: list[date] = []
            # Walk expected dates inside [cycle.start, cycle.end] anchored to cadence.
            cursor = rec.next_expected_date
            while cursor - timedelta(days=step) >= cycle.start:
                cursor -= timedelta(days=step)
            while cursor <= cycle.end:
                if cursor >= cycle.start:
                    expected_dates.append(cursor)
                cursor += timedelta(days=step)
            unpaid_slots = max(0, len(expected_dates) - len(matching_txs))
            still_due = unpaid_slots * rec.expected_amount_paise
            paid_flag = len(expected_dates) > 0 and unpaid_slots == 0
            matched_date = max((t.tx_date for t in matching_txs), default=None)
        else:
            # Monthly / quarterly / yearly: paid once in the cycle => still due MUST be ₹0.
            paid_by_tx = len(matching_txs) > 0
            paid_by_record = cycle.start <= rec.last_paid_date <= cycle.end
            due_in_cycle = cycle.start <= rec.next_expected_date <= cycle.end
            # A monthly bill is relevant every cycle even if next_expected_date already shifted
            # past cycle.end (in which case paid_by_record is True -> ₹0!).
            if paid_by_tx or paid_by_record:
                still_due = 0
                paid_flag = True
                matched_date = max(
                    (t.tx_date for t in matching_txs),
                    default=rec.last_paid_date if paid_by_record else None,
                )
            elif due_in_cycle or rec.cadence == "monthly":
                still_due = rec.expected_amount_paise
                paid_flag = False
                matched_date = None
            else:
                still_due = 0
                paid_flag = False
                matched_date = None

        total_due += still_due
        statuses.append(
            RecurringDueStatus(
                recurring=rec,
                already_paid_this_cycle=paid_flag,
                still_due_paise=still_due,
                matched_tx_date=matched_date,
            )
        )

    return statuses, total_due


def load_cycle_debits_for_recurring(
    db: Session,
    user_id: str,
    cycle: BudgetCycle,
    as_of: date,
) -> list[Transaction]:
    end_bound = min(as_of, cycle.end)
    return list(
        db.scalars(
            select(Transaction).where(
                Transaction.user_id == user_id,
                Transaction.deleted_at.is_(None),
                Transaction.direction == "debit",
                # Strictly expense rows — SIPs/savings & transfers are NOT bills.
                Transaction.tx_kind == "expense",
                Transaction.tx_date >= cycle.start,
                Transaction.tx_date <= end_bound,
            )
        ).all()
    )


def _is_non_bill_category(rec: RecurringPayment, cats_by_id: dict[str, Category]) -> bool:
    if not rec.category_id:
        return False
    cat = cats_by_id.get(rec.category_id)
    return cat is not None and cat.category_type in {"savings", "transfer", "income"}


def get_confirmed_recurring_for_user(db: Session, user_id: str) -> list[RecurringPayment]:
    rows = list(
        db.scalars(
            select(RecurringPayment).where(
                RecurringPayment.user_id == user_id,
                RecurringPayment.status == "confirmed",
            )
        ).all()
    )
    if not rows:
        return []
    cats_by_id = {c.id: c for c in CategoryRepository(db).list_for_user(user_id)}
    # Defense-in-depth: never let a savings/SIP or transfer row double-count in still_due.
    return [r for r in rows if not _is_non_bill_category(r, cats_by_id)]


def build_recurring_explanation(
    rec: RecurringPayment,
    due_status: RecurringDueStatus,
) -> dict[str, Any]:
    ev = rec.evidence_json or {}
    occurrences = int(ev.get("occurrence_count", 0))
    median_gap = ev.get("median_gap_days", rec.interval_days)
    annual = rec.annual_cost_paise
    factor = _ANNUAL_FACTOR.get(rec.cadence, 12)
    paid_note = (
        f"Already paid this cycle on {due_status.matched_tx_date.isoformat()} — "
        "NOT counted again in safe-to-spend or forecast."
        if due_status.already_paid_this_cycle and due_status.matched_tx_date
        else (
            "Already paid this cycle — NOT counted again in safe-to-spend or forecast."
            if due_status.already_paid_this_cycle
            else f"Expected due {rec.next_expected_date.isoformat()}."
        )
    )
    return {
        "method": "recurring_cadence_detector",
        "headline": (
            f"{rec.merchant_display}: {format_inr(rec.expected_amount_paise)} {rec.cadence} "
            f"({format_inr(annual)}/yr). {paid_note}"
        ),
        "formula": (
            f"{format_inr(rec.expected_amount_paise)} × {factor}/yr = {format_inr(annual)}/yr "
            f"(median gap {median_gap} days across {occurrences} payment(s))"
        ),
        "confidence": "high" if occurrences >= 4 else "medium",
        "confidence_score": 0.9 if occurrences >= 4 else 0.72,
        "data_sufficiency": "sufficient" if occurrences >= 3 else "limited",
        "unit": "INR",
        "total_value": round(annual / 100, 2),
        "components": [
            {
                "label": f"Single {rec.cadence} payment",
                "value": round(rec.expected_amount_paise / 100, 2),
                "direction": "positive",
                "highlight_span": None,
            },
            {
                "label": f"Remaining {max(0, factor - 1)} payment(s) in a year",
                "value": round((annual - rec.expected_amount_paise) / 100, 2),
                "direction": "positive",
                "highlight_span": None,
            },
        ],
        "evidence": [
            {"type": "dates", "label": ", ".join(ev.get("dates", [])[-5:]), "ref_id": rec.id},
        ],
        "caveats": [
            "Only CONFIRMED recurring payments enter safe-to-spend and month-end forecast.",
            paid_note,
        ],
    }


def _to_recurring_response(
    due_status: RecurringDueStatus,
    cats_by_id: dict[str, Category],
) -> RecurringPaymentResponse:
    rec = due_status.recurring
    cat = cats_by_id.get(rec.category_id or "")
    cadence: RecurringCadence = (
        rec.cadence  # type: ignore[assignment]
        if rec.cadence in _ANNUAL_FACTOR
        else "monthly"
    )
    status_val: RecurringStatus = (
        rec.status  # type: ignore[assignment]
        if rec.status in {"suggested", "confirmed", "rejected"}
        else "suggested"
    )
    return RecurringPaymentResponse(
        id=rec.id,
        category_id=rec.category_id,
        category_name=cat.name if cat else "Other",
        category_color=cat.color_hex if cat else "#64748B",
        merchant_display=rec.merchant_display,
        merchant_normalized=rec.merchant_normalized,
        expected_amount_paise=rec.expected_amount_paise,
        cadence=cadence,
        interval_days=rec.interval_days,
        last_paid_date=rec.last_paid_date,
        next_expected_date=rec.next_expected_date,
        annual_cost_paise=rec.annual_cost_paise,
        status=status_val,
        already_paid_this_cycle=due_status.already_paid_this_cycle,
        still_due_this_cycle_paise=due_status.still_due_paise,
        evidence_json=rec.evidence_json,
        explanation_json=build_recurring_explanation(rec, due_status),
    )


class RecurringService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.categories = CategoryRepository(db)

    def detect_and_upsert(self, user_id: str) -> int:
        """Detect regular bills from historical debits without overwriting user decisions."""
        txs = list(
            self.db.scalars(
                select(Transaction)
                .where(
                    Transaction.user_id == user_id,
                    Transaction.deleted_at.is_(None),
                    Transaction.direction == "debit",
                    # SIPs/savings & own transfers must NEVER be detected as bills/subscriptions.
                    Transaction.tx_kind == "expense",
                    Transaction.is_one_off.is_(False),
                )
                .order_by(Transaction.tx_date.asc())
            ).all()
        )
        groups: dict[str, list[Transaction]] = {}
        for tx in txs:
            key = (tx.merchant_normalized or "").strip().lower()
            if key:
                groups.setdefault(key, []).append(tx)

        existing_rows = list(
            self.db.scalars(
                select(RecurringPayment).where(RecurringPayment.user_id == user_id)
            ).all()
        )
        existing_by_key = {(r.merchant_normalized, r.cadence): r for r in existing_rows}

        newly_created = 0
        for merchant_norm, items in groups.items():
            # Deduplicate same-day payments for cadence gap analysis.
            by_date: dict[date, list[Transaction]] = {}
            for t in items:
                by_date.setdefault(t.tx_date, []).append(t)
            unique_dates = sorted(by_date.keys())
            if len(unique_dates) < 2:
                continue

            gaps = [
                (unique_dates[i] - unique_dates[i - 1]).days for i in range(1, len(unique_dates))
            ]
            median_gap = float(statistics.median(gaps))
            matched = _match_cadence(median_gap)
            if matched is None:
                continue
            cadence, nominal_days, annual_factor = matched

            min_required = 2 if cadence in {"quarterly", "yearly"} else 3
            if len(unique_dates) < min_required:
                continue

            max_gap_dev = max(3.0, median_gap * 0.22)
            if any(abs(g - median_gap) > max_gap_dev for g in gaps):
                continue

            amounts = [t.amount_paise for t in items]
            median_amt = int(statistics.median(amounts))
            if median_amt <= 0:
                continue
            max_rel_dev = max(abs(a - median_amt) / median_amt for a in amounts)
            if max_rel_dev > 0.25:
                continue

            last_tx = max(items, key=lambda t: t.tx_date)
            next_due = advance_due_date(last_tx.tx_date, cadence)
            annual_cost = median_amt * annual_factor
            evidence: dict[str, Any] = {
                "occurrence_count": len(unique_dates),
                "dates": [d.isoformat() for d in unique_dates[-6:]],
                "amounts_paise": amounts[-6:],
                "gap_days": gaps[-5:],
                "median_gap_days": round(median_gap, 1),
                "max_amount_deviation_pct": round(max_rel_dev * 100, 1),
            }

            existing = existing_by_key.get((merchant_norm, cadence))
            if existing is not None:
                # Preserve user's confirmed/rejected status — only refresh evidence & dates.
                existing.expected_amount_paise = median_amt
                existing.annual_cost_paise = annual_cost
                existing.last_paid_date = last_tx.tx_date
                existing.next_expected_date = next_due
                existing.evidence_json = evidence
                existing.category_id = last_tx.category_id or existing.category_id
                self.db.add(existing)
            else:
                self.db.add(
                    RecurringPayment(
                        user_id=user_id,
                        category_id=last_tx.category_id,
                        merchant_display=last_tx.merchant_raw[:120],
                        merchant_normalized=merchant_norm[:120],
                        expected_amount_paise=median_amt,
                        amount_tolerance_pct=0.20 if max_rel_dev > 0.10 else 0.10,
                        cadence=cadence,
                        interval_days=nominal_days,
                        last_paid_date=last_tx.tx_date,
                        next_expected_date=next_due,
                        annual_cost_paise=annual_cost,
                        status="suggested",
                        evidence_json=evidence,
                    )
                )
                newly_created += 1

        self.db.commit()
        return newly_created

    def list_overview(
        self,
        user: User,
        *,
        cycle: BudgetCycle,
        ref_date: date | None = None,
        newly_detected_count: int = 0,
    ) -> RecurringListResponse:
        from app.schemas.auth import CycleSummary

        as_of = ref_date or today_ist()
        rows = list(
            self.db.scalars(
                select(RecurringPayment)
                .where(RecurringPayment.user_id == user.id)
                .order_by(RecurringPayment.status.asc(), RecurringPayment.annual_cost_paise.desc())
            ).all()
        )
        cats_by_id = {c.id: c for c in self.categories.list_for_user(user.id)}
        # Exclude any legacy savings/transfer/income rows so SIPs never show as bills.
        bill_rows = [r for r in rows if not _is_non_bill_category(r, cats_by_id)]
        cycle_debits = load_cycle_debits_for_recurring(self.db, user.id, cycle, as_of)
        statuses, _ = evaluate_recurring_due_for_cycle(bill_rows, cycle_debits, cycle)

        items = [_to_recurring_response(s, cats_by_id) for s in statuses]
        confirmed = [it for it in items if it.status == "confirmed"]
        still_due = sum(it.still_due_this_cycle_paise for it in confirmed)
        annual_total = sum(it.annual_cost_paise for it in confirmed)
        monthly_eq = annual_total // 12
        suggested_count = sum(1 for it in items if it.status == "suggested")

        return RecurringListResponse(
            cycle=CycleSummary(
                start=cycle.start.isoformat(),
                end=cycle.end.isoformat(),
                mode=cycle.mode,
                income_day=cycle.income_day,
                total_days=cycle.total_days,
                days_elapsed=cycle.days_elapsed,
                days_remaining_incl_today=cycle.days_remaining_incl_today,
                cycle_key=cycle.cycle_key,
                label=cycle.label,
            ),
            items=items,
            confirmed_still_due_paise=still_due,
            confirmed_monthly_equivalent_paise=monthly_eq,
            confirmed_annual_total_paise=annual_total,
            suggested_count=suggested_count,
            newly_detected_count=newly_detected_count,
        )

    def update_status(
        self,
        user: User,
        rec_id: str,
        new_status: str,
        *,
        cycle: BudgetCycle,
    ) -> RecurringPaymentResponse:
        rec = self.db.scalar(
            select(RecurringPayment).where(
                RecurringPayment.user_id == user.id,
                RecurringPayment.id == rec_id,
            )
        )
        if rec is None:
            raise NotFoundError("Recurring payment not found.")
        cats_by_id = {c.id: c for c in self.categories.list_for_user(user.id)}
        if new_status == "confirmed" and _is_non_bill_category(rec, cats_by_id):
            raise ValidationAppError(
                "SIPs and savings transfers are tracked separately from bills and subscriptions."
            )
        rec.status = new_status
        self.db.add(rec)
        self.db.commit()

        as_of = today_ist()
        cycle_debits = load_cycle_debits_for_recurring(self.db, user.id, cycle, as_of)
        statuses, _ = evaluate_recurring_due_for_cycle([rec], cycle_debits, cycle)
        return _to_recurring_response(statuses[0], cats_by_id)
