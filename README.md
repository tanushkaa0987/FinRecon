# FinRecon — Financial Transaction Reconciliation & Analytics

FinRecon is a portfolio project that models a payment operations workflow: validate an internal transaction ledger, compare it with bank statement rows, preserve an auditable reconciliation outcome, and summarize exceptions for investigation.

**All included customer and payment records are reproducible synthetic data. They do not represent real people, accounts, merchants, or transactions.** The dashboard and SQL metrics query the loaded MySQL records; KPI values are not hardcoded.

## Business problem

Payment processors and financial institutions compare an internal ledger with bank settlement records. Records can be absent on one side, repeated, delayed, or inconsistent in amount or date. Unresolved differences affect settlement operations, reporting, and customer support. FinRecon demonstrates a practical way to match records, identify exceptions, preserve decisions, and report the resulting workload and exposure.

## Capabilities

- Deterministic synthetic Indian payment data with INR amounts, UPI, IMPS, NEFT, RTGS, and card transactions.
- Independent Python/Pandas reconciliation with explicit matching tolerances and an auditable decision trail.
- Normalized MySQL 8 tables, keys, constraints, indexes, and transactional data loading.
- SQL analytics for transaction performance, reconciliation exceptions, customers, settlements, trends, and query plans.
- Streamlit dashboard with date, payment-method, transaction-status, and exception-category filters; Matplotlib charts; transaction and exception investigation tables.
- Filtered CSV downloads and a three-sheet Excel-compatible workbook: transaction details, exception records, and summary. Pandas DataFrames provide the report data; the workbook package is written with the Python standard library, without OpenPyXL or XlsxWriter.
- Pytest checks for synthetic data, reconciliation rules, database-load preparation, dashboard queries, configuration safety, and workbook structure.

## Architecture and data flow

```mermaid
flowchart LR
    A[Seeded synthetic CSVs] --> B[Data validation]
    B --> C[Pandas reconciliation engine]
    C --> D[Transactional MySQL loader]
    D --> E[(MySQL 8 source and result tables)]
    E --> F[Parameterized dashboard query layer]
    F --> G[Streamlit KPIs, filters, tables]
    F --> H[Matplotlib charts]
    F --> I[Filtered CSV and XLSX reports]
```

The Python reconciliation engine is independent of MySQL and does not use the generator’s `synthetic_scenario` provenance labels to decide matches. The loader writes the validated source rows, reconciliation results, exceptions, and audit decisions together in one database transaction. The dashboard queries the latest stored reconciliation run and keeps ledger transactions, bank statement rows, and exception records as distinct measures.

### Main project areas

| Path | Responsibility |
|---|---|
| `src/finrecon/synthetic_data.py` | Seeded Pandas/NumPy data generation. |
| `src/finrecon/data_validation.py` | IDs, amounts, required fields, and relationship validation. |
| `src/finrecon/reconciliation.py` | Reference matching, tolerances, statuses, exceptions, and audit decisions. |
| `src/finrecon/database.py` | Environment-backed connection helper and atomic CSV-to-MySQL loader. |
| `src/finrecon/dashboard_data.py` | Parameterized MySQL queries for dashboard metrics, charts, and tables. |
| `src/finrecon/dashboard.py` | Streamlit layout, filters, charts, investigation views, and downloads. |
| `src/finrecon/excel_export.py` | Minimal XLSX package writer for Pandas DataFrames using Python’s standard library. |
| `sql/schema/`, `sql/queries/`, `sql/routines/`, `sql/triggers/` | Database model and SQL examples. |
| `scripts/` | Windows-friendly schema, data-load, generation, and verification commands. |
| `tests/` | Automated business-rule, data-integrity, dashboard, and export checks. |
| `docs/` | Data dictionary, reconciliation rules, database guide, and dashboard notes. |

## Database schema

The schema contains nine InnoDB tables. IDs link the normalized records; monetary values use `DECIMAL(15,2)` and are denominated in INR.

