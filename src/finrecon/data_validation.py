"""Integrity checks for FinRecon's related synthetic datasets."""

from collections.abc import Mapping

import numpy as np
import pandas as pd


class DataValidationError(ValueError):
    """Raised when a generated dataset violates a basic integrity rule."""


PRIMARY_KEYS = {
    "customers": "customer_id",
    "transactions": "transaction_id",
    "bank_statements": "bank_transaction_id",
    "settlements": "settlement_id",
    "disputes": "dispute_id",
}

AMOUNT_COLUMNS = {
    "transactions": "amount_inr",
    "bank_statements": "amount_inr",
    "settlements": "settlement_amount_inr",
    "disputes": "disputed_amount_inr",
}


def _is_missing_identifier(values: pd.Series) -> pd.Series:
    """Treat both null and whitespace-only identifiers as missing."""
    return values.isna() | values.astype("string").str.strip().eq("").fillna(True)


def validate_datasets(datasets: Mapping[str, pd.DataFrame]) -> None:
    """Raise a readable error for missing/duplicate IDs, invalid amounts,
    or references that point to no corresponding transaction or customer.
    """
    errors: list[str] = []
    missing_tables = set(PRIMARY_KEYS).difference(datasets)
    if missing_tables:
        raise DataValidationError(
            "Missing datasets: " + ", ".join(sorted(missing_tables))
        )

    for table_name, primary_key in PRIMARY_KEYS.items():
        dataframe = datasets[table_name]
        if primary_key not in dataframe.columns:
            errors.append(f"{table_name}.{primary_key} column is missing")
            continue
        missing_count = int(_is_missing_identifier(dataframe[primary_key]).sum())
        if missing_count:
            errors.append(
                f"{table_name}.{primary_key} has {missing_count} missing ID(s)"
            )
        duplicate_count = int(dataframe[primary_key].duplicated().sum())
        if duplicate_count:
            errors.append(
                f"{table_name}.{primary_key} has {duplicate_count} duplicate ID(s)"
            )

    for table_name, amount_column in AMOUNT_COLUMNS.items():
        dataframe = datasets[table_name]
        if amount_column not in dataframe.columns:
            errors.append(f"{table_name}.{amount_column} column is missing")
            continue
        amounts = pd.to_numeric(dataframe[amount_column], errors="coerce")
        invalid = amounts.isna() | ~np.isfinite(amounts) | (amounts <= 0)
        if int(invalid.sum()):
            errors.append(
                f"{table_name}.{amount_column} has {int(invalid.sum())} "
                "missing, non-numeric, or non-positive amount(s)"
            )

    customer_ids = set(datasets["customers"]["customer_id"].dropna())
    transaction_ids = set(datasets["transactions"]["transaction_id"].dropna())
    transactions = datasets["transactions"].set_index("transaction_id")

    if "customer_id" in datasets["transactions"].columns:
        orphan_customers = ~datasets["transactions"]["customer_id"].isin(customer_ids)
        if int(orphan_customers.sum()):
            errors.append(
                "transactions.customer_id contains "
                f"{int(orphan_customers.sum())} unknown customer reference(s)"
            )

    for table_name in ("bank_statements", "settlements", "disputes"):
        dataframe = datasets[table_name]
        if "transaction_id" not in dataframe.columns:
            errors.append(f"{table_name}.transaction_id column is missing")
            continue
        references = dataframe["transaction_id"].astype("string").str.strip()
        linked = references.notna() & references.ne("")
        orphan_count = int((linked & ~references.isin(transaction_ids)).sum())
        if orphan_count:
            errors.append(
                f"{table_name}.transaction_id contains {orphan_count} "
                "unknown transaction reference(s)"
            )

        if table_name == "bank_statements" and {
            "transaction_reference",
            "transaction_id",
        }.issubset(dataframe.columns):
            linked_rows = dataframe.loc[linked]
            expected_references = linked_rows["transaction_id"].map(
                transactions["transaction_reference"]
            )
            inconsistent = (
                linked_rows["transaction_reference"].astype("string")
                != expected_references.astype("string")
            )
            if int(inconsistent.sum()):
                errors.append(
                    "bank_statements.transaction_reference is inconsistent with "
                    f"the linked transaction on {int(inconsistent.sum())} row(s)"
                )

    if errors:
        raise DataValidationError("Dataset validation failed:\n- " + "\n- ".join(errors))
