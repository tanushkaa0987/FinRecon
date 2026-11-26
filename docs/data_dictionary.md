# FinRecon synthetic data dictionary

## Synthetic-data notice

Every row in these files is generated for this portfolio project. Names are synthetic labels; all customer IDs, payment references, amounts, dates, and transactions are invented. The data does not represent real customers, bank accounts, institutions, or financial activity. INR amounts and Indian payment methods make the examples familiar, but are illustrative rather than based on a real institution.

The default generator uses seed `2026` and creates at least 10,000 internal transactions. Re-running it with the same seed and software versions reproduces the same records.

## Relationships and scenarios

- `transactions.customer_id` references `customers.customer_id`.
- A non-empty `bank_statements.transaction_id` references `transactions.transaction_id`. It is blank for bank-only entries.
- `settlements.transaction_id` and `disputes.transaction_id` reference internal transactions.
- A linked bank row has the same `transaction_reference` as its ledger transaction. Bank-only rows use a `BNKONLY` reference.
- Every row has its own unique primary ID. Duplicate-entry scenarios intentionally repeat a transaction reference in bank statements, with distinct `bank_transaction_id` values.
- Transaction `synthetic_scenario` labels expose the intended generated cases. They are sample-generation labels, not results from a reconciliation engine.

## `customers.csv`

| Column | Meaning |
|---|---|
| `customer_id` | Unique synthetic customer key. |
| `customer_name` | Synthetic label, not a real person's name. |
| `customer_type` | `INDIVIDUAL` or `BUSINESS`. |
| `city` | Assigned Indian city. |
| `state` | Indian state or territory for that city. |
| `customer_since` | Synthetic relationship start timestamp. |
| `risk_tier` | Illustrative `LOW`, `MEDIUM`, or `HIGH` category; not a real risk assessment. |

## `transactions.csv`

| Column | Meaning |
|---|---|
| `transaction_id` | Unique internal-ledger transaction key. |
| `transaction_reference` | Synthetic payment reference used on linked bank rows. |
| `customer_id` | Foreign key to `customers`. |
| `transaction_timestamp` | Synthetic payment initiation timestamp. |
| `amount_inr` | Positive transaction amount in Indian rupees. |
| `currency` | Currency code; generated as `INR`. |
| `payment_method` | `UPI`, `IMPS`, `NEFT`, `CARD`, or `RTGS`. |
| `transaction_status` | `SUCCESS`, `FAILED`, or `PENDING`. |
| `channel` | `MOBILE_APP`, `WEB`, `POS`, or `API`. |
| `merchant_category` | Illustrative purchase category. |
| `synthetic_scenario` | `matched`, `missing_from_bank`, `amount_mismatch`, `date_mismatch`, `duplicate_in_bank`, `not_applicable_failed`, or `not_applicable_pending`. |

## `bank_statements.csv`

| Column | Meaning |
|---|---|
| `bank_transaction_id` | Unique bank statement row key. |
| `transaction_id` | Linked ledger key, or blank for a bank-only row. |
| `transaction_reference` | Linked ledger reference, or synthetic bank-only reference. |
| `value_date` | Synthetic date the bank credited the entry. |
| `amount_inr` | Positive bank-statement amount in INR. |
| `currency` | Currency code; generated as `INR`. |
| `payment_method` | Payment method, or illustrative `NEFT` on bank-only rows. |
| `bank_status` | Generated statement status (`CREDITED`). |
| `synthetic_scenario` | `matched`, `amount_mismatch`, `date_mismatch`, `duplicate_original`, `duplicate_copy`, or `missing_from_ledger`. |

## `settlements.csv`

| Column | Meaning |
|---|---|
| `settlement_id` | Unique settlement record key. |
| `transaction_id` | Successful ledger transaction being settled. |
| `payout_reference` | Synthetic payout reference. |
| `settlement_date` | Synthetic payout date. |
| `settlement_amount_inr` | Positive settlement amount in INR. |
| `currency` | Currency code; generated as `INR`. |
| `settlement_status` | `SETTLED` or `DELAYED`. |
| `delay_days` | Calendar days from transaction date to settlement date; delayed samples use longer intervals. |

## `disputes.csv`

| Column | Meaning |
|---|---|
| `dispute_id` | Unique synthetic dispute key. |
| `transaction_id` | Related internal transaction. |
| `dispute_reason` | Illustrative dispute reason. |
| `disputed_amount_inr` | Positive disputed amount no greater than the transaction amount. |
| `currency` | Currency code; generated as `INR`. |
| `opened_date` | Synthetic date the dispute was opened. |
| `dispute_status` | `OPEN`, `UNDER_REVIEW`, `WON`, `LOST`, or `ACCEPTED`. |
| `resolution_date` | Synthetic resolution date when resolved; blank while open or under review. |

Generation validates missing or duplicate primary IDs, positive numeric amounts, customer and transaction references, and the consistency of linked bank references before returning or saving the datasets.
