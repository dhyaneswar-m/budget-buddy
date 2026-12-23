"""Unit tests for CSV parsing (BOM, separate Dr/Cr columns, Indian dates, bad rows)."""

from __future__ import annotations

from datetime import date

import pytest
from app.services.csv_parser import (
    decode_csv_bytes,
    detect_column_mapping,
    parse_csv_rows,
    read_csv_table,
)


def test_utf8_bom_and_separate_debit_credit_columns() -> None:
    raw = (
        "\ufeffTxn Date,Narration,Withdrawal Amt,Deposit Amt,Chq/Ref No\n"
        '05/12/2026,DMART BANGALORE,"1,420.50",,UTR12345\n'
        '06-12-2026,ACME SALARY,,"45,000",SAL987\n'
        "99/99/2026,BROKEN DATE,100,,\n"
    ).encode("utf-8")

    text = decode_csv_bytes(raw)
    headers, rows = read_csv_table(text)
    mapping = detect_column_mapping(headers)
    assert mapping is not None
    # Note: manual Debit/Credit override checks exact column labels too.
    from app.services.csv_parser import CsvColumnMapping

    explicit = CsvColumnMapping(
        date_col="Txn Date",
        merchant_col="Narration",
        debit_col="Withdrawal Amt",
        credit_col="Deposit Amt",
        bank_ref_col="Chq/Ref No",
    )
    parsed, errors = parse_csv_rows(rows, explicit)
    assert len(parsed) == 2
    assert parsed[0].tx_date == date(2026, 12, 5)
    assert parsed[0].amount_paise == 142050
    assert parsed[0].direction == "debit"
    assert parsed[1].amount_paise == 4500000
    assert parsed[1].direction == "credit"
    assert len(errors) == 1
    assert errors[0].row_number == 4


def test_empty_csv_raises() -> None:
    with pytest.raises(ValueError):
        read_csv_table("")
