"""Default system categories seeded per user on registration.

Seeding per user keeps every DB query strictly `WHERE user_id = :uid` and lets
users add custom categories or adjust colors without touching anyone else.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SystemCategorySeed:
    slug: str
    name: str
    category_type: str  # expense | income | transfer | savings
    color_hex: str
    icon_name: str
    sort_order: int


SYSTEM_CATEGORIES: tuple[SystemCategorySeed, ...] = (
    SystemCategorySeed("food_dining", "Food & Dining", "expense", "#C2410C", "utensils", 10),
    SystemCategorySeed("groceries", "Groceries", "expense", "#15803D", "shopping-basket", 20),
    SystemCategorySeed("transport", "Transport", "expense", "#1D4ED8", "car", 30),
    SystemCategorySeed("rent", "Rent", "expense", "#6D28D9", "home", 40),
    SystemCategorySeed("bills_recharge", "Bills & Recharge", "expense", "#0E7490", "zap", 50),
    SystemCategorySeed("shopping", "Shopping", "expense", "#BE185D", "shopping-bag", 60),
    SystemCategorySeed("entertainment", "Entertainment", "expense", "#A16207", "film", 70),
    SystemCategorySeed("subscriptions", "Subscriptions", "expense", "#4338CA", "repeat", 80),
    SystemCategorySeed("health", "Health", "expense", "#B91C1C", "heart-pulse", 90),
    SystemCategorySeed("education", "Education", "expense", "#0F766E", "graduation-cap", 100),
    SystemCategorySeed("family_friends", "Family & Friends", "expense", "#7C2D12", "users", 110),
    SystemCategorySeed(
        "investments_savings", "Investments & Savings", "savings", "#047857", "piggy-bank", 120
    ),
    SystemCategorySeed("transfers", "Transfers", "transfer", "#475569", "arrow-left-right", 130),
    SystemCategorySeed("income", "Income", "income", "#166534", "wallet", 140),
    SystemCategorySeed("other", "Other", "expense", "#64748B", "tag", 150),
)