| Table | Relationship and purpose |
|---|---|
| `customers` | Parent of ledger transactions. |
| `transactions` | Internal ledger; each row references one customer and has a unique transaction reference. |
| `bank_statements` | Bank rows; may link to a transaction, while bank-only records remain valid with a null transaction link. Duplicate statement rows retain distinct bank IDs. |
| `settlements` | Payout records linked to transactions; payout reference is unique. The schema permits multiple settlements for a transaction, although the current synthetic input has one row per transaction. |
| `disputes` | Disputes linked to ledger transactions. |
| `reconciliation_runs` | Run ID, tolerance values, and source row counts. |
| `reconciliation_results` | One engine result per ledger transaction plus bank-only rows for the run. |
| `reconciliation_exceptions` | One row per exception reason, linked to a result and optionally a specific bank row. A result can have multiple overlapping exception records. |
| `reconciliation_audit` | Engine decision trail, including matching and duplicate-bank decisions. |

Primary and foreign keys, unique keys, status/amount checks, and reporting indexes are declared in [the schema](sql/schema/001_create_schema.sql). Relationship and index details are in [docs/database_and_sql.md](docs/database_and_sql.md).

## Reconciliation rules

The engine normalizes transaction references by trimming whitespace and uppercasing, then matches ledger and bank rows by reference. A bank row can be consumed once. When multiple bank rows share a reference, the engine selects a representative using tolerance breaches, amount/date differences, and bank ID as tie-breakers; additional rows are recorded as duplicates and are not counted again as separate payments.

Default tolerances are **INR 0.50** and **3 calendar days**, inclusive. Amount difference is bank amount minus ledger amount; date difference is bank value date minus transaction date. `SUCCESS`, `FAILED`, and `PENDING` internal statuses are handled explicitly. Inputs are validated before matching, and every decision is retained in the result/audit output.

The engine and stored results identify these categories:

- `matched`
- `missing_from_bank`
- `bank_only`
- `duplicate_bank_entry`
- `amount_mismatch`
- `date_mismatch`
- `failed_transaction`
- `pending_transaction`

Exception categories can overlap. The reconciliation rate uses matched ledger transactions divided by filtered ledger transactions; bank-only records are not in that denominator. Full rules and examples are in [docs/reconciliation_rules.md](docs/reconciliation_rules.md).

## SQL and analytics demonstrated

The SQL files answer business questions using actual source and Python-engine result records:

- **Joins:** customer transaction volume, settlement delays, and linked exception investigation.
- **Aggregations, `GROUP BY`, `HAVING`, and `CASE`:** monthly volume/success, method failure rates, and exception counts.
- **CTEs and subqueries:** latest-run reports, method totals, discrepancy summaries, and customers above average volume.
- **Window functions:** `ROW_NUMBER`, `RANK`, `DENSE_RANK`, `LAG`, `LEAD`, and `PARTITION BY` for customer rankings and monthly comparisons.
- **Stored function:** inclusive date-range success rate with input validation.
- **Stored procedure:** monthly counts, volume, and status rates for a date range.
- **Trigger:** stamps `resolved_at` when an exception changes to `RESOLVED` and clears it when reopened.
- **Indexes and optimization:** indexes support reference lookups, date/status filters, and foreign-key joins. `EXPLAIN ANALYZE` compares a forced table scan with the optimizer’s plan for a status/date query. Plans and timings depend on the MySQL version, statistics, and dataset size.

See [docs/database_and_sql.md](docs/database_and_sql.md) for the query catalog, metric definitions, overlap caveats, index intent, and the measured verification plan.

## Dashboard

The dashboard shows six filtered KPIs: total ledger transactions, matched transactions, reconciliation rate, open exceptions, failed transactions, and pending transactions. Its charts cover reconciliation status, open exception categories, monthly transaction volume, and payment-method failure rate. The failure-rate chart includes all transaction statuses in its denominator, even when another view is narrowed by status.

The sidebar filters by activity date range, payment method, transaction status, and exception category. The investigation tab provides parameterized search and transaction/exception details, including references, discrepancy reason, amounts, amount difference, dates, reconciliation status, and exception status when those fields exist. Browsing tables are capped at 1,000 rows; preparing a report fetches the complete filtered result set for CSV and Excel downloads.

## Setup on Windows

### Prerequisites

