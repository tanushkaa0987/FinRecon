"""Parameterized MySQL queries used by the Streamlit dashboard."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Sequence

import pandas as pd


TABLE_LIMIT = 1_000


@dataclass(frozen=True)
class DashboardFilters:
    """Selections applied consistently to dashboard queries."""

    start_date: date
    end_date: date
    payment_methods: tuple[str, ...] = ()
    transaction_statuses: tuple[str, ...] = ()
    exception_types: tuple[str, ...] = ()
    transaction_search: str = ""
    exception_search: str = ""
    open_exceptions_only: bool = True


def _query_frame(connection: Any, sql: str, params: Sequence[Any] = ()) -> pd.DataFrame:
    """Execute a parameterized SELECT and return its rows as a DataFrame."""
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(sql, tuple(params))
        rows = cursor.fetchall()
        columns = [item[0] for item in cursor.description] if cursor.description else []
        return pd.DataFrame(rows, columns=columns)
    finally:
        cursor.close()


def _in_filter(column: str, values: Sequence[str]) -> tuple[str, list[str]]:
    """Build safe placeholders for a trusted SQL column and selected values."""
    if not values:
        return "", []
    placeholders = ", ".join(["%s"] * len(values))
    return f"{column} IN ({placeholders})", list(values)


def _transaction_conditions(
    filters: DashboardFilters,
    *,
    transaction_alias: str = "t",
    include_statuses: bool = True,
    include_search: bool = False,
) -> tuple[list[str], list[Any]]:
    """Return transaction predicates and values, never interpolating user input."""
    timestamp = f"{transaction_alias}.transaction_timestamp"
    conditions = [
        f"{timestamp} >= %s",
        f"{timestamp} < %s",
    ]
    params: list[Any] = [filters.start_date, filters.end_date + timedelta(days=1)]

    methods_sql, methods_params = _in_filter(
        f"{transaction_alias}.payment_method", filters.payment_methods
    )
    if methods_sql:
        conditions.append(methods_sql)
        params.extend(methods_params)

    if include_statuses:
        status_sql, status_params = _in_filter(
            f"{transaction_alias}.transaction_status", filters.transaction_statuses
        )
        if status_sql:
            conditions.append(status_sql)
            params.extend(status_params)

    if include_search and filters.transaction_search.strip():
        pattern = f"%{filters.transaction_search.strip()}%"
        conditions.append(
            f"({transaction_alias}.transaction_id LIKE %s "
            f"OR {transaction_alias}.transaction_reference LIKE %s)"
        )
        params.extend([pattern, pattern])
    return conditions, params


def _exception_conditions(
    filters: DashboardFilters,
    *,
    include_search: bool = False,
    include_open_only: bool = False,
) -> tuple[list[str], list[Any]]:
    """Return exception predicates using transaction/bank details when present."""
    event_date = "COALESCE(t.transaction_timestamp, b.value_date)"
    conditions = [f"{event_date} >= %s", f"{event_date} < %s"]
    params: list[Any] = [filters.start_date, filters.end_date + timedelta(days=1)]

    if filters.payment_methods:
        placeholders = ", ".join(["%s"] * len(filters.payment_methods))
        conditions.append(f"COALESCE(t.payment_method, b.payment_method) IN ({placeholders})")
        params.extend(filters.payment_methods)

    if filters.transaction_statuses:
        placeholders = ", ".join(["%s"] * len(filters.transaction_statuses))
        conditions.append(
            f"(t.transaction_status IN ({placeholders}) OR t.transaction_status IS NULL)"
        )
        params.extend(filters.transaction_statuses)

    if filters.exception_types:
        sql, values = _in_filter("e.exception_type", filters.exception_types)
        conditions.append(sql)
        params.extend(values)

    if include_open_only:
        conditions.append("e.exception_status = 'OPEN'")

    if include_search and filters.exception_search.strip():
        pattern = f"%{filters.exception_search.strip()}%"
        conditions.append(
            "(rr.transaction_reference LIKE %s OR rr.bank_reference LIKE %s "
            "OR e.exception_type LIKE %s OR e.discrepancy_reason LIKE %s "
            "OR CAST(e.exception_id AS CHAR) LIKE %s)"
        )
        params.extend([pattern] * 5)
    return conditions, params


def get_filter_options(connection: Any) -> dict[str, Any]:
    """Load date bounds and filter choices from source tables."""
    date_bounds = _query_frame(
        connection,
        "SELECT MIN(activity_date) AS first_date, MAX(activity_date) AS last_date "
        "FROM (SELECT transaction_timestamp AS activity_date FROM transactions "
        "UNION ALL SELECT value_date AS activity_date FROM bank_statements) AS activity_dates",
    )
    methods = _query_frame(
        connection,
        "SELECT DISTINCT payment_method FROM transactions ORDER BY payment_method",
    )
    statuses = _query_frame(
        connection,
        "SELECT DISTINCT transaction_status FROM transactions ORDER BY transaction_status",
    )
    exception_types = _query_frame(
        connection,
        "SELECT DISTINCT exception_type FROM reconciliation_exceptions "
        "ORDER BY exception_type",
    )
    first_value = date_bounds.iloc[0]["first_date"] if not date_bounds.empty else None
    last_value = date_bounds.iloc[0]["last_date"] if not date_bounds.empty else None
    if first_value is not None and pd.isna(first_value):
        first_value = None
    if last_value is not None and pd.isna(last_value):
        last_value = None
    return {
        "first_date": first_value.date() if first_value is not None else None,
        "last_date": last_value.date() if last_value is not None else None,
        "payment_methods": methods["payment_method"].dropna().tolist(),
        "transaction_statuses": statuses["transaction_status"].dropna().tolist(),
        "exception_types": exception_types["exception_type"].dropna().tolist(),
    }


LATEST_RUN_CTE = """WITH latest_run AS (
    SELECT run_id FROM reconciliation_runs
    ORDER BY executed_at DESC, run_id DESC LIMIT 1
)"""


def fetch_kpis(connection: Any, filters: DashboardFilters) -> dict[str, Any]:
    """Calculate selected ledger metrics and open exception count."""
    tx_conditions, tx_params = _transaction_conditions(filters)
    sql = f"""{LATEST_RUN_CTE}
        SELECT COUNT(DISTINCT t.transaction_id) AS total_transactions,
            COUNT(DISTINCT CASE WHEN rr.reconciliation_status = 'matched'
                THEN rr.transaction_id END) AS matched_transactions,
            COALESCE(SUM(t.transaction_status = 'FAILED'), 0) AS failed_transactions,
            COALESCE(SUM(t.transaction_status = 'PENDING'), 0) AS pending_transactions
        FROM transactions AS t
        LEFT JOIN latest_run AS lr ON 1 = 1
        LEFT JOIN reconciliation_results AS rr
            ON rr.run_id = lr.run_id AND rr.transaction_id = t.transaction_id
        WHERE {' AND '.join(tx_conditions)}"""
    summary = _query_frame(connection, sql, tx_params)
    metrics = summary.iloc[0].to_dict() if not summary.empty else {}
    total = int(metrics.get("total_transactions") or 0)
    matched = int(metrics.get("matched_transactions") or 0)
    metrics.update(
        {
            "total_transactions": total,
            "matched_transactions": matched,
            "reconciliation_rate_pct": round(100 * matched / total, 2) if total else 0.0,
            "failed_transactions": int(metrics.get("failed_transactions") or 0),
            "pending_transactions": int(metrics.get("pending_transactions") or 0),
        }
    )

    exception_conditions, exception_params = _exception_conditions(
        filters, include_open_only=True
    )
    open_sql = f"""{LATEST_RUN_CTE}
        SELECT COUNT(*) AS open_exceptions
        FROM reconciliation_exceptions AS e
        JOIN reconciliation_results AS rr ON rr.result_id = e.result_id
        JOIN latest_run AS lr ON lr.run_id = rr.run_id
        LEFT JOIN transactions AS t ON t.transaction_id = rr.transaction_id
        LEFT JOIN bank_statements AS b
            ON b.bank_transaction_id = COALESCE(e.bank_transaction_id, rr.bank_transaction_id)
        WHERE {' AND '.join(exception_conditions)}"""
    open_rows = _query_frame(connection, open_sql, exception_params)
    metrics["open_exceptions"] = (
        int(open_rows.iloc[0]["open_exceptions"] or 0) if not open_rows.empty else 0
    )
    return metrics


def fetch_reconciliation_status(connection: Any, filters: DashboardFilters) -> pd.DataFrame:
    """Count latest-run reconciliation result rows by status."""
    conditions = ["1 = 1"]
    params: list[Any] = []
    if filters.start_date or filters.end_date:
        conditions.extend(["COALESCE(t.transaction_timestamp, b.value_date) >= %s",
                           "COALESCE(t.transaction_timestamp, b.value_date) < %s"])
        params.extend([filters.start_date, filters.end_date + timedelta(days=1)])
    if filters.payment_methods:
        sql, values = _in_filter("COALESCE(t.payment_method, b.payment_method)", filters.payment_methods)
        conditions.append(sql); params.extend(values)
    if filters.transaction_statuses:
        placeholders = ", ".join(["%s"] * len(filters.transaction_statuses))
        conditions.append(f"(t.transaction_status IN ({placeholders}) OR t.transaction_status IS NULL)")
        params.extend(filters.transaction_statuses)
    sql = f"""{LATEST_RUN_CTE}
        SELECT rr.reconciliation_status, COUNT(*) AS result_count
        FROM reconciliation_results AS rr
        JOIN latest_run AS lr ON lr.run_id = rr.run_id
        LEFT JOIN transactions AS t ON t.transaction_id = rr.transaction_id
        LEFT JOIN bank_statements AS b ON b.bank_transaction_id = rr.bank_transaction_id
        WHERE {' AND '.join(conditions)}
        GROUP BY rr.reconciliation_status ORDER BY result_count DESC"""
    return _query_frame(connection, sql, params)


def fetch_exception_categories(connection: Any, filters: DashboardFilters) -> pd.DataFrame:
    """Count currently open exceptions in the latest reconciliation run."""
    conditions, params = _exception_conditions(filters, include_open_only=True)
    sql = f"""{LATEST_RUN_CTE}
        SELECT e.exception_type, COUNT(*) AS exception_count
        FROM reconciliation_exceptions AS e
        JOIN reconciliation_results AS rr ON rr.result_id = e.result_id
        JOIN latest_run AS lr ON lr.run_id = rr.run_id
        LEFT JOIN transactions AS t ON t.transaction_id = rr.transaction_id
        LEFT JOIN bank_statements AS b
            ON b.bank_transaction_id = COALESCE(e.bank_transaction_id, rr.bank_transaction_id)
        WHERE {' AND '.join(conditions)}
        GROUP BY e.exception_type ORDER BY exception_count DESC, e.exception_type"""
    return _query_frame(connection, sql, params)


def fetch_monthly_volume(connection: Any, filters: DashboardFilters) -> pd.DataFrame:
    """Aggregate ledger volume and count by month, method, and selected status."""
    conditions, params = _transaction_conditions(filters)
    sql = f"""SELECT DATE_FORMAT(t.transaction_timestamp, '%Y-%m-01') AS month_start,
            COUNT(*) AS transaction_count, SUM(t.amount_inr) AS volume_inr
        FROM transactions AS t WHERE {' AND '.join(conditions)}
        GROUP BY DATE_FORMAT(t.transaction_timestamp, '%Y-%m-01')
        ORDER BY month_start"""
    return _query_frame(connection, sql, params)


def fetch_payment_performance(connection: Any, filters: DashboardFilters) -> pd.DataFrame:
    """Compute failure rates by payment method using all transaction statuses."""
    conditions, params = _transaction_conditions(
        filters, include_statuses=False
    )
    sql = f"""SELECT t.payment_method, COUNT(*) AS transaction_count,
            SUM(t.transaction_status = 'FAILED') AS failed_count,
            ROUND(100.0 * SUM(t.transaction_status = 'FAILED') / NULLIF(COUNT(*), 0), 2)
                AS failure_rate_pct
        FROM transactions AS t WHERE {' AND '.join(conditions)}
        GROUP BY t.payment_method ORDER BY failure_rate_pct DESC, t.payment_method"""
    return _query_frame(connection, sql, params)


def fetch_transactions(
    connection: Any,
    filters: DashboardFilters,
    *,
    limit: int | None = TABLE_LIMIT,
) -> pd.DataFrame:
    """Fetch ledger rows with latest-run results; optionally cap table size."""
    conditions, params = _transaction_conditions(
        filters, include_search=True
    )
    sql = f"""{LATEST_RUN_CTE}
        SELECT t.transaction_id, t.transaction_reference, t.transaction_timestamp,
            t.payment_method, t.transaction_status, t.amount_inr,
            rr.reconciliation_status, rr.bank_reference, rr.bank_amount_inr,
            rr.amount_difference_inr, rr.bank_value_date, rr.discrepancy_reasons
        FROM transactions AS t
        LEFT JOIN latest_run AS lr ON 1 = 1
        LEFT JOIN reconciliation_results AS rr
            ON rr.run_id = lr.run_id AND rr.transaction_id = t.transaction_id
        WHERE {' AND '.join(conditions)}
        ORDER BY t.transaction_timestamp DESC, t.transaction_id"""
    if limit is not None:
        if limit <= 0:
            raise ValueError("limit must be positive or None")
        sql += " LIMIT %s"
        params.append(limit)
    return _query_frame(connection, sql, params)


def fetch_exceptions(
    connection: Any,
    filters: DashboardFilters,
    *,
    limit: int | None = TABLE_LIMIT,
) -> pd.DataFrame:
    """Fetch exception investigation details and linked transaction/bank data."""
    conditions, params = _exception_conditions(
        filters, include_search=True, include_open_only=filters.open_exceptions_only
    )
    sql = f"""{LATEST_RUN_CTE}
        SELECT e.exception_id, e.exception_status, e.exception_type,
            e.discrepancy_reason, e.created_at, e.resolved_at,
            rr.transaction_id, rr.transaction_reference, rr.transaction_status,
            COALESCE(t.payment_method, b.payment_method) AS payment_method,
            COALESCE(t.amount_inr, rr.transaction_amount_inr) AS transaction_amount_inr,
            COALESCE(b.amount_inr, rr.bank_amount_inr) AS bank_amount_inr,
            CASE WHEN t.amount_inr IS NOT NULL AND b.amount_inr IS NOT NULL
                THEN ROUND(b.amount_inr - t.amount_inr, 2)
                ELSE rr.amount_difference_inr END AS amount_difference_inr,
            COALESCE(t.transaction_timestamp, rr.transaction_date) AS transaction_date,
            COALESCE(b.value_date, rr.bank_value_date) AS bank_value_date,
            rr.date_difference_days, rr.reconciliation_status, rr.bank_reference
        FROM reconciliation_exceptions AS e
        JOIN reconciliation_results AS rr ON rr.result_id = e.result_id
        JOIN latest_run AS lr ON lr.run_id = rr.run_id
        LEFT JOIN transactions AS t ON t.transaction_id = rr.transaction_id
        LEFT JOIN bank_statements AS b
            ON b.bank_transaction_id = COALESCE(e.bank_transaction_id, rr.bank_transaction_id)
        WHERE {' AND '.join(conditions)}
        ORDER BY CASE e.exception_status WHEN 'OPEN' THEN 0 ELSE 1 END,
            e.created_at DESC, e.exception_id"""
    if limit is not None:
        if limit <= 0:
            raise ValueError("limit must be positive or None")
        sql += " LIMIT %s"
        params.append(limit)
    return _query_frame(connection, sql, params)


def load_dashboard_data(connection: Any, filters: DashboardFilters) -> dict[str, Any]:
    """Load summary, chart aggregates, and capped tables for one dashboard view."""
    return {
        "kpis": fetch_kpis(connection, filters),
        "reconciliation_status": fetch_reconciliation_status(connection, filters),
        "exception_categories": fetch_exception_categories(connection, filters),
        "monthly_volume": fetch_monthly_volume(connection, filters),
        "payment_performance": fetch_payment_performance(connection, filters),
        "transactions": fetch_transactions(connection, filters),
        "exceptions": fetch_exceptions(connection, filters),
    }
