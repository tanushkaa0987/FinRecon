"""Reference-led transaction reconciliation with an auditable decision trail."""

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


class ReconciliationInputError(ValueError):
    """Raised when an input table or tolerance cannot be reconciled safely."""


@dataclass(frozen=True)
class ReconciliationReport:
    """Tabular reconciliation output, manual-review exceptions, and audit trail."""

    results: pd.DataFrame
    exceptions: pd.DataFrame
    audit_log: pd.DataFrame
    summary: pd.DataFrame


TRANSACTION_COLUMNS = {
    "transaction_id",
    "transaction_reference",
    "transaction_timestamp",
    "amount_inr",
    "transaction_status",
}
BANK_COLUMNS = {
    "bank_transaction_id",
    "transaction_reference",
    "value_date",
    "amount_inr",
}
TRANSACTION_STATUSES = {"SUCCESS", "FAILED", "PENDING"}
RESULT_COLUMNS = [
    "transaction_id",
    "transaction_reference",
    "transaction_status",
    "transaction_amount_inr",
    "bank_transaction_id",
    "bank_reference",
    "bank_amount_inr",
    "amount_difference_inr",
    "transaction_date",
    "bank_value_date",
    "date_difference_days",
    "duplicate_bank_transaction_ids",
    "candidate_bank_count",
    "reconciliation_status",
    "discrepancy_reasons",
]
AUDIT_COLUMNS = [
    "decision_id",
    "transaction_id",
    "bank_transaction_id",
    "transaction_reference",
    "action",
    "reconciliation_status",
    "amount_difference_inr",
    "date_difference_days",
    "reason",
]


def _normalized_references(values: pd.Series) -> pd.Series:
    """Normalize reference case and surrounding whitespace for exact matching."""
    return values.astype("string").str.strip().str.upper().fillna("")


def _raw_reference(value: Any) -> str:
    """Represent blank references as an empty string in outputs, not ``nan``."""
    return "" if pd.isna(value) else str(value)


