"""Unit tests for SMS parsing, PII masking, OTP rejection, and unrelated filtering."""

from __future__ import annotations

from datetime import date

from app.core.text_masking import derive_tx_kind, mask_sensitive_text
from app.services.sms_parser import parse_sms_batch


def test_sms_parses_debit_credit_refund_and_ignores_otp_and_unrelated() -> None:
    blob = (
        "Sent Rs.420.50 from A/c XX4321 to Swiggy on 18-12-26. UPI Ref 635198223344.\n\n"
        "Your A/c 123456789012 is credited with Rs.45,000.00 on 01/12/2026 from ACME TECH.\n\n"
        "Refund of INR 199.00 credited to your A/c XX4321 from Amazon India on 19-12-2026.\n\n"
        "Your OTP for netbanking login is 482913. Do not share this OTP with anyone.\n\n"
        "Your HDFC Bank A/c XX4321 available balance is Rs.24,510.75.\n\n"
        "Flat 50% off movie tickets this weekend! Book now."
    )
    items = parse_sms_batch(blob)
    assert len(items) == 6

    debit, credit, refund, otp, balance, promo = items

    assert debit.status == "parsed"
    assert debit.direction == "debit"
    assert debit.is_refund is False
    assert debit.amount_paise == 42050
    assert debit.tx_date == date(2026, 12, 18)
    assert debit.bank_ref == "635198223344"
    assert debit.merchant_raw is not None and "swiggy" in debit.merchant_raw.lower()
    assert "XX4321" not in debit.masked_text

    assert credit.status == "parsed"
    assert credit.direction == "credit"
    assert credit.is_refund is False
    assert credit.amount_paise == 4500000
    assert credit.tx_date == date(2026, 12, 1)
    assert "123456789012" not in credit.masked_text  # Full account number masked!

    assert refund.status == "parsed"
    assert refund.direction == "credit"
    assert refund.is_refund is True
    assert refund.amount_paise == 19900
    assert refund.tx_date == date(2026, 12, 19)

    assert otp.status == "ignored_otp"
    assert otp.amount_paise is None
    assert "482913" not in otp.masked_text  # OTP digits redacted!

    assert balance.status == "ignored_unrelated"
    assert promo.status == "ignored_unrelated"


def test_mask_sensitive_text_redacts_cards_and_pins() -> None:
    raw = "Card 4111 2222 3333 4444 used; do not share MPIN 9876 or CVV 123"
    res = mask_sensitive_text(raw)
    assert "4111" not in res.masked_text
    assert "9876" not in res.masked_text
    assert "123" not in res.masked_text
    assert res.contained_secret_code is True


def test_derive_tx_kind_accounting_rules() -> None:
    assert derive_tx_kind("expense", "debit") == "expense"
    assert derive_tx_kind("expense", "credit") == "refund"
    assert derive_tx_kind("transfer", "debit") == "transfer"
    assert derive_tx_kind("transfer", "credit") == "transfer"
    assert derive_tx_kind("savings", "debit") == "savings"
    assert derive_tx_kind("income", "credit") == "income"
