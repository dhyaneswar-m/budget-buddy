"""Isolated 6-month Demo Data generator (Decision #4).

Rules strictly enforced:
1. Purges demo users older than DEMO_USER_TTL_HOURS (24h) before seeding a new one.
2. Creates a fresh isolated `is_demo=True` user per click so concurrent testers never collide.
3. EVERY demo transaction goes through the REAL `CategorizerService.predict()` —
   zero hardcoded category predictions! Includes realistic messy/ambiguous UPI
   strings that genuinely produce low-confidence `needs_review=True` cases.
"""

from __future__ import annotations

import calendar
import random
import uuid
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.config import Settings
from app.core.security import generate_opaque_token, hash_password
from app.core.text_masking import derive_tx_kind, normalize_merchant
from app.core.time import now_utc, today_ist
from app.models.entities import Budget, Goal, Transaction
from app.repositories.account_repository import AccountRepository
from app.repositories.category_repository import CategoryRepository
from app.repositories.user_repository import UserRepository
from app.services.auth_service import AuthenticatedContext, AuthService
from app.services.categorizer_service import CategorizerService, explanation_to_dict


def _shift_months(anchor: date, delta: int) -> tuple[int, int]:
    total = anchor.year * 12 + (anchor.month - 1) + delta
    y, m0 = divmod(total, 12)
    return y, m0 + 1


def _safe_date(year: int, month: int, day: int) -> date:
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day, last))


# Realistic Indian merchant strings fed THROUGH THE REAL CATEGORIZER (no hardcoded labels!).
_FOOD_STRINGS = (
    "UPI-SWIGGY-8842@ybl",
    "UPI-ZOMATO-1129@okaxis",
    "Chai Point Cafe",
    "Udupi Darshini",
)
_GROCERY_STRINGS = ("UPI-ZEPTO-3321@ybl", "UPI-BLINKIT-5512@okhdfcbank", "POS DMART BENGALURU")
_TRANSPORT_STRINGS = ("UPI-UBER INDIA@okaxis", "RAPIDO BIKE RIDE", "Namma Metro Card")
_SHOPPING_STRINGS = ("FLIPKART ORDER", "MYNTRA FASHION", "ZUDIO APPAREL STORE")
_ENTERTAINMENT_STRINGS = ("BOOKMYSHOW TICKET", "PVR CINEMAS MOVIE")
_HEALTH_STRINGS = ("UPI-APOLLO PHARMACY@paytm", "CultFit Gym Pass")
# Deliberately ambiguous / unseen / nonsense strings so demo showcases REAL low-confidence prompts!
_AMBIGUOUS_STRINGS = (
    "QXZVPLMK 448811",
    "ZZKKJJXX STORE",
    "UPI-MNVBGT-9988@ybl",
    "HXQWRT SERVICES",
)


