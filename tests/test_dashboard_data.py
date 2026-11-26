"""Database-independent tests for dashboard filter and query behavior."""

from datetime import date

from finrecon.dashboard_data import (
    DashboardFilters,
    _exception_conditions,
    _transaction_conditions,
    fetch_transactions,
)


def test_transaction_filters_use_parameters_and_include_end_date() -> None:
    filters = DashboardFilters(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 1, 31),
        payment_methods=("UPI", "NEFT"),
        transaction_statuses=("SUCCESS",),
    )

    conditions, params = _transaction_conditions(filters)

    assert "t.transaction_timestamp >= %s" in conditions
    assert "t.transaction_timestamp < %s" in conditions
    assert "t.payment_method IN (%s, %s)" in conditions
    assert "t.transaction_status IN (%s)" in conditions
    assert params == [date(2025, 1, 1), date(2025, 2, 1), "UPI", "NEFT", "SUCCESS"]


def test_transaction_search_text_is_never_embedded_in_sql() -> None:
    filters = DashboardFilters(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 1, 31),
        transaction_search="TXN%' OR 1=1 --",
    )

    conditions, params = _transaction_conditions(filters, include_search=True)

    assert "TXN%' OR 1=1" not in " ".join(conditions)
    assert params[-2:] == ["%TXN%' OR 1=1 --%", "%TXN%' OR 1=1 --%"]


def test_exception_filters_keep_bank_only_rows_when_statuses_are_selected() -> None:
    filters = DashboardFilters(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 1, 31),
        payment_methods=("UPI",),
        transaction_statuses=("FAILED",),
        exception_types=("amount_mismatch",),
    )

    conditions, params = _exception_conditions(filters, include_open_only=True)

    assert "t.transaction_status IS NULL" in " ".join(conditions)
    assert "e.exception_status = 'OPEN'" in conditions
    assert params == [
        date(2025, 1, 1), date(2025, 2, 1), "UPI", "FAILED", "amount_mismatch"
    ]


class _FakeCursor:
    def __init__(self) -> None:
        self.description = [("transaction_id",), ("transaction_reference",)]
        self.sql = ""
        self.params = ()

    def execute(self, sql, params) -> None:
        self.sql = sql
        self.params = params

    def fetchall(self):
        return [{"transaction_id": "TXN0000001", "transaction_reference": "REF0001"}]

    def close(self) -> None:
        pass


class _FakeConnection:
    def __init__(self) -> None:
        self.cursor_instance = _FakeCursor()

    def cursor(self, *, dictionary):
        assert dictionary is True
        return self.cursor_instance


def test_transaction_fetch_uses_bound_values_and_a_safe_limit() -> None:
    connection = _FakeConnection()
    filters = DashboardFilters(
        start_date=date(2025, 1, 1),
        end_date=date(2025, 1, 31),
        transaction_search="ref' OR 1=1",
    )

    frame = fetch_transactions(connection, filters, limit=25)

    assert frame.loc[0, "transaction_id"] == "TXN0000001"
    assert "ref' OR 1=1" not in connection.cursor_instance.sql
    assert connection.cursor_instance.params[-3:] == (
        "%ref' OR 1=1%", "%ref' OR 1=1%", 25
    )
