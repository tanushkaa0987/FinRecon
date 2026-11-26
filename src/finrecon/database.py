"""MySQL connectivity and transactional loading for FinRecon's Phase 4 data."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import mysql.connector
import pandas as pd
from mysql.connector import Error as MySQLError

from finrecon.config import DatabaseConfig
from finrecon.data_validation import validate_datasets
from finrecon.reconciliation import ReconciliationReport, reconcile_transactions


class DatabaseLoadError(RuntimeError):
    """Raised when project data cannot be safely loaded into MySQL."""


@dataclass(frozen=True)
class DatabaseLoadResult:
    """Counts and reconciliation output created by one atomic import run."""

    run_id: str
    row_counts: dict[str, int]
    reconciliation: ReconciliationReport


CSV_FILES = {
    "customers": "customers.csv",
    "transactions": "transactions.csv",
    "bank_statements": "bank_statements.csv",
    "settlements": "settlements.csv",
    "disputes": "disputes.csv",
}
EMPTY_CHECK_TABLES = (
    "customers",
    "transactions",
    "bank_statements",
    "settlements",
    "disputes",
    "reconciliation_runs",
    "reconciliation_results",
    "reconciliation_exceptions",
    "reconciliation_audit",
)


def connect_to_database(config: DatabaseConfig | None = None):
    """Open a connector connection from local environment settings."""
    settings = config or DatabaseConfig.from_environment()
    try:
        return mysql.connector.connect(
            host=settings.host,
            port=settings.port,
            database=settings.database,
            user=settings.user,
            password=settings.password,
            autocommit=False,
            connection_timeout=5,
        )
    except MySQLError as exc:
        raise DatabaseLoadError(
            f"Could not connect to MySQL at {settings.host}:{settings.port}/"
            f"{settings.database}: {exc}"
        ) from exc


def read_synthetic_csvs(data_directory: Path | str) -> dict[str, pd.DataFrame]:
    """Read the five Phase 2 CSVs and convert their date fields for MySQL."""
    root = Path(data_directory)
    datasets: dict[str, pd.DataFrame] = {}
    for name, filename in CSV_FILES.items():
        path = root / filename
        if not path.is_file():
            raise DatabaseLoadError(f"Required CSV file was not found: {path}")
        try:
            datasets[name] = pd.read_csv(path, keep_default_na=False, dtype="string")
        except (OSError, pd.errors.ParserError, UnicodeDecodeError) as exc:
            raise DatabaseLoadError(f"Could not read {path}: {exc}") from exc

    date_columns = {
        "customers": ["customer_since"],
        "transactions": ["transaction_timestamp"],
        "bank_statements": ["value_date"],
        "settlements": ["settlement_date"],
        "disputes": ["opened_date", "resolution_date"],
    }
    for table, columns in date_columns.items():
        for column in columns:
            values = datasets[table][column].replace("", pd.NA)
            try:
                datasets[table][column] = pd.to_datetime(values, errors="raise")
            except (ValueError, TypeError) as exc:
                raise DatabaseLoadError(
                    f"Invalid date in {table}.{column}: {exc}"
                ) from exc

    # Validation catches incomplete CSV schemas, bad amounts, and broken FKs.
    validate_datasets(datasets)
    return datasets


def _nullable(value: Any) -> Any:
    return None if pd.isna(value) else value


def _datetime(value: Any) -> datetime | None:
    value = _nullable(value)
    if value is None:
        return None
    return pd.Timestamp(value).to_pydatetime()


def _date(value: Any) -> date | None:
    converted = _datetime(value)
    return None if converted is None else converted.date()


def _decimal(value: Any) -> Decimal | None:
    value = _nullable(value)
    if value is None:
        return None
    return Decimal(str(value)).quantize(Decimal("0.01"))


def _as_text(value: Any) -> str:
    return "" if pd.isna(value) else str(value)


def build_exception_rows(report: ReconciliationReport) -> list[dict[str, Any]]:
    """Expand engine reason labels into normalized, FK-ready exception records."""
    rows: list[dict[str, Any]] = []
    exception_type_by_reason = {
        "missing_bank_reference": "missing_from_bank",
        "missing_transaction_reference": "missing_transaction_reference",
        "amount_mismatch": "amount_mismatch",
        "date_mismatch": "date_mismatch",
        "transaction_status_failed": "failed_transaction",
        "transaction_status_pending": "pending_transaction",
        "bank_entry_present_for_non_success_transaction": "unexpected_bank_entry",
        "bank_reference_not_found_in_internal_ledger": "bank_only",
        "duplicate_bank_reference_without_internal_transaction": "duplicate_bank_entry",
    }

    result_numbers: dict[tuple[str, str], int] = {}
    for result_number, result in enumerate(report.results.to_dict("records"), start=1):
        transaction_id = _as_text(result["transaction_id"])
        bank_id = _as_text(result["bank_transaction_id"])
        key = ("transaction", transaction_id) if transaction_id else ("bank", bank_id)
        result_numbers[key] = result_number

    def add(
        result: dict[str, Any],
        exception_type: str,
        reason: str,
        exception_bank_id: str,
    ) -> None:
        transaction_id = _as_text(result["transaction_id"])
        result_bank_id = _as_text(result["bank_transaction_id"])
        result_key = ("transaction", transaction_id) if transaction_id else ("bank", result_bank_id)
        result_number = result_numbers[result_key]
        rows.append(
            {
                "exception_key": (
                    f"{result_number}:{exception_type}:"
                    f"{exception_bank_id or 'NO-BANK'}:{reason}"
                ),
                "result_number": result_number,
                "bank_transaction_id": exception_bank_id or None,
                "exception_type": exception_type,
                "discrepancy_reason": reason,
                "exception_status": "OPEN",
            }
        )

    for result in report.exceptions.to_dict("records"):
        reasons = [
            reason
            for reason in _as_text(result["discrepancy_reasons"]).split(";")
            if reason
        ]
        transaction_id = _as_text(result["transaction_id"])
        duplicate_ids = [
            item
            for item in _as_text(result["duplicate_bank_transaction_ids"]).split(";")
            if item
        ]
        if duplicate_ids:
            for duplicate_id in duplicate_ids:
                add(result, "duplicate_bank_entry", "duplicate_bank_reference", duplicate_id)

        for reason in reasons:
            if reason == "duplicate_bank_reference" and duplicate_ids:
                continue
            exception_type = exception_type_by_reason.get(reason)
            if exception_type is None and reason == "duplicate_bank_reference":
                exception_type = "duplicate_bank_entry"
            if exception_type is None:
                exception_type = "manual_review"
            exception_bank_id = _as_text(result["bank_transaction_id"])
            add(result, exception_type, reason, exception_bank_id)

    return rows


def _ensure_empty_schema(connection: Any, cursor: Any) -> None:
    for table in EMPTY_CHECK_TABLES:
        cursor.execute(f"SELECT COUNT(*) FROM `{table}`")
        count = int(cursor.fetchone()[0])
        if count:
            raise DatabaseLoadError(
                f"Table `{table}` already contains {count:,} row(s). "
                "The CSV loader expects a fresh empty FinRecon schema; it will "
                "not overwrite or duplicate existing data."
            )


def load_synthetic_project(
    connection: Any,
    data_directory: Path | str,
    *,
    amount_tolerance_inr: float = 0.50,
    date_tolerance_days: int = 3,
) -> DatabaseLoadResult:
    """Validate CSVs, run Python reconciliation, and atomically populate MySQL."""
    datasets = read_synthetic_csvs(data_directory)
    reconciliation = reconcile_transactions(
        datasets["transactions"],
        datasets["bank_statements"],
        amount_tolerance_inr=amount_tolerance_inr,
        date_tolerance_days=date_tolerance_days,
    )
    exception_rows = build_exception_rows(reconciliation)
    run_id = str(uuid4())
    cursor = connection.cursor()
    try:
        _ensure_empty_schema(connection, cursor)
        # Clear the read-only transaction opened by the empty-table checks.
        connection.rollback()
        connection.start_transaction()

        cursor.execute(
            """INSERT INTO reconciliation_runs
               (run_id, amount_tolerance_inr, date_tolerance_days,
                ledger_transaction_count, bank_statement_row_count)
               VALUES (%s, %s, %s, %s, %s)""",
            (
                run_id,
                _decimal(amount_tolerance_inr),
                date_tolerance_days,
                len(datasets["transactions"]),
                len(datasets["bank_statements"]),
            ),
        )

        cursor.executemany(
            """INSERT INTO customers
               (customer_id, customer_name, customer_type, city, state,
                customer_since, risk_tier)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    row["customer_id"], row["customer_name"], row["customer_type"],
                    row["city"], row["state"], _datetime(row["customer_since"]),
                    row["risk_tier"],
                )
                for row in datasets["customers"].to_dict("records")
            ],
        )
        cursor.executemany(
            """INSERT INTO transactions
               (transaction_id, transaction_reference, customer_id,
                transaction_timestamp, amount_inr, currency, payment_method,
                transaction_status, channel, merchant_category, synthetic_scenario)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    row["transaction_id"], row["transaction_reference"],
                    row["customer_id"], _datetime(row["transaction_timestamp"]),
                    _decimal(row["amount_inr"]), row["currency"],
                    row["payment_method"], row["transaction_status"], row["channel"],
                    row["merchant_category"], row["synthetic_scenario"],
                )
                for row in datasets["transactions"].to_dict("records")
            ],
        )
        cursor.executemany(
            """INSERT INTO bank_statements
               (bank_transaction_id, transaction_id, transaction_reference,
                value_date, amount_inr, currency, payment_method, bank_status,
                synthetic_scenario)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    row["bank_transaction_id"], _as_text(row["transaction_id"]) or None,
                    row["transaction_reference"], _datetime(row["value_date"]),
                    _decimal(row["amount_inr"]), row["currency"],
                    row["payment_method"], row["bank_status"],
                    row["synthetic_scenario"],
                )
                for row in datasets["bank_statements"].to_dict("records")
            ],
        )
        cursor.executemany(
            """INSERT INTO settlements
               (settlement_id, transaction_id, payout_reference, settlement_date,
                settlement_amount_inr, currency, settlement_status, delay_days)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    row["settlement_id"], row["transaction_id"], row["payout_reference"],
                    _datetime(row["settlement_date"]),
                    _decimal(row["settlement_amount_inr"]), row["currency"],
                    row["settlement_status"], int(row["delay_days"]),
                )
                for row in datasets["settlements"].to_dict("records")
            ],
        )
        cursor.executemany(
            """INSERT INTO disputes
               (dispute_id, transaction_id, dispute_reason, disputed_amount_inr,
                currency, opened_date, dispute_status, resolution_date)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    row["dispute_id"], row["transaction_id"], row["dispute_reason"],
                    _decimal(row["disputed_amount_inr"]), row["currency"],
                    _date(row["opened_date"]), row["dispute_status"],
                    _date(row["resolution_date"]),
                )
                for row in datasets["disputes"].to_dict("records")
            ],
        )

        result_insert = """INSERT INTO reconciliation_results
            (run_id, result_number, transaction_id, transaction_reference,
             transaction_status, transaction_amount_inr, bank_transaction_id,
             bank_reference, bank_amount_inr, amount_difference_inr,
             transaction_date, bank_value_date, date_difference_days,
             duplicate_bank_transaction_ids, candidate_bank_count,
             reconciliation_status, discrepancy_reasons)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"""
        result_values = []
        for number, row in enumerate(reconciliation.results.to_dict("records"), start=1):
            result_values.append(
                (
                    run_id, number, _as_text(row["transaction_id"]) or None,
                    _as_text(row["transaction_reference"]),
                    _as_text(row["transaction_status"]) or None,
                    _decimal(row["transaction_amount_inr"]),
                    _as_text(row["bank_transaction_id"]) or None,
                    _as_text(row["bank_reference"]), _decimal(row["bank_amount_inr"]),
                    _decimal(row["amount_difference_inr"]),
                    _datetime(row["transaction_date"]), _datetime(row["bank_value_date"]),
                    _nullable(row["date_difference_days"]),
                    row["duplicate_bank_transaction_ids"],
                    int(row["candidate_bank_count"]), row["reconciliation_status"],
                    row["discrepancy_reasons"],
                )
            )
        cursor.executemany(result_insert, result_values)

        cursor.execute(
            "SELECT result_number, result_id FROM reconciliation_results WHERE run_id = %s",
            (run_id,),
        )
        result_id_by_number = {int(number): int(result_id) for number, result_id in cursor.fetchall()}
        exception_values = []
        for item in exception_rows:
            exception_values.append(
                (
                    f"{run_id}:{item['exception_key']}",
                    result_id_by_number[item["result_number"]],
                    item["bank_transaction_id"],
                    item["exception_type"], item["discrepancy_reason"],
                    item["exception_status"],
                )
            )
        if exception_values:
            cursor.executemany(
                """INSERT INTO reconciliation_exceptions
                   (exception_key, result_id, bank_transaction_id,
                    exception_type, discrepancy_reason, exception_status)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                exception_values,
            )

        audit_values = [
            (
                run_id, row["decision_id"], _as_text(row["transaction_id"]) or None,
                _as_text(row["bank_transaction_id"]) or None,
                _as_text(row["transaction_reference"]), row["action"],
                row["reconciliation_status"],
                _decimal(row["amount_difference_inr"]),
                _nullable(row["date_difference_days"]), row["reason"],
            )
            for row in reconciliation.audit_log.to_dict("records")
        ]
        if audit_values:
            cursor.executemany(
                """INSERT INTO reconciliation_audit
                   (run_id, decision_id, transaction_id, bank_transaction_id,
                    transaction_reference, action, reconciliation_status,
                    amount_difference_inr, date_difference_days, reason)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                audit_values,
            )
        connection.commit()
    except Exception as exc:
        connection.rollback()
        if isinstance(exc, DatabaseLoadError):
            raise
        if isinstance(exc, MySQLError):
            raise DatabaseLoadError(
                f"MySQL import failed; all inserts were rolled back: {exc}"
            ) from exc
        raise
    finally:
        cursor.close()

    row_counts = {name: len(frame) for name, frame in datasets.items()}
    row_counts.update(
        {
            "reconciliation_runs": 1,
            "reconciliation_results": len(reconciliation.results),
            "reconciliation_exceptions": len(exception_rows),
            "reconciliation_audit": len(reconciliation.audit_log),
        }
    )
    return DatabaseLoadResult(run_id, row_counts, reconciliation)