- Official CPython 3.12 (the project has been verified with Python 3.12.10).
- MySQL Server 8.0.16 or newer. Current verification used MySQL 8.0.46.
- PowerShell and a local MySQL account with the privileges required for schema setup and data loading.

### Install Python dependencies

From PowerShell in the project directory:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

If `py -3.12` reports that it cannot find Python, first check which interpreters the launcher can see:

```powershell
py -0p
```

If Python 3.12 is installed but is not listed, locate its executable. A standard per-user CPython installation is often under `%LOCALAPPDATA%\Programs\Python`:

```powershell
Get-ChildItem "$env:LOCALAPPDATA\Programs\Python" -Filter python.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
```

Copy the path for the Python 3.12 installation into `$python312` below. Replace the example path with the path found on your computer, then confirm the version before creating the environment:

```powershell
$python312 = "C:\path\to\Python312\python.exe"
& $python312 --version
& $python312 -m venv .venv
```

Continue with the same `.venv\Scripts\python.exe -m pip ...` installation commands shown above.

Create `.env` only if it does not already exist, then enter the local database values in that file:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Use the existing `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`, `MYSQL_USER`, and `MYSQL_PASSWORD` keys. `.env` and other `.env.*` files are ignored by Git; `.env.example` is the safe template. Never paste a real password into source, logs, documentation, or chat.

### Create and load the database

1. In a local MySQL administrator session, execute `sql/schema/000_create_database.sql` to create the `finrecon` database.
2. Create a dedicated local application account and grant only the database-level operations it needs. Use a locally chosen password; do not place that password in a checked-in SQL file.
3. Fill `.env` locally with the application account settings.
4. Create the tables and load the included synthetic CSVs:

```powershell
.\.venv\Scripts\python.exe scripts\setup_mysql.py
.\.venv\Scripts\python.exe scripts\load_mysql.py
```

The loader refuses to load into a non-empty schema. It validates the CSVs, runs Python reconciliation, and commits the related tables atomically. The included data files are already generated; running the generator again replaces them with the same seed-2026 dataset.

5. Create the monthly procedure using the application account’s `CREATE ROUTINE` grant. Create the success-rate function and exception trigger from `sql/routines/` and `sql/triggers/` in MySQL Workbench when needed. They use `DEFINER = 'finrecon_user'@'localhost'`; on a binary-logging server, create them with the local MySQL administrator account if the limited application account receives error 1419. Do not grant `SUPER` to the application user or change a global MySQL setting for this project.
6. Verify the import, SQL reports, objects, indexes, and query plans:

```powershell
.\.venv\Scripts\python.exe scripts\verify_mysql.py
```

### Run the application and tests

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
.\.venv\Scripts\python.exe -m pytest
```

## Verification results

Verified locally on **2026-11-26** with CPython **3.12.10** and MySQL **8.0.46**:

- **Pytest:** 43 passed.
- **Database counts:** 3,500 customers; 10,000 transactions; 9,448 bank statement rows; 9,500 settlements; 180 disputes; 1 reconciliation run; 10,100 result rows; 1,503 exception records; and 10,252 audit decisions.
- **Referential integrity:** zero orphan rows in the four checked source relationships; 9 primary keys and 12 foreign keys verified.
- **SQL:** all 11 analytical query files executed; the stored function returned 95.00%; the monthly procedure returned 12 rows; the rollback-protected trigger check passed; and both EXPLAIN ANALYZE plans executed.

These are results from the local synthetic dataset and database at the time of verification, not production benchmarks. The database report defines **₹1,338,869.82** of exception exposure and **₹60,277.87** in absolute amount variance; these are synthetic analytical measures, not reported loss.

## Documentation

- [Synthetic data dictionary](docs/data_dictionary.md)
- [Reconciliation rules and examples](docs/reconciliation_rules.md)
- [MySQL schema, queries, and optimization](docs/database_and_sql.md)
- [Dashboard metrics, filters, and exports](docs/dashboard.md)

## Repository hygiene

Generated inputs are synthetic and included under `data/synthetic/` (about 3.2 MB total). Local credentials, virtual environments, Python/test caches, and generated report outputs are excluded by `.gitignore`. No GitHub commit or publication is part of this project setup.