def _validate_input(
    transactions: pd.DataFrame,
    bank_statements: pd.DataFrame,
    amount_tolerance_inr: float,
    date_tolerance_days: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if not isinstance(transactions, pd.DataFrame) or not isinstance(
        bank_statements, pd.DataFrame
    ):
        raise ReconciliationInputError("Both inputs must be Pandas DataFrames.")

    if (
        isinstance(amount_tolerance_inr, bool)
        or not isinstance(amount_tolerance_inr, (int, float, np.number))
        or not np.isfinite(amount_tolerance_inr)
        or amount_tolerance_inr < 0
    ):
        raise ReconciliationInputError(
            "amount_tolerance_inr must be a finite, non-negative number."
        )
    if (
        isinstance(date_tolerance_days, bool)
        or not isinstance(date_tolerance_days, (int, np.integer))
        or date_tolerance_days < 0
    ):
        raise ReconciliationInputError(
            "date_tolerance_days must be a non-negative whole number."
        )

    missing_transactions = sorted(TRANSACTION_COLUMNS - set(transactions.columns))
    if missing_transactions:
        raise ReconciliationInputError(
            "Transactions are missing required columns: "
            + ", ".join(missing_transactions)
        )
    missing_bank = sorted(BANK_COLUMNS - set(bank_statements.columns))
    if missing_bank:
        raise ReconciliationInputError(
            "Bank statements are missing required columns: "
            + ", ".join(missing_bank)
        )

    tx = transactions.copy(deep=True).reset_index(drop=True)
    bank = bank_statements.copy(deep=True).reset_index(drop=True)
    for frame, key, label in (
        (tx, "transaction_id", "transaction_id"),
        (bank, "bank_transaction_id", "bank_transaction_id"),
    ):
        ids = frame[key].astype("string").str.strip()
        if ids.isna().any() or ids.eq("").any():
            raise ReconciliationInputError(f"{label} values cannot be blank.")
        if ids.duplicated().any():
            raise ReconciliationInputError(f"{label} values must be unique.")
        frame[key] = ids

    tx["_reference_key"] = _normalized_references(tx["transaction_reference"])
    bank["_reference_key"] = _normalized_references(bank["transaction_reference"])
    linked_tx_refs = tx.loc[tx["_reference_key"].ne(""), "_reference_key"]
    if linked_tx_refs.duplicated().any():
        raise ReconciliationInputError(
            "Non-blank transaction references must be unique in the internal ledger."
        )

    tx_amount = pd.to_numeric(tx["amount_inr"], errors="coerce")
    bank_amount = pd.to_numeric(bank["amount_inr"], errors="coerce")
    for values, label in ((tx_amount, "transactions.amount_inr"),
                          (bank_amount, "bank_statements.amount_inr")):
        invalid = values.isna() | ~np.isfinite(values) | (values <= 0)
        if invalid.any():
            raise ReconciliationInputError(
                f"{label} must contain finite, positive numeric values."
            )
    tx["_amount"] = tx_amount.astype(float)
    bank["_amount"] = bank_amount.astype(float)

    tx_dates = pd.to_datetime(tx["transaction_timestamp"], errors="coerce")
    bank_dates = pd.to_datetime(bank["value_date"], errors="coerce")
    if tx_dates.isna().any():
        raise ReconciliationInputError(
            "transactions.transaction_timestamp contains missing or invalid dates."
        )
    if bank_dates.isna().any():
        raise ReconciliationInputError(
            "bank_statements.value_date contains missing or invalid dates."
        )
    tx["_date"] = tx_dates
    bank["_date"] = bank_dates

    statuses = tx["transaction_status"].astype("string").str.strip().str.upper()
    invalid_statuses = sorted(set(statuses.dropna()) - TRANSACTION_STATUSES)
    if statuses.isna().any() or invalid_statuses:
        raise ReconciliationInputError(
            "transaction_status must be SUCCESS, FAILED, or PENDING."
        )
    tx["_status"] = statuses
    return tx, bank


def reconcile_transactions(
    transactions: pd.DataFrame,
    bank_statements: pd.DataFrame,
    *,
    amount_tolerance_inr: float = 0.50,
    date_tolerance_days: int = 3,
) -> ReconciliationReport:
    """Compare internal transactions with bank rows using normalized references.

    A bank reference can be used only once. For duplicate candidates, the row
    with the fewest tolerance breaches, then the smallest amount/date difference,
    then the lowest bank ID is selected as the representative. Extra rows are
    explicitly logged as duplicate entries rather than counted as payments.
    ``synthetic_scenario`` and all other non-required columns are ignored.
    """
    tx, bank = _validate_input(
        transactions, bank_statements, amount_tolerance_inr, date_tolerance_days
    )
    amount_tolerance = float(amount_tolerance_inr)
    date_tolerance = int(date_tolerance_days)
    bank_groups = {
        reference: group.index.tolist()
        for reference, group in bank.loc[bank["_reference_key"].ne("")].groupby(
            "_reference_key", sort=False
        )
    }

    result_rows: list[dict[str, Any]] = []
    audit_rows: list[dict[str, Any]] = []
    consumed_bank_rows: set[int] = set()

    def candidate_differences(tx_row: pd.Series, bank_index: int) -> tuple[float, int]:
        bank_row = bank.loc[bank_index]
        amount_difference = float(bank_row["_amount"] - tx_row["_amount"])
        days = int(
            (bank_row["_date"].normalize() - tx_row["_date"].normalize()).days
        )
        return amount_difference, days

    def audit(
        tx_id: str,
        bank_id: str,
        reference: str,
        action: str,
        status: str,
        amount_difference: float | None,
        days: int | None,
        reason: str,
    ) -> None:
        audit_rows.append(
            {
                "decision_id": f"DEC{len(audit_rows) + 1:09d}",
                "transaction_id": tx_id,
                "bank_transaction_id": bank_id,
                "transaction_reference": reference,
                "action": action,
                "reconciliation_status": status,
                "amount_difference_inr": amount_difference,
                "date_difference_days": days,
                "reason": reason,
            }
        )

    for _, tx_row in tx.iterrows():
        tx_id = str(tx_row["transaction_id"])
        tx_ref = _raw_reference(tx_row["transaction_reference"])
        reference_key = str(tx_row["_reference_key"])
        candidates = bank_groups.get(reference_key, []) if reference_key else []
        tx_status = str(tx_row["_status"])

        candidate_details = []
        for bank_index in candidates:
            amount_diff, days_diff = candidate_differences(tx_row, bank_index)
            breaches = int(abs(amount_diff) > amount_tolerance) + int(
                abs(days_diff) > date_tolerance
            )
            candidate_details.append(
                (bank_index, amount_diff, days_diff, breaches)
            )
        candidate_details.sort(
            key=lambda item: (
                item[3], abs(item[1]), abs(item[2]),
                str(bank.loc[item[0], "bank_transaction_id"]),
            )
        )

        selected = candidate_details[0] if candidate_details else None
        selected_bank = bank.loc[selected[0]] if selected else None
        amount_diff = selected[1] if selected else None
        days_diff = selected[2] if selected else None
        duplicate_candidates = candidate_details[1:]
        for bank_index, _, _, _ in candidate_details:
            consumed_bank_rows.add(bank_index)

        reasons: list[str] = []
        if selected is None:
            if tx_status == "FAILED":
                status = "failed_transaction"
                reasons.append("transaction_status_failed")
            elif tx_status == "PENDING":
                status = "pending_transaction"
                reasons.append("transaction_status_pending")
            else:
                status = "missing_from_bank"
                reasons.append("missing_bank_reference")
                if not reference_key:
                    reasons.append("missing_transaction_reference")
        elif tx_status in {"FAILED", "PENDING"}:
            status = "failed_transaction" if tx_status == "FAILED" else "pending_transaction"
            reasons.append(
                "transaction_status_failed"
                if tx_status == "FAILED"
                else "transaction_status_pending"
            )
            reasons.append("bank_entry_present_for_non_success_transaction")
        else:
            amount_mismatch = abs(float(amount_diff)) > amount_tolerance
            date_mismatch = abs(int(days_diff)) > date_tolerance
            if amount_mismatch:
                reasons.append("amount_mismatch")
            if date_mismatch:
                reasons.append("date_mismatch")
            if duplicate_candidates:
                reasons.insert(0, "duplicate_bank_reference")
                status = "duplicate_bank_entry"
            elif amount_mismatch and date_mismatch:
                status = "amount_and_date_mismatch"
            elif amount_mismatch:
                status = "amount_mismatch"
            elif date_mismatch:
                status = "date_mismatch"
            else:
                status = "matched"

        if not candidates:
            audit(
                tx_id, "", tx_ref,
                "no_bank_candidate",
                status,
                None,
                None,
                ";".join(reasons),
            )
        else:
            for position, (bank_index, candidate_amount_diff, candidate_days, _) in enumerate(
                candidate_details
            ):
                bank_row = bank.loc[bank_index]
                if position > 0:
                    action = "duplicate_bank_entry_excluded"
                    reason = "same_transaction_reference_as_selected_bank_entry"
                elif duplicate_candidates:
                    action = "selected_primary_duplicate_candidate"
                    reason = ";".join(reasons)
                elif tx_status != "SUCCESS":
                    action = "bank_entry_for_non_success_transaction"
                    reason = ";".join(reasons)
                elif status == "matched":
                    action = "matched_within_tolerances"
                    reason = "amount_and_calendar_date_within_tolerances"
                else:
                    action = "candidate_requires_review"
                    reason = ";".join(reasons)
                audit(
                    tx_id,
                    str(bank_row["bank_transaction_id"]),
                    _raw_reference(bank_row["transaction_reference"]),
                    action,
                    status,
                    candidate_amount_diff,
                    candidate_days,
                    reason,
                )

        result_rows.append(
            {
                "transaction_id": tx_id,
                "transaction_reference": tx_ref,
                "transaction_status": tx_status,
                "transaction_amount_inr": float(tx_row["_amount"]),
                "bank_transaction_id": (
                    "" if selected_bank is None else selected_bank["bank_transaction_id"]
                ),
                "bank_reference": (
                    ""
                    if selected_bank is None
                    else _raw_reference(selected_bank["transaction_reference"])
                ),
                "bank_amount_inr": (
                    np.nan if selected_bank is None else float(selected_bank["_amount"])
                ),
                "amount_difference_inr": (
                    np.nan if amount_diff is None else float(amount_diff)
                ),
                "transaction_date": tx_row["_date"],
                "bank_value_date": (
                    pd.NaT if selected_bank is None else selected_bank["_date"]
                ),
                "date_difference_days": np.nan if days_diff is None else int(days_diff),
                "duplicate_bank_transaction_ids": ";".join(
                    str(bank.loc[item[0], "bank_transaction_id"])
                    for item in duplicate_candidates
                ),
                "candidate_bank_count": len(candidate_details),
                "reconciliation_status": status,
                "discrepancy_reasons": ";".join(reasons),
            }
        )

    # Unconsumed bank records have no internal transaction with that reference.
    bank_only_indices = [index for index in bank.index if index not in consumed_bank_rows]
    if bank_only_indices:
        bank_only = bank.loc[bank_only_indices].copy()
        bank_only_groups = {
            reference: group.index.tolist()
            for reference, group in bank_only.loc[
                bank_only["_reference_key"].ne("")
            ].groupby("_reference_key", sort=False)
        }
        grouped_indices = {index for group in bank_only_groups.values() for index in group}
        for index in bank_only.index:
            if index not in grouped_indices:
                bank_only_groups[f"__blank_reference_{index}"] = [index]

        for _, indices in bank_only_groups.items():
            indices.sort(key=lambda i: str(bank.loc[i, "bank_transaction_id"]))
            for position, bank_index in enumerate(indices):
                bank_row = bank.loc[bank_index]
                duplicate = position > 0
                status = "duplicate_bank_entry" if duplicate else "bank_only"
                reason = (
                    "duplicate_bank_reference_without_internal_transaction"
                    if duplicate
                    else "bank_reference_not_found_in_internal_ledger"
                )
                audit(
                    "",
                    str(bank_row["bank_transaction_id"]),
                    _raw_reference(bank_row["transaction_reference"]),
                    "duplicate_bank_only_entry" if duplicate else "bank_only_entry",
                    status,
                    None,
                    None,
                    reason,
                )
                result_rows.append(
                    {
                        "transaction_id": "",
                        "transaction_reference": "",
                        "transaction_status": "",
                        "transaction_amount_inr": np.nan,
                        "bank_transaction_id": bank_row["bank_transaction_id"],
                        "bank_reference": _raw_reference(
                            bank_row["transaction_reference"]
                        ),
                        "bank_amount_inr": float(bank_row["_amount"]),
                        "amount_difference_inr": np.nan,
                        "transaction_date": pd.NaT,
                        "bank_value_date": bank_row["_date"],
                        "date_difference_days": np.nan,
                        "duplicate_bank_transaction_ids": "",
                        "candidate_bank_count": 0,
                        "reconciliation_status": status,
                        "discrepancy_reasons": reason,
                    }
                )

    results = pd.DataFrame(result_rows, columns=RESULT_COLUMNS)
    exceptions = results.loc[
        results["reconciliation_status"].ne("matched")
    ].reset_index(drop=True)
    audit_log = pd.DataFrame(audit_rows, columns=AUDIT_COLUMNS)
    summary = _build_summary(results, audit_log, tx)
    return ReconciliationReport(results, exceptions, audit_log, summary)


def _build_summary(
    results: pd.DataFrame, audit_log: pd.DataFrame, transactions: pd.DataFrame
) -> pd.DataFrame:
    """Calculate summary measures only from reconciliation outputs and inputs."""
    status = results["reconciliation_status"]
    reasons = results["discrepancy_reasons"].fillna("")
    successful_count = int((transactions["_status"] == "SUCCESS").sum())
    matched_count = int((status == "matched").sum())
    summary_values: dict[str, int | float] = {
        "ledger_transactions": len(transactions),
        "bank_statement_rows": int((audit_log["bank_transaction_id"] != "").sum()),
        "successful_transactions": successful_count,
        "matched_transactions": matched_count,
        "reconciliation_rate_pct": (
            0.0 if successful_count == 0 else matched_count / successful_count * 100
        ),
        "missing_from_bank": int((status == "missing_from_bank").sum()),
        "bank_only_rows": int((status == "bank_only").sum()),
        "duplicate_bank_entries": int(
            audit_log["action"].isin(
                ["duplicate_bank_entry_excluded", "duplicate_bank_only_entry"]
            ).sum()
        ),
        "amount_mismatch_cases": int(reasons.str.contains("amount_mismatch").sum()),
        "date_mismatch_cases": int(reasons.str.contains("date_mismatch").sum()),
        "failed_transactions": int((status == "failed_transaction").sum()),
        "pending_transactions": int((status == "pending_transaction").sum()),
        "manual_review_rows": int(len(results) - matched_count),
    }
    return pd.DataFrame(
        [{"metric": name, "value": value} for name, value in summary_values.items()]
    )
