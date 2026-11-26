"""Business-rule tests for the independent reconciliation engine."""

import pandas as pd
import pytest

from finrecon.reconciliation import (
    ReconciliationInputError,
    reconcile_transactions,
)


def transaction(
    transaction_id: str = "TXN-1",
    reference: str = "REF-1",
    amount: float = 100.0,
    timestamp: str = "2025-01-01 10:30:00",
    status: str = "SUCCESS",
    scenario: str = "missing_from_bank",
) -> dict[str, object]:
    return {
        "transaction_id": transaction_id,
        "transaction_reference": reference,
        "transaction_timestamp": timestamp,
        "amount_inr": amount,
        "transaction_status": status,
        # Deliberately misleading label: the engine must ignore this field.
        "synthetic_scenario": scenario,
    }


def bank_row(
    bank_id: str = "BANK-1",
    reference: str = "REF-1",
    amount: float = 100.0,
    value_date: str = "2025-01-02",
    scenario: str = "duplicate_copy",
) -> dict[str, object]:
    return {
        "bank_transaction_id": bank_id,
        "transaction_reference": reference,
        "value_date": value_date,
        "amount_inr": amount,
        "synthetic_scenario": scenario,
    }


def run(tx_rows: list[dict[str, object]], bank_rows: list[dict[str, object]], **kwargs):
    tx_columns = [
        "transaction_id", "transaction_reference", "transaction_timestamp",
        "amount_inr", "transaction_status", "synthetic_scenario",
    ]
    bank_columns = [
        "bank_transaction_id", "transaction_reference", "value_date",
        "amount_inr", "synthetic_scenario",
    ]
    return reconcile_transactions(
        pd.DataFrame(tx_rows, columns=tx_columns),
        pd.DataFrame(bank_rows, columns=bank_columns),
        **kwargs,
    )


def test_reference_matching_ignores_scenario_labels_and_uses_tolerances() -> None:
    report = run(
        [transaction(scenario="missing_from_bank")],
        [bank_row(reference=" ref-1 ", amount=100.50, value_date="2025-01-04",
                  scenario="missing_from_ledger")],
    )

    result = report.results.iloc[0]
    assert result["reconciliation_status"] == "matched"
    assert result["bank_transaction_id"] == "BANK-1"
    assert result["discrepancy_reasons"] == ""
    assert report.summary.set_index("metric").loc[
        "reconciliation_rate_pct", "value"
    ] == 100.0


def test_amount_mismatch_is_reported_for_manual_review() -> None:
    report = run(
        [transaction()],
        [bank_row(amount=104.25)],
    )

    assert report.results.loc[0, "reconciliation_status"] == "amount_mismatch"
    assert report.results.loc[0, "amount_difference_inr"] == pytest.approx(4.25)
    assert "amount_mismatch" in report.exceptions.loc[0, "discrepancy_reasons"]


def test_date_mismatch_uses_calendar_day_difference() -> None:
    report = run(
        [transaction(timestamp="2025-01-01 23:50:00")],
        [bank_row(value_date="2025-01-06 00:05:00")],
    )

    assert report.results.loc[0, "reconciliation_status"] == "date_mismatch"
    assert report.results.loc[0, "date_difference_days"] == 5


def test_amount_and_date_mismatch_are_both_recorded() -> None:
    report = run(
        [transaction()],
        [bank_row(amount=110, value_date="2025-01-10")],
    )

    row = report.results.iloc[0]
    assert row["reconciliation_status"] == "amount_and_date_mismatch"
    assert row["discrepancy_reasons"] == "amount_mismatch;date_mismatch"


def test_successful_transaction_missing_from_bank_is_exception() -> None:
    report = run([transaction()], [])

    row = report.results.iloc[0]
    assert row["reconciliation_status"] == "missing_from_bank"
    assert row["bank_transaction_id"] == ""
    assert len(report.exceptions) == 1
    assert report.audit_log.loc[0, "action"] == "no_bank_candidate"


def test_blank_reference_is_not_used_to_create_a_false_match() -> None:
    report = run(
        [transaction(reference="")],
        [bank_row(reference="")],
    )

    assert report.results["reconciliation_status"].tolist() == [
        "missing_from_bank",
        "bank_only",
    ]
    assert report.results.iloc[0]["bank_reference"] == ""
    assert "missing_transaction_reference" in report.results.iloc[0][
        "discrepancy_reasons"
    ]


def test_unreferenced_bank_row_is_reported_as_bank_only() -> None:
    report = run([], [bank_row(reference="BANK-ONLY-REF")])

    row = report.results.iloc[0]
    assert row["transaction_id"] == ""
    assert row["reconciliation_status"] == "bank_only"
    assert row["bank_reference"] == "BANK-ONLY-REF"


