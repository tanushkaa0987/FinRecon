# FinRecon MySQL 8 database and SQL analytics

## Normalized schema

The DDL is in `sql/schema/`. `000_create_database.sql` creates the database and collation for an administrator to run once. `001_create_schema.sql` creates the tables after the `finrecon` database is selected. All tables use InnoDB so foreign keys and transactions are enforced.

| Table | Purpose and relationships |
|---|---|
| `customers` | One row per synthetic customer. Parent of `transactions`. |
| `transactions` | Internal ledger, with a unique transaction reference and a required customer foreign key. `synthetic_scenario` is retained as source provenance only. |
| `bank_statements` | One row per bank statement entry. A nullable transaction foreign key preserves bank-only rows; duplicate bank entries have their own bank IDs. |
| `settlements` | Settlement/payout records linked to ledger transactions. `payout_reference` is unique; the schema permits multiple settlement rows for a transaction. The current synthetic input has one settlement row per transaction. |
| `disputes` | Dispute records linked to ledger transactions. A transaction can have more than one dispute in a future dataset. |
| `reconciliation_runs` | Run ID and tolerance/configuration metadata for a single Python engine execution. |
| `reconciliation_results` | Stores the Python engine's result rows. One row per ledger transaction, plus unlinked bank rows. Unique run/source constraints prevent a source row being counted twice in a run. |
| `reconciliation_exceptions` | One row per exception reason, linked to its result and (when relevant) a specific bank row. A result may have multiple overlapping reasons. Transaction and run details are reached through the result row. |
| `reconciliation_audit` | Preserves each Python matching decision, including duplicate candidates excluded from the result row. |

IDs and references use ASCII binary collation to avoid unexpected ID equivalence. Money uses `DECIMAL(15,2)`, timestamps use `DATETIME`, and dispute dates use `DATE`. `CHECK` constraints enforce the supported statuses and positive INR amounts. The schema targets MySQL 8.0.16 or newer, where `CHECK` constraints are enforced.

## Import path

1. The Python loader reads the existing Phase 2 CSVs without rewriting them, parses date columns, validates IDs/amounts/relationships, and calls the Phase 3 reconciliation engine.
2. It starts a database transaction and inserts customers before their dependent transactions, bank rows, settlements, and disputes.
3. It saves the engine results, expands overlapping discrepancy reasons into exception rows, and saves every engine audit decision.
4. It commits all records together. Any error rolls the load back. The loader refuses to import into a non-empty FinRecon schema rather than silently duplicating or replacing data.

`synthetic_scenario` remains in source tables only so the original generated records are not lossy. It is not used to populate reconciliation results or SQL exception categories. SQL reports read the Python-created `reconciliation_results` and `reconciliation_exceptions` tables.

## Windows setup and import

Start a local MySQL 8 server. In MySQL Workbench, run `sql/schema/000_create_database.sql` using an administrative account, then create a local project account. Example grants (choose a real local password in Workbench; never put it in a checked-in file):

```sql
CREATE USER 'finrecon_user'@'localhost' IDENTIFIED BY 'choose-a-local-password';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES,
      EXECUTE, CREATE ROUTINE, ALTER ROUTINE, TRIGGER
ON finrecon.* TO 'finrecon_user'@'localhost';
```

