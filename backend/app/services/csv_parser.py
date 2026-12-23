"""CSV bank/UPI statement parser with auto column mapping and row-level errors.

Handles real-world quirks:
- UTF-8, UTF-8 with BOM (Excel exports), and Windows CP1252 files
- Single 'Amount' + 'Type' column OR separate 'Debit' and 'Credit' columns
- Indian digit grouping ('1,23,456.50') and ₹ symbols
- Multiple Indian date formats (DD/MM/YYYY, DD-MM-YYYY, DD MMM YYYY, YYYY-MM-DD)
- Strict upload caps (5 MB, 10,000 rows) to prevent memory exhaustion
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from app.core.money import parse_rupees_to_paise
from app.core.text_masking import mask_sensitive_text, normalize_merchant
from app.services.dedup_service import clean_bank_ref

MAX_CSV_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_CSV_ROWS = 10_000

_CSV_DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%d %b %Y",
    "%d %b %y",
    "%d/%b/%Y",
)

# Header synonyms mapped to canonical Budget Buddy fields.
_COLUMN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "date": ("date", "txn date", "transaction date", "value date", "posting date"),
    "merchant": (
        "merchant",
        "description",
        "narration",
        "particulars",
        "remarks",
        "payee",
        "details",
    ),
    "amount": ("amount", "amt", "transaction amount", "amount (inr)", "inr"),
    "debit": ("debit", "withdrawal", "withdrawal amt.", "withdrawal amt", "dr", "paid out"),
    "credit": ("credit", "deposit", "deposit amt.", "deposit amt", "cr", "paid in"),
    "direction": ("type", "dr/cr", "cr/dr", "direction", "txn type"),
    "bank_ref": (
        "ref",
        "bank_ref",
        "reference",
        "utr",
        "rrn",
        "chq./ref.no.",
        "chq/ref no",
        "ref no",
        "upi ref",
        "transaction id",
    ),
    "category": ("category", "tag"),
    "note": ("note", "notes", "memo"),
}


@dataclass(frozen=True, slots=True)
class CsvColumnMapping:
    date_col: str
    merchant_col: str
    amount_col: str | None = None
    debit_col: str | None = None
    credit_col: str | None = None
    direction_col: str | None = None
    bank_ref_col: str | None = None
    category_col: str | None = None
    note_col: str | None = None


@dataclass(frozen=True, slots=True)
class ParsedCsvRow:
    row_number: (
        int  # 1-indexed data row number matching spreadsheet (header is row 1 -> data starts 2)
    )
    tx_date: date
    amount_paise: int
    direction: Literal["debit", "credit"]
    merchant_raw: str
    merchant_normalized: str
    bank_ref: str | None
    category_hint: str | None
    note: str | None


@dataclass(frozen=True, slots=True)
class CsvRowError:
    row_number: int
    field: str
    message: str


def sanitize_filename(name: str | None) -> str:
    if not name:
        return "upload.csv"
    base = name.replace("\\", "/").split("/")[-1]
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return cleaned[:120] or "upload.csv"


def decode_csv_bytes(raw_bytes: bytes) -> str:
    """Decode uploaded bytes cleanly, supporting Excel UTF-8 BOM and Windows CP1252."""
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise ValueError("File exceeds the 5 MB upload limit.")
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("Could not decode CSV file as UTF-8 or Windows-1252 text.")


def read_csv_table(csv_text: str) -> tuple[list[str], list[dict[str, str]]]:
    """Read header names and dict rows safely, enforcing the 10,000-row limit."""
    reader = csv.reader(io.StringIO(csv_text))
    try:
        raw_headers = next(reader)
    except StopIteration as exc:
        raise ValueError("The uploaded CSV file is empty.") from exc

    headers = [h.strip() for h in raw_headers]
    if not any(headers):
        raise ValueError("CSV header row is empty.")

    rows: list[dict[str, str]] = []
    for raw_row in reader:
        if not any(cell.strip() for cell in raw_row):
            continue  # Skip blank trailing lines gracefully.
        if len(rows) >= MAX_CSV_ROWS:
            raise ValueError(f"CSV exceeds the {MAX_CSV_ROWS:,} row limit.")
        row_dict: dict[str, str] = {}
        for idx, header in enumerate(headers):
            if not header:
                continue
            row_dict[header] = raw_row[idx].strip() if idx < len(raw_row) else ""
        rows.append(row_dict)
    return [h for h in headers if h], rows


def detect_column_mapping(headers: list[str]) -> CsvColumnMapping | None:
    """Auto-suggest column mapping from common Indian bank/UPI CSV header names."""
    lowered = {h.lower().strip(): h for h in headers}

    def _find(key: str) -> str | None:
        for synonym in _COLUMN_SYNONYMS[key]:
            if synonym in lowered:
                return lowered[synonym]
        return None

    date_col = _find("date")
    merchant_col = _find("merchant")
    if not date_col or not merchant_col:
        return None

    return CsvColumnMapping(
        date_col=date_col,
        merchant_col=merchant_col,
        amount_col=_find("amount"),
        debit_col=_find("debit"),
        credit_col=_find("credit"),
        direction_col=_find("direction"),
        bank_ref_col=_find("bank_ref"),
        category_col=_find("category"),
        note_col=_find("note"),
    )


def _parse_date(raw: str) -> date:
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Date is missing.")
    for fmt in _CSV_DATE_FORMATS:
        try:
            parsed = datetime.strptime(cleaned, fmt).date()
            if 2000 <= parsed.year <= 2100:
                return parsed
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date format: {cleaned!r}. Use YYYY-MM-DD or DD/MM/YYYY.")


def _parse_direction_and_amount(
    row: dict[str, str], mapping: CsvColumnMapping
) -> tuple[int, Literal["debit", "credit"]]:
    if mapping.debit_col or mapping.credit_col:
        debit_raw = row.get(mapping.debit_col, "").strip() if mapping.debit_col else ""
        credit_raw = row.get(mapping.credit_col, "").strip() if mapping.credit_col else ""
        debit_paise = parse_rupees_to_paise(debit_raw) if debit_raw else 0
        credit_paise = parse_rupees_to_paise(credit_raw) if credit_raw else 0
        if debit_paise > 0 and credit_paise > 0:
            raise ValueError("Row has both Debit and Credit amounts; only one may be positive.")
        if debit_paise > 0:
            return debit_paise, "debit"
        if credit_paise > 0:
            return credit_paise, "credit"
        raise ValueError("Row has no positive Debit or Credit amount.")

    if not mapping.amount_col:
        raise ValueError("Map either an Amount column or Debit/Credit columns.")
    raw_amt = row.get(mapping.amount_col, "").strip()
    if not raw_amt:
        raise ValueError("Amount is missing.")
    paise = parse_rupees_to_paise(raw_amt)
    if paise == 0:
        raise ValueError("Amount must not be zero.")

    raw_dir = row.get(mapping.direction_col, "").strip().lower() if mapping.direction_col else ""
    if raw_dir in {"credit", "cr", "deposit", "in", "income", "refund"}:
        return abs(paise), "credit"
    if raw_dir in {"debit", "dr", "withdrawal", "out", "expense"}:
        return abs(paise), "debit"
    if raw_dir:
        raise ValueError(f"Unknown type {raw_dir!r}; use debit/credit or dr/cr.")
    # If no type column, negative signed amount means debit, positive means credit.
    if paise < 0:
        return abs(paise), "debit"
    return paise, "debit"


def parse_csv_rows(
    rows: list[dict[str, str]], mapping: CsvColumnMapping
) -> tuple[list[ParsedCsvRow], list[CsvRowError]]:
    """Parse every CSV row independently, collecting errors without aborting valid rows."""
    parsed_rows: list[ParsedCsvRow] = []
    errors: list[CsvRowError] = []

    for offset, row in enumerate(rows):
        row_number = offset + 2  # Spreadsheet line number (1 = header)
        try:
            tx_date = _parse_date(row.get(mapping.date_col, ""))
        except ValueError as exc:
            errors.append(CsvRowError(row_number=row_number, field="date", message=str(exc)))
            continue

        raw_merchant = row.get(mapping.merchant_col, "").strip()
        if not raw_merchant:
            errors.append(
                CsvRowError(
                    row_number=row_number,
                    field="merchant",
                    message="Merchant/description is empty.",
                )
            )
            continue

        try:
            amount_paise, direction = _parse_direction_and_amount(row, mapping)
        except ValueError as exc:
            errors.append(CsvRowError(row_number=row_number, field="amount", message=str(exc)))
            continue

        # Mask any accidental account/card digits before storing.
        masked_merchant = mask_sensitive_text(raw_merchant, preserve_ref_tokens=True).masked_text[
            :240
        ]
        raw_note = row.get(mapping.note_col, "").strip() if mapping.note_col else ""
        masked_note = (
            mask_sensitive_text(raw_note, preserve_ref_tokens=True).masked_text[:240]
            if raw_note
            else None
        )
        bank_ref = clean_bank_ref(row.get(mapping.bank_ref_col)) if mapping.bank_ref_col else None
        category_hint = (
            row.get(mapping.category_col, "").strip() or None if mapping.category_col else None
        )

        parsed_rows.append(
            ParsedCsvRow(
                row_number=row_number,
                tx_date=tx_date,
                amount_paise=amount_paise,
                direction=direction,
                merchant_raw=masked_merchant,
                merchant_normalized=normalize_merchant(masked_merchant),
                bank_ref=bank_ref,
                category_hint=category_hint,
                note=masked_note,
            )
        )

    return parsed_rows, errors
