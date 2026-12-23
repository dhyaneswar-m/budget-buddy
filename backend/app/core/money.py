"""Integer-paise money utilities.

Rule: NEVER store or compute money using binary floating point (`float`),
because `0.1 + 0.2 != 0.3`. Every amount in the backend and DB is an exact
integer count of paise (1 INR = 100 paise).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


def parse_rupees_to_paise(raw: str | int | Decimal) -> int:
    """Parse a human rupee amount (e.g. '1,23,456.50' or 500) to integer paise."""
    if isinstance(raw, bool):
        raise ValueError("Boolean is not a valid monetary amount.")
    if isinstance(raw, int):
        return raw * 100

    cleaned = str(raw).strip().replace("₹", "").replace(",", "").replace(" ", "")
    if not cleaned:
        raise ValueError("Amount cannot be empty.")
    try:
        dec = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid monetary amount: {raw!r}") from exc

    if not dec.is_finite():
        raise ValueError("Amount must be a finite number.")
    # Reject more than 2 decimal places only? Better: round half-up explicitly
    # so bank CSVs like "123.450" work seamlessly while avoiding float bugs.
    paise = (dec * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(paise)


def format_inr(paise: int, *, show_decimals: bool | None = None) -> str:
    """Format integer paise using Indian digit grouping (e.g. ₹1,23,456).

    Indian grouping separates the rightmost 3 digits, then groups every 2 digits
    to the left (lakhs, crores).
    """
    sign = "-" if paise < 0 else ""
    abs_paise = abs(paise)
    rupees, rem = divmod(abs_paise, 100)

    digits = str(rupees)
    if len(digits) > 3:
        tail = digits[-3:]
        head = digits[:-3]
        groups: list[str] = []
        while len(head) > 2:
            groups.append(head[-2:])
            head = head[:-2]
        if head:
            groups.append(head)
        groups.reverse()
        grouped = ",".join(groups) + "," + tail
    else:
        grouped = digits

    include_decimals = rem != 0 if show_decimals is None else show_decimals
    if include_decimals:
        return f"{sign}₹{grouped}.{rem:02d}"
    return f"{sign}₹{grouped}"
