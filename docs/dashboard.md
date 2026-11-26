# FinRecon dashboard

The Streamlit dashboard presents the latest MySQL reconciliation run and the related ledger transactions and exception records. All project data is synthetic. The application uses the existing `DatabaseConfig` and `.env` variables; credentials are never rendered in the interface.

## Run

From PowerShell in the project directory:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

MySQL 8 must be running, `.env` must contain the existing `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`, `MYSQL_USER`, and `MYSQL_PASSWORD` settings, and the schema and generated data must already be loaded.

## KPI definitions

- **Transactions:** ledger transactions in the selected date, method, and transaction-status filters.
- **Matched:** filtered ledger transactions whose latest-run result status is `matched`.
- **Reconciliation rate:** matched ledger transactions divided by filtered ledger transactions. Bank-only rows are not in this denominator.
- **Open exceptions:** open exception records from the latest run within the selected filters. This is an exception-record count, not necessarily a distinct transaction count.
- **Failed / Pending:** ledger transaction counts by source transaction status.

Reconciliation status charts count result rows, including bank-only results. The exception-category chart counts open exception records; categories can overlap one transaction. Monthly volumes are based on ledger transactions. Payment-method failure rates count all statuses in their denominator even when the transaction-status filter narrows other views.

## Filters and investigation

The sidebar provides inclusive transaction-date bounds, payment method, transaction status, and exception category. The exception investigation table also supports an open-only toggle and a parameterized search across transaction/bank references, category, reason, and exception ID. It displays transaction and bank amounts, the bank-minus-transaction difference when both amounts exist, both available dates, date difference, reconciliation status, and exception status.

Transaction and exception browsing tables are capped at 1,000 rows, ordered with the newest transaction/exception details first. Use their search boxes and the sidebar filters to narrow a result set.

## Reports

Select **Prepare full filtered report** to fetch the complete filtered transaction and exception sets. The resulting download buttons provide separate transaction and exception CSV files and an Excel-compatible `.xlsx` workbook with **Transaction Details**, **Unmatched Transactions** (exception records), and **Summary** worksheets. Pandas DataFrames supply the report contents. The XLSX package is written with the Python standard library because the project intentionally does not use OpenPyXL or XlsxWriter.

## Query and connection design

Dashboard values are queried from the normalized MySQL tables and the latest reconciliation run. Values selected in Streamlit widgets are passed as connector parameters; only trusted SQL column names and placeholder counts are composed into query strings. Date filters use a half-open range (`>= start`, `< day-after-end`) so the user-selected end date is included without applying a function to the indexed transaction timestamp. Aggregate charts are computed in SQL; interactive tables have a fixed 1,000-row limit, while explicit report preparation removes that limit.

Each dashboard rerun opens a short-lived MySQL connection, loads the aggregate queries and capped tables, then closes the connection. Search and report preparation open a connection only when needed. Connection errors are presented as a credential-free setup hint.
