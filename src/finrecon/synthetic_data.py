"""Create reproducible synthetic finance operations datasets for FinRecon."""

from pathlib import Path

import numpy as np
import pandas as pd

from finrecon.data_validation import validate_datasets


DEFAULT_SEED = 2026
DEFAULT_TRANSACTION_COUNT = 10_000
START_DATE = pd.Timestamp("2025-01-01")
END_DATE = pd.Timestamp("2025-12-31 23:59:59")
PAYMENT_METHODS = ("UPI", "IMPS", "NEFT", "CARD", "RTGS")
PAYMENT_METHOD_WEIGHTS = (0.60, 0.12, 0.12, 0.13, 0.03)


def _random_dates(
    rng: np.random.Generator,
    count: int,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.DatetimeIndex:
    """Return random timestamps between two inclusive calendar dates."""
    span_seconds = int((end - start).total_seconds())
    offsets = rng.integers(0, span_seconds + 1, size=count)
    return pd.DatetimeIndex(start + pd.to_timedelta(offsets, unit="s"))


def _make_customers(rng: np.random.Generator, count: int) -> pd.DataFrame:
    cities = (
        ("Mumbai", "Maharashtra"),
        ("Pune", "Maharashtra"),
        ("Bengaluru", "Karnataka"),
        ("Hyderabad", "Telangana"),
        ("Chennai", "Tamil Nadu"),
        ("New Delhi", "Delhi"),
        ("Ahmedabad", "Gujarat"),
        ("Kolkata", "West Bengal"),
        ("Jaipur", "Rajasthan"),
        ("Kochi", "Kerala"),
    )
    city_indices = rng.integers(0, len(cities), size=count)
    created_dates = _random_dates(
        rng, count, pd.Timestamp("2020-01-01"), START_DATE
    )
    return pd.DataFrame(
        {
            "customer_id": [f"CUST{n:07d}" for n in range(1, count + 1)],
            "customer_name": [
                f"Synthetic Customer {n:07d}" for n in range(1, count + 1)
            ],
            "customer_type": rng.choice(
                ["INDIVIDUAL", "BUSINESS"], size=count, p=[0.92, 0.08]
            ),
            "city": [cities[index][0] for index in city_indices],
            "state": [cities[index][1] for index in city_indices],
            "customer_since": created_dates,
            "risk_tier": rng.choice(
                ["LOW", "MEDIUM", "HIGH"], size=count, p=[0.72, 0.23, 0.05]
            ),
        }
    )


def _make_transactions(
    rng: np.random.Generator, count: int, customers: pd.DataFrame
) -> pd.DataFrame:
    success_count = round(count * 0.95)
    failed_count = round(count * 0.03)
    pending_count = count - success_count - failed_count
    statuses = np.array(
        ["SUCCESS"] * success_count
        + ["FAILED"] * failed_count
        + ["PENDING"] * pending_count,
        dtype=object,
    )
    rng.shuffle(statuses)

    scenarios = np.full(count, "", dtype=object)
    success_indices = np.flatnonzero(statuses == "SUCCESS")
    rng.shuffle(success_indices)
    scenario_counts = {
        "missing_from_bank": round(success_count * 0.032),
        "amount_mismatch": round(success_count * 0.026),
        "date_mismatch": round(success_count * 0.021),
        "duplicate_in_bank": round(success_count * 0.016),
    }
    cursor = 0
    for scenario, scenario_count in scenario_counts.items():
        scenarios[success_indices[cursor : cursor + scenario_count]] = scenario
        cursor += scenario_count
    scenarios[success_indices[cursor:]] = "matched"
    scenarios[statuses == "FAILED"] = "not_applicable_failed"
    scenarios[statuses == "PENDING"] = "not_applicable_pending"

    amounts = np.clip(
        np.round(rng.lognormal(mean=6.1, sigma=1.15, size=count), 2),
        10.0,
        250_000.0,
    )
    dates = _random_dates(rng, count, START_DATE, END_DATE)
    return pd.DataFrame(
        {
            "transaction_id": [f"TXN{n:09d}" for n in range(1, count + 1)],
            "transaction_reference": [
                f"PAYREF{n:010d}" for n in range(1, count + 1)
            ],
            "customer_id": rng.choice(
                customers["customer_id"].to_numpy(), size=count
            ),
            "transaction_timestamp": dates,
            "amount_inr": amounts,
            "currency": "INR",
            "payment_method": rng.choice(
                PAYMENT_METHODS, size=count, p=PAYMENT_METHOD_WEIGHTS
            ),
            "transaction_status": statuses,
            "channel": rng.choice(
                ["MOBILE_APP", "WEB", "POS", "API"],
                size=count,
                p=[0.62, 0.20, 0.12, 0.06],
            ),
            "merchant_category": rng.choice(
                [
                    "GROCERY", "UTILITIES", "TRAVEL", "FOOD", "RETAIL",
                    "HEALTHCARE", "EDUCATION", "OTHER",
                ],
                size=count,
                p=[0.18, 0.15, 0.11, 0.14, 0.19, 0.08, 0.06, 0.09],
            ),
            "synthetic_scenario": scenarios,
        }
    )


def _make_bank_statements(
    rng: np.random.Generator, transactions: pd.DataFrame
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    bank_number = 1

    def add_row(
        transaction: pd.Series | None,
        amount: float,
        value_date: pd.Timestamp,
        scenario: str,
        reference: str | None = None,
    ) -> None:
        nonlocal bank_number
        transaction_id = "" if transaction is None else transaction["transaction_id"]
        transaction_reference = reference or (
            f"BNKREF{bank_number:010d}"
            if transaction is None
            else transaction["transaction_reference"]
        )
        rows.append(
            {
                "bank_transaction_id": f"BANK{bank_number:010d}",
                "transaction_id": transaction_id,
                "transaction_reference": transaction_reference,
                "value_date": value_date,
                "amount_inr": round(float(amount), 2),
                "currency": "INR",
                "payment_method": "NEFT" if transaction is None else transaction["payment_method"],
                "bank_status": "CREDITED",
                "synthetic_scenario": scenario,
            }
        )
        bank_number += 1

    successful = transactions.loc[transactions["transaction_status"] == "SUCCESS"]
    for _, transaction in successful.iterrows():
        scenario = str(transaction["synthetic_scenario"])
        txn_date = pd.Timestamp(transaction["transaction_timestamp"])
        amount = float(transaction["amount_inr"])
        if scenario == "missing_from_bank":
            continue
        if scenario == "amount_mismatch":
            difference = float(rng.integers(100, 50_001)) / 100
            adjusted = amount + difference
            if adjusted > 250_000:
                adjusted = amount - difference
            add_row(
                transaction, adjusted,
                txn_date + pd.Timedelta(days=int(rng.integers(1, 4))), scenario
            )
        elif scenario == "date_mismatch":
            add_row(
                transaction, amount,
                txn_date + pd.Timedelta(days=int(rng.integers(7, 11))), scenario
            )
        elif scenario == "duplicate_in_bank":
            value_date = txn_date + pd.Timedelta(days=int(rng.integers(1, 4)))
            add_row(transaction, amount, value_date, "duplicate_original")
            add_row(transaction, amount, value_date, "duplicate_copy")
        else:
            add_row(
                transaction, amount,
                txn_date + pd.Timedelta(days=int(rng.integers(1, 4))), "matched"
            )

    bank_only_count = max(100, round(len(transactions) * 0.01))
    for number in range(1, bank_only_count + 1):
        value_date = _random_dates(
            rng, 1, START_DATE, END_DATE + pd.Timedelta(days=30)
        )[0]
        amount = float(np.round(rng.lognormal(mean=6.1, sigma=1.15), 2))
        add_row(
            None, amount, value_date, "missing_from_ledger",
            reference=f"BNKONLY{number:08d}"
        )
    return pd.DataFrame(rows)


def _make_settlements(
    rng: np.random.Generator, transactions: pd.DataFrame
) -> pd.DataFrame:
    successful = transactions.loc[
        transactions["transaction_status"] == "SUCCESS"
    ].reset_index(drop=True)
    delayed_count = max(1, round(len(successful) * 0.10))
    delayed_indices = set(
        rng.choice(len(successful), size=delayed_count, replace=False).tolist()
    )
    rows = []
    for index, transaction in successful.iterrows():
        delayed = index in delayed_indices
        delay = int(rng.integers(4, 9) if delayed else rng.integers(1, 4))
        rows.append(
            {
                "settlement_id": f"SET{index + 1:09d}",
                "transaction_id": transaction["transaction_id"],
                "payout_reference": f"PAYOUT{index + 1:010d}",
                "settlement_date": pd.Timestamp(
                    transaction["transaction_timestamp"]
                ).normalize() + pd.Timedelta(days=delay),
                "settlement_amount_inr": transaction["amount_inr"],
                "currency": "INR",
                "settlement_status": "DELAYED" if delayed else "SETTLED",
                "delay_days": delay,
            }
        )
    return pd.DataFrame(rows)


def _make_disputes(
    rng: np.random.Generator, transactions: pd.DataFrame
) -> pd.DataFrame:
    dispute_count = max(1, round(len(transactions) * 0.018))
    selected = rng.choice(len(transactions), size=dispute_count, replace=False)
    reasons = [
        "DUPLICATE_CHARGE", "GOODS_NOT_RECEIVED", "UNRECOGNIZED_TRANSACTION",
        "INCORRECT_AMOUNT", "SERVICE_NOT_PROVIDED",
    ]
    statuses = ["OPEN", "UNDER_REVIEW", "WON", "LOST", "ACCEPTED"]
    rows = []
    for number, index in enumerate(selected, start=1):
        transaction = transactions.iloc[int(index)]
        txn_date = pd.Timestamp(transaction["transaction_timestamp"]).normalize()
        status = str(rng.choice(statuses, p=[0.24, 0.22, 0.25, 0.16, 0.13]))
        opened = txn_date + pd.Timedelta(days=int(rng.integers(1, 61)))
        resolved = (
            opened + pd.Timedelta(days=int(rng.integers(3, 31)))
            if status in {"WON", "LOST", "ACCEPTED"}
            else pd.NaT
        )
        amount = float(transaction["amount_inr"])
        disputed = round(amount * float(rng.uniform(0.25, 1.0)), 2)
        rows.append(
            {
                "dispute_id": f"DSP{number:08d}",
                "transaction_id": transaction["transaction_id"],
                "dispute_reason": str(rng.choice(reasons)),
                "disputed_amount_inr": min(disputed, amount),
                "currency": "INR",
                "opened_date": opened,
                "dispute_status": status,
                "resolution_date": resolved,
            }
        )
    return pd.DataFrame(rows)


def generate_synthetic_datasets(
    seed: int = DEFAULT_SEED,
    transaction_count: int = 10_000,
) -> dict[str, pd.DataFrame]:
    """Generate validated, reproducible CSV-ready datasets (10,000+ rows)."""
    if transaction_count < 10_000:
        raise ValueError("transaction_count must be at least 10,000.")
    if seed < 0:
        raise ValueError("seed must be a non-negative integer.")

    rng = np.random.default_rng(seed)
    customers = _make_customers(rng, max(3_500, round(transaction_count * 0.35)))
    transactions = _make_transactions(rng, transaction_count, customers)
    datasets = {
        "customers": customers,
        "transactions": transactions,
        "bank_statements": _make_bank_statements(rng, transactions),
        "settlements": _make_settlements(rng, transactions),
        "disputes": _make_disputes(rng, transactions),
    }
    validate_datasets(datasets)
    return datasets


def save_synthetic_datasets(
    datasets: dict[str, pd.DataFrame], output_directory: Path | str
) -> list[Path]:
    """Validate and write each dataset as CSV to the selected directory."""
    validate_datasets(datasets)
    output_path = Path(output_directory)
    output_path.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, dataframe in datasets.items():
        path = output_path / f"{name}.csv"
        dataframe.to_csv(path, index=False, date_format="%Y-%m-%d %H:%M:%S")
        paths.append(path)
    return paths
