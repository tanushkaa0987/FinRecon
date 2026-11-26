"""Tests for MySQL import preparation that do not require a live server."""

from pathlib import Path

import pandas as pd

from finrecon.database import build_exception_rows, read_synthetic_csvs
from finrecon.reconciliation import reconcile_transactions
from scripts.setup_mysql import split_sql_statements


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_schema_script_splitter_preserves_quoted_semicolons() -> None:
    statements = split_sql_statements(
        "CREATE TABLE t (note VARCHAR(80) COMMENT 'source; label');"
        "CREATE INDEX ix_t ON t (note);"
    )

    assert len(statements) == 2
    assert "'source; label'" in statements[0]
    assert statements[1].startswith("CREATE INDEX")


def test_existing_csvs_load_with_validated_dates_and_references() -> None:
    datasets = read_synthetic_csvs(PROJECT_ROOT / "data" / "synthetic")

    assert len(datasets["transactions"]) == 10_000
    assert pd.api.types.is_datetime64_any_dtype(
        datasets["transactions"]["transaction_timestamp"]
    )
    assert datasets["transactions"]["transaction_id"].is_unique
    assert (datasets["transactions"]["currency"] == "INR").all()
    assert datasets["bank_statements"]["transaction_id"].eq("").any()


def test_exception_rows_are_expanded_from_engine_decisions() -> None:
    transactions = pd.DataFrame(
        [
            {
                "transaction_id": "TXN-1",
                "transaction_reference": "PAY-1",
                "transaction_timestamp": "2025-01-01 09:00:00",
                "amount_inr": 100.00,
                "transaction_status": "SUCCESS",
            },
            {
                "transaction_id": "TXN-2",
                "transaction_reference": "PAY-2",
                "transaction_timestamp": "2025-01-02 09:00:00",
                "amount_inr": 200.00,
                "transaction_status": "SUCCESS",
            },
        ]
    )
    bank = pd.DataFrame(
        [
            {
                "bank_transaction_id": "BANK-1",
                "transaction_reference": "PAY-1",
                "value_date": "2025-01-02",
                "amount_inr": 100.00,
            },
            {
                "bank_transaction_id": "BANK-2",
                "transaction_reference": "PAY-1",
                "value_date": "2025-01-02",
                "amount_inr": 100.00,
            },
        ]
    )
    report = reconcile_transactions(transactions, bank)

    exception_rows = build_exception_rows(report)

    assert len(exception_rows) == 2
    assert {row["exception_type"] for row in exception_rows} == {
        "duplicate_bank_entry",
        "missing_from_bank",
    }
    duplicate = next(
        row for row in exception_rows if row["exception_type"] == "duplicate_bank_entry"
    )
    assert duplicate["bank_transaction_id"] == "BANK-2"
    assert duplicate["exception_status"] == "OPEN"
