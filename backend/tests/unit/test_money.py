"""Unit tests for integer-paise money parsing and Indian digit grouping."""

from __future__ import annotations

from decimal import Decimal

import pytest
from app.core.money import format_inr, parse_rupees_to_paise


@pytest.mark.parametrize(
    ("raw", "expected_paise"),
    [
        ("0", 0),
        ("1", 100),
        ("1,23,456", 12345600),
        ("₹1,23,456.50", 12345650),
        ("499.995", 50000),  # ROUND_HALF_UP
        (250, 25000),
        (Decimal("99.05"), 9905),
    ],
)
def test_parse_rupees_to_paise(raw: str | int | Decimal, expected_paise: int) -> None:
    assert parse_rupees_to_paise(raw) == expected_paise


@pytest.mark.parametrize("bad_value", ["", "   ", "abc", "NaN", "Infinity", True])
def test_parse_rupees_rejects_invalid_inputs(bad_value: object) -> None:
    with pytest.raises(ValueError):
        parse_rupees_to_paise(bad_value)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("paise", "expected"),
    [
        (0, "₹0"),
        (9900, "₹99"),
        (100000, "₹1,000"),
        (12345600, "₹1,23,456"),
        (12345678900, "₹12,34,56,789"),
        (12345650, "₹1,23,456.50"),
        (-50000, "-₹500"),
        (-12345605, "-₹1,23,456.05"),
    ],
)
def test_format_inr_indian_grouping(paise: int, expected: str) -> None:
    assert format_inr(paise) == expected
