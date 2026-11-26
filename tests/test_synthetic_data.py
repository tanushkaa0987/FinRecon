"""Tests for synthetic dataset shape, repeatability, and integrity checks."""

from pathlib import Path

import pandas as pd
import pytest

from finrecon.data_validation import DataValidationError, validate_datasets
from finrecon.synthetic_data import (
    DEFAULT_SEED,
    generate_synthetic_datasets,
    save_synthetic_datasets,
)


@pytest.fixture(scope="module")
def datasets() -> dict[str, pd.DataFrame]:
    return generate_synthetic_datasets(seed=DEFAULT_SEED)


def test_generator_returns_related_datasets_with_required_volume(
    datasets: dict[str, pd.DataFrame],
) -> None:
    assert set(datasets) == {
        "customers",
        "transactions",
        "bank_statements",
        "settlements",
        "disputes",
    }
    assert len(datasets["transactions"]) >= 10_000
    assert datasets["customers"]["customer_id"].is_unique
    assert datasets["transactions"]["transaction_id"].is_unique
    validate_datasets(datasets)


def test_generator_is_reproducible_for_same_seed(
    datasets: dict[str, pd.DataFrame],
) -> None:
    repeated = generate_synthetic_datasets(seed=DEFAULT_SEED)
    for name, dataframe in datasets.items():
        pd.testing.assert_frame_equal(dataframe, repeated[name])


def test_expected_discrepancy_scenarios_are_present(
    datasets: dict[str, pd.DataFrame],
) -> None:
    transaction_scenarios = set(datasets["transactions"]["synthetic_scenario"])
    assert {
        "matched",
        "missing_from_bank",
        "amount_mismatch",
        "date_mismatch",
        "duplicate_in_bank",
        "not_applicable_failed",
        "not_applicable_pending",
    }.issubset(transaction_scenarios)

    bank_scenarios = set(datasets["bank_statements"]["synthetic_scenario"])
    assert {"duplicate_copy", "missing_from_ledger"}.issubset(bank_scenarios)
    assert "FAILED" in set(datasets["transactions"]["transaction_status"])
    assert "DELAYED" in set(datasets["settlements"]["settlement_status"])
    assert not datasets["disputes"].empty


def test_validator_rejects_missing_primary_id(
    datasets: dict[str, pd.DataFrame],
) -> None:
    changed = {name: frame.copy() for name, frame in datasets.items()}
    changed["transactions"].loc[0, "transaction_id"] = " "

    with pytest.raises(DataValidationError, match="transactions.transaction_id.*missing"):
        validate_datasets(changed)


def test_validator_rejects_duplicate_primary_id(
    datasets: dict[str, pd.DataFrame],
) -> None:
    changed = {name: frame.copy() for name, frame in datasets.items()}
    changed["customers"].loc[1, "customer_id"] = changed["customers"].loc[
        0, "customer_id"
    ]

    with pytest.raises(DataValidationError, match="customers.customer_id.*duplicate"):
        validate_datasets(changed)


def test_validator_rejects_non_positive_amount(
    datasets: dict[str, pd.DataFrame],
) -> None:
    changed = {name: frame.copy() for name, frame in datasets.items()}
    changed["transactions"].loc[0, "amount_inr"] = 0

    with pytest.raises(DataValidationError, match="transactions.amount_inr.*non-positive"):
        validate_datasets(changed)


def test_validator_rejects_infinite_amount(
    datasets: dict[str, pd.DataFrame],
) -> None:
    changed = {name: frame.copy() for name, frame in datasets.items()}
    changed["transactions"].loc[0, "amount_inr"] = float("inf")

    with pytest.raises(DataValidationError, match="transactions.amount_inr"):
        validate_datasets(changed)


def test_validator_rejects_inconsistent_bank_reference(
    datasets: dict[str, pd.DataFrame],
) -> None:
    changed = {name: frame.copy() for name, frame in datasets.items()}
    changed["bank_statements"].loc[0, "transaction_reference"] = "WRONG-REFERENCE"

    with pytest.raises(
        DataValidationError, match="bank_statements.transaction_reference.*inconsistent"
    ):
        validate_datasets(changed)


def test_csv_writer_saves_all_five_datasets(
    datasets: dict[str, pd.DataFrame], tmp_path: Path
) -> None:
    saved_paths = save_synthetic_datasets(datasets, tmp_path)

    assert {path.name for path in saved_paths} == {
        "customers.csv",
        "transactions.csv",
        "bank_statements.csv",
        "settlements.csv",
        "disputes.csv",
    }
    loaded_transactions = pd.read_csv(tmp_path / "transactions.csv")
    assert len(loaded_transactions) == len(datasets["transactions"])
    assert loaded_transactions["transaction_id"].is_unique


def test_generator_requires_at_least_ten_thousand_transactions() -> None:
    with pytest.raises(ValueError, match="at least 10,000"):
        generate_synthetic_datasets(transaction_count=9_999)