def test_duplicate_bank_entries_choose_one_and_do_not_double_count() -> None:
    report = run(
        [transaction()],
        [
            bank_row(bank_id="BANK-BAD", amount=90),
            bank_row(bank_id="BANK-GOOD", amount=100),
        ],
    )

    assert len(report.results) == 1
    row = report.results.iloc[0]
    assert row["reconciliation_status"] == "duplicate_bank_entry"
    assert row["bank_transaction_id"] == "BANK-GOOD"
    assert row["duplicate_bank_transaction_ids"] == "BANK-BAD"
    assert report.audit_log["action"].tolist() == [
        "selected_primary_duplicate_candidate",
        "duplicate_bank_entry_excluded",
    ]
    summary = report.summary.set_index("metric")["value"]
    assert summary["duplicate_bank_entries"] == 1
    assert summary["ledger_transactions"] == 1


def test_duplicate_bank_only_references_keep_one_bank_only_row() -> None:
    report = run(
        [],
        [
            bank_row(bank_id="BANK-1", reference="UNKNOWN"),
            bank_row(bank_id="BANK-2", reference="UNKNOWN"),
        ],
    )

    assert report.results["reconciliation_status"].tolist() == [
        "bank_only",
        "duplicate_bank_entry",
    ]
    assert report.summary.set_index("metric").loc[
        "duplicate_bank_entries", "value"
    ] == 1


@pytest.mark.parametrize(
    ("status", "expected"),
    [("FAILED", "failed_transaction"), ("PENDING", "pending_transaction")],
)
def test_failed_and_pending_transactions_are_not_marked_missing(
    status: str, expected: str
) -> None:
    report = run([transaction(status=status)], [])

    assert report.results.loc[0, "reconciliation_status"] == expected


def test_duplicate_internal_references_are_rejected_as_ambiguous() -> None:
    with pytest.raises(ReconciliationInputError, match="references must be unique"):
        run(
            [transaction(transaction_id="T1"), transaction(transaction_id="T2")],
            [],
        )


def test_duplicate_record_ids_and_invalid_dates_are_rejected() -> None:
    duplicate_ids = [
        transaction(transaction_id="SAME"),
        transaction(transaction_id="SAME", reference="REF-2"),
    ]
    with pytest.raises(ReconciliationInputError, match="transaction_id values must be unique"):
        run(duplicate_ids, [])

    with pytest.raises(ReconciliationInputError, match="invalid dates"):
        run([transaction(timestamp="not-a-date")], [])


@pytest.mark.parametrize(
    ("amount_tolerance", "date_tolerance"),
    [(-0.01, 3), (float("inf"), 3), (0.5, -1), (0.5, 1.5)],
)
def test_invalid_tolerances_are_rejected(
    amount_tolerance: float, date_tolerance: int
) -> None:
    with pytest.raises(ReconciliationInputError):
        run(
            [transaction()],
            [bank_row()],
            amount_tolerance_inr=amount_tolerance,
            date_tolerance_days=date_tolerance,
        )


def test_empty_inputs_return_empty_results_and_zero_rate() -> None:
    transactions = pd.DataFrame(
        columns=[
            "transaction_id", "transaction_reference", "transaction_timestamp",
            "amount_inr", "transaction_status",
        ]
    )
    bank = pd.DataFrame(
        columns=["bank_transaction_id", "transaction_reference", "value_date", "amount_inr"]
    )

    report = reconcile_transactions(transactions, bank)

    assert report.results.empty
    assert report.exceptions.empty
    assert report.audit_log.empty
    assert report.summary.set_index("metric").loc[
        "reconciliation_rate_pct", "value"
    ] == 0.0


def test_missing_required_column_and_invalid_amount_raise_clear_errors() -> None:
    tx = pd.DataFrame([transaction()]).drop(columns="amount_inr")
    with pytest.raises(ReconciliationInputError, match="amount_inr"):
        reconcile_transactions(tx, pd.DataFrame([bank_row()]))

    tx = pd.DataFrame([transaction(amount=float("nan"))])
    with pytest.raises(ReconciliationInputError, match="finite, positive"):
        reconcile_transactions(tx, pd.DataFrame([bank_row()]))


def test_audit_covers_each_ledger_decision_and_each_bank_record() -> None:
    report = run(
        [transaction(), transaction(transaction_id="TXN-2", reference="REF-2")],
        [bank_row(), bank_row(bank_id="BANK-2", reference="REF-EXTRA")],
    )

    assert set(report.audit_log["transaction_id"]) == {"", "TXN-1", "TXN-2"}
    assert set(report.audit_log["bank_transaction_id"]) == {"", "BANK-1", "BANK-2"}
    summary = report.summary.set_index("metric")["value"]
    assert summary["matched_transactions"] == 1
    assert summary["missing_from_bank"] == 1
    assert summary["bank_only_rows"] == 1
    assert summary["manual_review_rows"] == 2