Create `.env` only if it does not already exist, then set the local host, port, database, user, and password. The `.env` file is ignored by Git. In PowerShell from the project root:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.venv\Scripts\python.exe scripts\setup_mysql.py
.venv\Scripts\python.exe scripts\load_mysql.py
```

Install stored functions, the procedure, and trigger by running their SQL files in MySQL Workbench in this order:

1. `sql/routines/01_success_rate_function.sql`
2. `sql/routines/02_monthly_transaction_summary.sql`
3. `sql/triggers/01_exception_resolution_timestamp.sql`

`DELIMITER` is a MySQL client command used by Workbench to send multi-statement routine definitions; it is not a server SQL statement.

The function and trigger specify `DEFINER = 'finrecon_user'@'localhost'`. With binary logging enabled, create those two objects in an administrator Workbench session if the limited application account is blocked by MySQL error 1419. The monthly procedure can be created by `finrecon_user` with its database-scoped `CREATE ROUTINE` privilege. Do not grant `SUPER` to `finrecon_user` and do not change a global trust setting for this local project.

After the routine and trigger objects are installed, run:

```powershell
.venv\Scripts\python.exe scripts\verify_mysql.py
```

The verifier checks MySQL's major version, CSV/table counts, orphan references, the business queries, the function, the procedure, and the trigger. Its trigger check verifies the transition to `RESOLVED` inside a transaction and rolls back the test update. The transition back to a non-resolved status is also defined to clear `resolved_at`.

## Business queries and SQL concepts

| File | Business question or concept |
|---|---|
| `01_transaction_volume_and_success.sql` | Monthly volume and success rate using `WHERE`, `GROUP BY`, `HAVING`, `CASE`, and aggregates. The denominator is all ledger transactions. |
| `02_payment_method_failure_rate.sql` | Failure rate by payment method; orders methods by failed attempts divided by all attempts. |
| `03_reconciliation_discrepancies.sql` | Unmatched successful transaction count and exception exposure from actual engine result rows. Duplicate bank rows are not summed again. |
| `04_customer_transaction_volume.sql` | Customer count and INR volume using an `INNER JOIN`. |
| `05_settlement_delay.sql` | Average and maximum delay derived from transaction and payout dates, not the CSV's precomputed delay column. |
| `06_exception_categories.sql` | Exception records by reason and distinct affected transactions. Categories can overlap. |
| `07_monthly_transaction_trends.sql` | Monthly payment-method trends with `LAG` and `LEAD`. |
| `08_longest_open_exceptions.sql` | Open transaction exceptions ranked by age from the transaction event date. |
| `09_window_function_examples.sql` | `ROW_NUMBER` selects top individual transactions per customer. `RANK` gives tied totals the same rank with gaps; `DENSE_RANK` gives tied totals the same rank without gaps. Each uses `PARTITION BY` where the comparison is within a group. |
| `10_explain_plan_comparison.sql` | Runs `EXPLAIN ANALYZE` (MySQL 8.0.18+) once while ignoring the composite index and once with the optimizer free to choose. The verifier falls back to `EXPLAIN` on older MySQL 8 releases. |
| `11_customers_above_average_volume.sql` | Nested subquery compares each customer's total with the average of customer totals. |
| `sql/routines/01_success_rate_function.sql` | Stored function returns the actual success rate for an inclusive date range. |
| `sql/routines/02_monthly_transaction_summary.sql` | Stored procedure returns monthly counts, volume, and status rates for a date range. |
| `sql/triggers/01_exception_resolution_timestamp.sql` | Before-update trigger stamps `resolved_at` when an exception moves to `RESOLVED` and clears it if reopened. |

### Metric definitions and overlapping exceptions

- Transaction volume is the sum of ledger `amount_inr`, counting each ledger row once.
- Success rate is successful ledger rows divided by all ledger rows in the selected period.
- The reconciliation query's **unmatched successful count** excludes failed and pending transactions; those have their own statuses.
- **Amount involved in exceptions** counts the ledger amount once for each non-matched ledger result, plus the bank amount for bank-only results. It excludes duplicate bank-only copies. This is an exposure measure, not the accounting loss.
- **Absolute amount variance** sums the absolute engine amount difference where the engine flagged an amount mismatch.
- Exception categories overlap by design. For example, one result can have both a duplicate bank entry and an amount mismatch. The most-common-exception report counts exception records and must not be summed to infer unique transactions.
- The longest-open query orders by transaction date (or bank value date for bank-only records) as an **event-age proxy**. The synthetic data does not contain analyst detection timestamps, so the query does not claim to measure actual case-handling time.

## Indexes and query-plan review

`001_create_schema.sql` adds indexes used by the common filter and join patterns:

| Index | Intended use |
|---|---|
| `uq_transactions_reference` | Unique reference enforcement and exact ledger lookup. |
| `idx_transactions_customer_time` | Customer-to-transaction joins and customer/date slices. |
| `idx_transactions_status_time` | Status plus transaction-date filters such as the monthly failed-transaction query. |
| `idx_transactions_method_status` | Grouping/filtering by payment method and status. |
| `idx_bank_reference_date` | Reference lookup and date inspection for bank candidates. |
| `idx_settlements_transaction_date` | Settlement join and per-transaction date lookup. |
| `idx_disputes_status_date` | Filtering open/under-review disputes by opened date. |
| `idx_results_status_date` | Latest-run reconciliation status/date filters. |
| `idx_results_transaction` and `idx_results_bank_row` | Direct foreign-key lookups from results to source records. |
| `idx_exceptions_status_result` | Open/resolved exception filtering followed by a result join. |
| `idx_exceptions_result` | Foreign-key lookup to the parent result row. |
| `idx_exceptions_bank_row` | Exception investigation from a specific bank statement row. |
| `idx_audit_run_action` | Audit-trail inspection for a run and decision action. |
| `idx_audit_transaction` and `idx_audit_bank_row` | Direct foreign-key lookups from audit decisions to source rows. |

Index value depends on table size, selectivity, and the chosen query. `10_explain_plan_comparison.sql` shows actual `EXPLAIN ANALYZE` plans with and without one candidate index. The project does not claim a speedup unless the local MySQL server is available and measured plans show one; a small demo dataset may lead MySQL to choose a table scan even when an index exists.
