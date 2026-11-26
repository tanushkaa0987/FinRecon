# FinRecon reconciliation engine

## Scope and inputs

The independent engine lives in `src/finrecon/reconciliation.py`. It accepts two Pandas DataFrames: an internal transaction ledger and bank statement rows. It does not connect to MySQL, change the Streamlit page, or read `synthetic_scenario` (or any other generator label). It derives each decision from transaction references, statuses, amounts, and dates.

The ledger must include `transaction_id`, `transaction_reference`, `transaction_timestamp`, `amount_inr`, and `transaction_status`. Bank rows must include `bank_transaction_id`, `transaction_reference`, `value_date`, and `amount_inr`. Extra columns are allowed and ignored. IDs must be present and unique in their own input. References are compared after trimming whitespace and converting to uppercase. Non-blank internal references must be unique; an ambiguous ledger fails validation rather than silently choosing a transaction.

Amounts must be finite positive numbers, dates must be parseable, and internal status must be `SUCCESS`, `FAILED`, or `PENDING`. Invalid schemas, IDs, values, references, or tolerances raise `ReconciliationInputError` with an actionable message. Inputs are copied, not modified.

## Matching rules and tolerances

Defaults are an **absolute amount tolerance of INR 0.50** and a **date tolerance of 3 calendar days**. Both boundaries are inclusive: a difference equal to the configured tolerance is accepted. Amount difference is `bank amount - internal amount`; date difference is `bank value date - transaction date`. Date comparisons ignore time of day and preserve a signed day difference in the result.

The engine groups bank rows by normalized transaction reference and evaluates each ledger row:

1. A `FAILED` transaction is `failed_transaction`; a `PENDING` transaction is `pending_transaction`. If a bank row has that reference, the audit records its presence, but the transaction is not called matched.
2. A `SUCCESS` transaction with no bank candidate is `missing_from_bank`. A blank ledger reference is called out in `discrepancy_reasons` as `missing_transaction_reference`.
3. A successful transaction with one bank candidate is `matched` when both differences are within tolerance. If only the amount breaches tolerance, it is `amount_mismatch`; if only the calendar date breaches, it is `date_mismatch`; if both breach, it is `amount_and_date_mismatch`.
4. If a reference has multiple bank candidates, the best candidate is selected by fewest tolerance breaches, then smallest absolute amount difference, then smallest absolute date difference, then bank ID. The transaction is `duplicate_bank_entry` and all remaining bank IDs are listed as duplicates. Extra rows are logged as excluded; they are never counted as additional ledger transactions. Any amount/date issue on the selected row remains in the discrepancy reasons.
5. A bank reference with no corresponding ledger reference is `bank_only`. If that unknown reference appears on multiple bank rows, one is reported as bank-only and the rest as duplicate bank entries. Blank bank references are reported as bank-only rows individually because they cannot be safely deduplicated by reference.

The engine performs exact normalized-reference matching only. It does not fuzzy-match by amount, customer, or date; those fields assess the candidate after its reference is found. The tolerances and rules are explicit function parameters, so callers can set alternative policy values without editing business logic.

## Outputs

`reconcile_transactions(...)` returns a `ReconciliationReport` with four DataFrames:

- `results`: one row per ledger transaction plus one row per unlinked bank record. Includes IDs and references, amounts, signed amount/date differences, candidate count, status, and discrepancy reasons.
- `exceptions`: all result rows whose status is not `matched`, for manual review.
- `audit_log`: a decision row for every ledger transaction and bank record. Candidate rows show whether selected, matched, flagged, or excluded as a duplicate; unmatched ledger rows and bank-only rows also have explicit actions and reasons.
- `summary`: counts and reconciliation rate calculated from this run's result rows and audit log. The rate is matched transactions divided by successful ledger transactions; it is zero when there are no successful transactions.

An audit `decision_id` is ordered for the current run; it is not a permanent event-store key. Persisting audit history across runs is outside this phase.

## Example

Input ledger row:

| transaction_id | transaction_reference | transaction_timestamp | amount_inr | transaction_status |
|---|---|---|---:|---|
| TXN-100 | PAY-100 | 2025-05-10 14:30:00 | 2500.00 | SUCCESS |

Bank row:

| bank_transaction_id | transaction_reference | value_date | amount_inr |
|---|---|---|---:|
| BANK-900 | PAY-100 | 2025-05-12 | 2500.00 |

The result is `matched`: the reference agrees, amount difference is INR 0.00, and the calendar date difference is 2 days. If the bank amount were INR 2502.00, the result would be `amount_mismatch`, with a signed amount difference of INR +2.00 and the row in `exceptions`.

## Running it

```powershell
.venv\Scripts\python.exe -m pytest
```

The engine tests cover independent matching, each discrepancy type, both tolerance boundaries, failed and pending statuses, bank-only and missing records, duplicate selection, input validation, empty data, audit coverage, and computed summaries.
