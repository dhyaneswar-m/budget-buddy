"""User data export endpoints (CSV with formula-injection protection + JSON)."""

from __future__ import annotations

import csv
import io
import json
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.entities import (
    Account,
    Budget,
    Category,
    Goal,
    Insight,
    MerchantRule,
    RecurringPayment,
    Transaction,
)
from app.routers.deps import get_current_context
from app.services.auth_service import AuthenticatedContext

router = APIRouter(tags=["export"])

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: str | int | float | bool | None) -> str:
    """Neutralize spreadsheet formula injection (CWE-1236) in exported CSV cells."""
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in _FORMULA_PREFIXES:
        return f"'{text}"
    return text


@router.get("/export")
def export_user_data(
    fmt: Literal["csv", "json"] = Query(default="csv", alias="format"),
    ctx: AuthenticatedContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> Response:
    uid = ctx.user.id
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.user_id == uid)).all()}
    accts = {a.id: a for a in db.scalars(select(Account).where(Account.user_id == uid)).all()}
    txs = list(
        db.scalars(
            select(Transaction)
            .where(Transaction.user_id == uid, Transaction.deleted_at.is_(None))
            .order_by(Transaction.tx_date.desc(), Transaction.id.desc())
        ).all()
    )

    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "date",
                "merchant",
                "amount_inr",
                "direction",
                "kind",
                "category",
                "account",
                "bank_ref",
                "note",
                "source",
                "needs_review",
            ]
        )
        for tx in txs:
            cat_name = cats[tx.category_id].name if tx.category_id in cats else "Other"
            acct_name = accts[tx.account_id].name if tx.account_id in accts else ""
            writer.writerow(
                [
                    tx.tx_date.isoformat(),
                    sanitize_csv_cell(tx.merchant_raw),
                    f"{tx.amount_paise / 100:.2f}",
                    tx.direction,
                    tx.tx_kind,
                    sanitize_csv_cell(cat_name),
                    sanitize_csv_cell(acct_name),
                    sanitize_csv_cell(tx.bank_ref),
                    sanitize_csv_cell(tx.note),
                    tx.source,
                    "yes" if tx.needs_review else "no",
                ]
            )
        return Response(
            content=buf.getvalue().encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="budget-buddy-transactions.csv"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    budgets = list(db.scalars(select(Budget).where(Budget.user_id == uid)).all())
    goals = list(db.scalars(select(Goal).where(Goal.user_id == uid)).all())
    recurring = list(
        db.scalars(select(RecurringPayment).where(RecurringPayment.user_id == uid)).all()
    )
    rules = list(db.scalars(select(MerchantRule).where(MerchantRule.user_id == uid)).all())
    insights = list(db.scalars(select(Insight).where(Insight.user_id == uid)).all())

    payload = {
        "user": {
            "email": ctx.user.email,
            "display_name": ctx.user.display_name,
            "monthly_income_paise": ctx.user.monthly_income_paise,
            "income_day": ctx.user.income_day,
            "budget_cycle_mode": ctx.user.budget_cycle_mode,
            "monthly_savings_target_paise": ctx.user.monthly_savings_target_paise,
            "monthly_total_budget_paise": ctx.user.monthly_total_budget_paise,
        },
        "accounts": [
            {"id": a.id, "name": a.name, "account_type": a.account_type} for a in accts.values()
        ],
        "categories": [
            {"id": c.id, "slug": c.slug, "name": c.name, "category_type": c.category_type}
            for c in cats.values()
        ],
        "transactions": [
            {
                "id": t.id,
                "tx_date": t.tx_date.isoformat(),
                "merchant_raw": t.merchant_raw,
                "amount_paise": t.amount_paise,
                "direction": t.direction,
                "tx_kind": t.tx_kind,
                "category_id": t.category_id,
                "bank_ref": t.bank_ref,
                "note": t.note,
                "source": t.source,
            }
            for t in txs
        ],
        "budgets": [
            {
                "category_id": b.category_id,
                "period_month": b.period_month,
                "limit_paise": b.limit_paise,
            }
            for b in budgets
        ],
        "goals": [
            {
                "name": g.name,
                "target_paise": g.target_paise,
                "current_paise": g.current_paise,
                "target_date": g.target_date.isoformat() if g.target_date else None,
                "status": g.status,
            }
            for g in goals
        ],
        "recurring_payments": [
            {
                "merchant_display": r.merchant_display,
                "expected_amount_paise": r.expected_amount_paise,
                "cadence": r.cadence,
                "status": r.status,
                "last_paid_date": r.last_paid_date.isoformat(),
                "next_expected_date": r.next_expected_date.isoformat(),
            }
            for r in recurring
        ],
        "merchant_rules": [
            {"pattern": r.pattern, "match_type": r.match_type, "category_id": r.category_id}
            for r in rules
        ],
        "insights": [
            {
                "cycle_key": i.cycle_key,
                "title": i.title,
                "summary": i.summary_template,
                "impact_paise": i.impact_paise,
                "status": i.status,
            }
            for i in insights
        ],
    }
    return Response(
        content=json.dumps(payload, indent=2).encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="budget-buddy-export.json"',
            "X-Content-Type-Options": "nosniff",
        },
    )