class DemoService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def create_demo_session(self, user_agent_hint: str | None = None) -> AuthenticatedContext:
        # Auto-delete stale demo users older than 24 hours first (Decision #4).
        auth_svc = AuthService(self.db, self.settings)
        auth_svc.purge_stale_records()

        users = UserRepository(self.db)
        demo_email = f"demo-{uuid.uuid4().hex[:12]}@demo.local"
        user = users.create(
            email=demo_email,
            password_hash=hash_password(generate_opaque_token()),
            display_name="Aarav (Demo)",
            is_demo=True,
        )
        user.onboarding_completed = True
        user.monthly_income_paise = 55_00_000  # ₹55,000
        user.income_day = 1
        user.budget_cycle_mode = "calendar"
        user.monthly_savings_target_paise = 12_00_000  # ₹12,000
        user.monthly_total_budget_paise = 38_00_000  # ₹38,000
        users.update(user)

        acct_repo = AccountRepository(self.db)
        primary_acct = acct_repo.get_default_for_user(user.id)
        if primary_acct is None:
            raise RuntimeError("Default account missing for demo user.")
        acct_repo.create(
            user.id,
            name="Savings / FD Account",
            account_type="savings",
            is_own_transfer_target=True,
            is_default=False,
        )

        cats = CategoryRepository(self.db).list_for_user(user.id)
        by_id = {c.id: c for c in cats}
        by_slug = {c.slug: c for c in cats}
        other_cat = by_slug["other"]
        lookups = (by_id, by_slug, other_cat)

        # Realistic category budgets (Food deliberately tight so 80%/100% alerts appear!).
        budget_plan = {
            "food_dining": 5_00_000,  # ₹5,000
            "groceries": 4_50_000,  # ₹4,500
            "transport": 2_50_000,  # ₹2,500
            "rent": 12_00_000,  # ₹12,000
            "shopping": 4_00_000,  # ₹4,000
            "bills_recharge": 3_00_000,  # ₹3,000
        }
        for slug, limit in budget_plan.items():
            if slug in by_slug:
                self.db.add(
                    Budget(
                        user_id=user.id,
                        category_id=by_slug[slug].id,
                        period_month="default",
                        limit_paise=limit,
                    )
                )

        as_of = today_ist()
        self.db.add(
            Goal(
                user_id=user.id,
                name="Emergency Fund (3 mo)",
                target_paise=1_00_00_000,  # ₹1,00,000
                current_paise=42_00_000,  # ₹42,000
                target_date=as_of + timedelta(days=270),
                priority=1,
            )
        )
        self.db.add(
            Goal(
                user_id=user.id,
                name="Goa Trip with Friends",
                target_paise=25_00_000,  # ₹25,000
                current_paise=10_00_000,  # ₹10,000
                target_date=as_of + timedelta(days=120),
                priority=2,
            )
        )

        # Generate 6 months of realistic transactions, ALL routed through CategorizerService!
        rng = random.Random(2026)  # noqa: S311 — reproducible synthetic demo seed
        cat_svc = CategorizerService(self.db)
        now = now_utc()
        records: list[Transaction] = []

        def _add_tx(
            tx_date: date,
            amount_paise: int,
            direction: str,
            merchant_raw: str,
            *,
            bank_ref: str | None = None,
            is_one_off: bool = False,
        ) -> None:
            if tx_date > as_of:
                return
            cat, pred = cat_svc.predict(
                user.id,
                merchant_raw,
                record_rule_hit=False,
                cached_rules=[],
                cached_lookups=lookups,
            )
            records.append(
                Transaction(
                    user_id=user.id,
                    account_id=primary_acct.id,
                    category_id=cat.id,
                    tx_date=tx_date,
                    amount_paise=amount_paise,
                    direction=direction,
                    tx_kind=derive_tx_kind(cat.category_type, direction),
                    merchant_raw=merchant_raw,
                    merchant_normalized=normalize_merchant(merchant_raw),
                    bank_ref=bank_ref,
                    source="demo",
                    categorization_source=pred.source,
                    ml_confidence=pred.confidence,
                    confidence_band=pred.confidence_band,
                    needs_review=pred.needs_review,
                    explanation_json=explanation_to_dict(pred.explanation),
                    is_one_off=is_one_off,
                    created_at=now,
                    updated_at=now,
                )
            )

        for month_offset in range(-5, 1):
            y, m = _shift_months(as_of, month_offset)
            tag = f"{y}{m:02d}"
            # Fixed monthly items (salary, rent, SIP, transfer, utilities, subscriptions).
            _add_tx(
                _safe_date(y, m, 1),
                55_00_000,
                "credit",
                "NEFT-SALARY-ACME TECHNOLOGIES",
                bank_ref=f"SAL{tag}01",
            )
            _add_tx(
                _safe_date(y, m, 2),
                12_00_000,
                "debit",
                "UPI-HOUSE RENT OWNER@okhdfcbank",
                bank_ref=f"RNT{tag}02",
            )
            _add_tx(
                _safe_date(y, m, 5),
                8_00_000,
                "debit",
                "SIP Mutual Fund Auto Debit",
                bank_ref=f"SIP{tag}05",
            )
            _add_tx(
                _safe_date(y, m, 6),
                4_00_000,
                "debit",
                "Transfer to Own Savings Account",
                bank_ref=f"TRF{tag}06",
            )
            _add_tx(
                _safe_date(y, m, 8),
                64_900,
                "debit",
                "NETFLIX INDIA AUTO DEBIT",
                bank_ref=f"SUB{tag}08",
            )
            _add_tx(
                _safe_date(y, m, 9),
                11_900,
                "debit",
                "SPOTIFY INDIA AUTOPAY",
                bank_ref=f"SUB{tag}09",
            )
            _add_tx(
                _safe_date(y, m, 10),
                rng.randint(1400, 1900) * 100,
                "debit",
                "BESCOM ELECTRICITY BILL",
                bank_ref=f"BL{tag}10",
            )
            _add_tx(
                _safe_date(y, m, 11),
                79_900,
                "debit",
                "ACT FIBERNET BROADBAND BILL",
                bank_ref=f"BL{tag}11",
            )

            # Frequent variable spends (weekends slightly heavier).
            for d in range(1, min(calendar.monthrange(y, m)[1], 29), 2):
                tx_d = _safe_date(y, m, d)
                weekend_boost = 1.35 if tx_d.weekday() >= 5 else 1.0
                if rng.random() < 0.72:
                    amt = int(rng.randint(220, 680) * weekend_boost) * 100
                    _add_tx(tx_d, amt, "debit", rng.choice(_FOOD_STRINGS))
                if rng.random() < 0.38:
                    _add_tx(
                        tx_d, rng.randint(350, 1250) * 100, "debit", rng.choice(_GROCERY_STRINGS)
                    )
                if rng.random() < 0.45:
                    _add_tx(
                        tx_d, rng.randint(90, 340) * 100, "debit", rng.choice(_TRANSPORT_STRINGS)
                    )

            # Occasional shopping, entertainment, health, refund.
            _add_tx(
                _safe_date(y, m, 14),
                rng.randint(900, 2400) * 100,
                "debit",
                rng.choice(_SHOPPING_STRINGS),
            )
            _add_tx(
                _safe_date(y, m, 18),
                rng.randint(350, 850) * 100,
                "debit",
                rng.choice(_ENTERTAINMENT_STRINGS),
            )
            if month_offset % 2 == 0:
                _add_tx(
                    _safe_date(y, m, 16),
                    rng.randint(300, 900) * 100,
                    "debit",
                    rng.choice(_HEALTH_STRINGS),
                )
                _add_tx(_safe_date(y, m, 19), 24_900, "credit", "UPI-SWIGGY REFUND@ybl")

            # Festival / big one-off spike 2 months ago + current-month low-confidence items.
            if month_offset == -2:
                _add_tx(
                    _safe_date(y, m, 20),
                    8_50_000,
                    "debit",
                    "CROMA ELECTRONICS DIWALI",
                    is_one_off=True,
                )
            if month_offset == 0:
                # Real low-confidence transactions pushed through the live ML model!
                for idx, amb in enumerate(_AMBIGUOUS_STRINGS[:3]):
                    _add_tx(
                        _safe_date(y, m, max(1, min(as_of.day, 3 + idx * 3))),
                        rng.randint(250, 750) * 100,
                        "debit",
                        amb,
                    )
                # One realistic large food order so the MAD anomaly detector lights up honestly.
                _add_tx(
                    _safe_date(y, m, max(1, min(as_of.day, 15))),
                    2_400_00,
                    "debit",
                    "UPI-SWIGGY-8842@ybl",
                )

        self.db.add_all(records)
        self.db.flush()
        # Run real recurring payment detection on the seeded 6-month history.
        from app.services.recurring_service import RecurringService

        RecurringService(self.db).detect_and_upsert(user.id)
        ctx = auth_svc._create_session(user, user_agent_hint)
        self.db.commit()
        return ctx
