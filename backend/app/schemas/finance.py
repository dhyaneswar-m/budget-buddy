"""Pydantic v2 schemas for Phase 2 (onboarding, accounts, categories, txns, imports)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

AccountType = Literal["bank", "upi", "cash", "savings", "credit_card"]
CategoryType = Literal["expense", "income", "transfer", "savings"]
Direction = Literal["debit", "credit"]
TxKind = Literal["expense", "income", "transfer", "savings", "refund"]
BudgetCycleMode = Literal["calendar", "income_day"]
DedupStatus = Literal["new", "suspected_duplicate", "exact_duplicate"]
ImportSourceType = Literal["csv", "sms", "demo"]
ImportStatus = Literal["preview", "processing", "completed", "failed", "undone"]


# --- Accounts ---


class AccountCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    account_type: AccountType = "bank"
    is_own_transfer_target: bool = True
    opening_balance_paise: int = 0


class AccountUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    account_type: AccountType | None = None
    is_own_transfer_target: bool | None = None
    opening_balance_paise: int | None = None


class AccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    account_type: AccountType
    is_own_transfer_target: bool
    opening_balance_paise: int
    is_default: bool
    created_at: datetime


# --- Categories ---


class CategoryCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    category_type: CategoryType = "expense"
    color_hex: str = Field(default="#0F766E", pattern=r"^#[0-9A-Fa-f]{6}$")
    icon_name: str = Field(default="tag", min_length=1, max_length=32)


class CategoryUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    color_hex: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    icon_name: str | None = Field(default=None, min_length=1, max_length=32)


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    slug: str
    name: str
    category_type: CategoryType
    color_hex: str
    icon_name: str
    is_system: bool
    sort_order: int


# --- Onboarding ---


class CategoryBudgetInput(BaseModel):
    category_id: str
    limit_paise: int = Field(gt=0)


class OnboardingRequest(BaseModel):
    monthly_income_paise: int = Field(ge=0)
    income_day: int = Field(default=1, ge=1, le=31)
    budget_cycle_mode: BudgetCycleMode = "calendar"
    monthly_savings_target_paise: int = Field(default=0, ge=0)
    monthly_total_budget_paise: int | None = Field(default=None, ge=0)
    category_budgets: list[CategoryBudgetInput] = Field(default_factory=list)


# --- Transactions ---


class TransactionCreateRequest(BaseModel):
    tx_date: date
    amount_paise: int = Field(gt=0)
    direction: Direction = "debit"
    merchant_raw: str = Field(min_length=1, max_length=240)
    category_id: str | None = None
    account_id: str | None = None
    note: str | None = Field(default=None, max_length=240)
    bank_ref: str | None = Field(default=None, max_length=80)
    is_one_off: bool = False
    refund_of_transaction_id: str | None = None
    confirm_duplicate: bool = False

    @field_validator("merchant_raw")
    @classmethod
    def _non_blank_merchant(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Merchant or note cannot be empty.")
        return cleaned


class TransactionUpdateRequest(BaseModel):
    tx_date: date | None = None
    amount_paise: int | None = Field(default=None, gt=0)
    direction: Direction | None = None
    merchant_raw: str | None = Field(default=None, min_length=1, max_length=240)
    category_id: str | None = None
    account_id: str | None = None
    note: str | None = Field(default=None, max_length=240)
    bank_ref: str | None = Field(default=None, max_length=80)
    is_one_off: bool | None = None
    is_anomaly_dismissed: bool | None = None
    refund_of_transaction_id: str | None = None


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    account_id: str
    category_id: str | None
    category_name: str
    category_slug: str
    category_color: str
    category_icon: str
    category_type: CategoryType
    import_batch_id: str | None
    refund_of_transaction_id: str | None
    tx_date: date
    amount_paise: int
    direction: Direction
    tx_kind: TxKind
    merchant_raw: str
    merchant_normalized: str
    note: str | None
    bank_ref: str | None
    source: str
    categorization_source: str
    ml_confidence: float | None
    confidence_band: str | None
    needs_review: bool
    explanation_json: dict[str, Any] | None = None
    is_one_off: bool
    is_anomaly_dismissed: bool
    occurrence_index: int
    created_at: datetime
    updated_at: datetime


class TransactionCreateResult(BaseModel):
    transaction: TransactionResponse | None = None
    duplicate_warning: str | None = None
    existing_match_count: int = 0


class PaginatedTransactionsResponse(BaseModel):
    items: list[TransactionResponse]
    page: int
    page_size: int
    total: int
    total_pages: int


# --- CSV Import ---


class CsvMappingSchema(BaseModel):
    date_col: str
    merchant_col: str
    amount_col: str | None = None
    debit_col: str | None = None
    credit_col: str | None = None
    direction_col: str | None = None
    bank_ref_col: str | None = None
    category_col: str | None = None
    note_col: str | None = None


class CsvRowErrorSchema(BaseModel):
    row_number: int
    field: str
    message: str


class CsvPreviewRowSchema(BaseModel):
    row_number: int
    tx_date: str
    amount_paise: int
    direction: Direction
    merchant_raw: str
    merchant_normalized: str
    bank_ref: str | None
    category_hint: str | None
    dedup_status: DedupStatus
    dedup_reason: str
    occurrence_index: int
    default_include: bool


class CsvPreviewResponse(BaseModel):
    filename: str
    headers: list[str]
    suggested_mapping: CsvMappingSchema | None
    total_data_rows: int
    valid_rows_count: int
    new_rows_count: int
    suspected_duplicate_count: int
    exact_duplicate_count: int
    error_rows_count: int
    preview_rows: list[CsvPreviewRowSchema]
    suspected_duplicates: list[CsvPreviewRowSchema]
    errors: list[CsvRowErrorSchema]


class CsvCommitResponse(BaseModel):
    batch_id: str
    status: ImportStatus
    total_rows: int


class ImportBatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    source_type: ImportSourceType
    filename_sanitized: str | None
    status: ImportStatus
    total_rows: int
    processed_rows: int
    imported_rows: int
    skipped_duplicate_rows: int
    error_rows: int
    error_report_json: dict[str, Any] | None
    created_at: datetime
    completed_at: datetime | None


# --- SMS Import ---


class SmsParseRequest(BaseModel):
    raw_text: str = Field(min_length=1, max_length=50_000)


class ParsedSmsItemSchema(BaseModel):
    index: int
    status: Literal["parsed", "ignored_otp", "ignored_unrelated", "parse_error"]
    reason: str
    masked_text: str
    redaction_count: int
    tx_date: date | None
    date_assumed: bool
    amount_paise: int | None
    direction: Direction | None
    is_refund: bool
    merchant_raw: str | None
    merchant_normalized: str | None
    bank_ref: str | None
    dedup_status: DedupStatus | None = None
    dedup_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)


class SmsParseResponse(BaseModel):
    items: list[ParsedSmsItemSchema]
    parsed_count: int
    ignored_count: int


class SmsConfirmItem(BaseModel):
    tx_date: date
    amount_paise: int = Field(gt=0)
    direction: Direction
    merchant_raw: str = Field(min_length=1, max_length=240)
    category_id: str | None = None
    account_id: str | None = None
    note: str | None = Field(default=None, max_length=240)
    bank_ref: str | None = Field(default=None, max_length=80)
    is_refund: bool = False
    confirm_duplicate: bool = False


class SmsConfirmRequest(BaseModel):
    items: list[SmsConfirmItem] = Field(min_length=1, max_length=100)


class SmsConfirmResponse(BaseModel):
    batch_id: str
    imported_count: int
    skipped_duplicate_count: int
    transactions: list[TransactionResponse]
