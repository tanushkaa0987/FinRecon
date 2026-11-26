"""Smoke tests for the initial Streamlit landing page."""

from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest


def test_dashboard_setup_state_identifies_project_without_connecting_to_mysql(monkeypatch) -> None:
    from finrecon.config import DatabaseConfig

    def missing_environment(cls):
        raise ValueError("Missing database settings: test configuration")

    monkeypatch.setattr(DatabaseConfig, "from_environment", classmethod(missing_environment))
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(app_path).run(timeout=10)

    assert not app.exception
    assert any("FinRecon" in title.value for title in app.title)
    assert any("synthetic data" in item.value for item in app.markdown)
    assert any("Missing database settings" in item.value for item in app.error)


def test_dashboard_renders_all_six_complete_kpis_without_mysql(monkeypatch) -> None:
    from datetime import date

    import finrecon.dashboard as dashboard
    from finrecon.config import DatabaseConfig

    class FakeConnection:
        def close(self) -> None:
            pass

    config = DatabaseConfig(
        host="localhost", port=3306, database="finrecon", user="test", password="unused"
    )
    monkeypatch.setattr(
        DatabaseConfig, "from_environment", classmethod(lambda cls: config)
    )
    monkeypatch.setattr(dashboard, "connect_to_database", lambda _: FakeConnection())
    monkeypatch.setattr(
        dashboard,
        "get_filter_options",
        lambda _: {
            "first_date": date(2025, 1, 1),
            "last_date": date(2025, 12, 31),
            "payment_methods": ["UPI"],
            "transaction_statuses": ["SUCCESS"],
            "exception_types": ["amount_mismatch"],
        },
    )
    monkeypatch.setattr(
        dashboard,
        "load_dashboard_data",
        lambda *_: {
            "kpis": {
                "total_transactions": 10000,
                "matched_transactions": 8597,
                "reconciliation_rate_pct": 85.97,
                "open_exceptions": 1503,
                "failed_transactions": 300,
                "pending_transactions": 200,
            },
            "reconciliation_status": pd.DataFrame(
                [{"reconciliation_status": "matched", "result_count": 8597}]
            ),
            "exception_categories": pd.DataFrame(
                [{"exception_type": "amount_mismatch", "exception_count": 247}]
            ),
            "monthly_volume": pd.DataFrame(
                [{"month_start": "2025-01-01", "transaction_count": 10, "volume_inr": 12500.0}]
            ),
            "payment_performance": pd.DataFrame(
                [{"payment_method": "UPI", "transaction_count": 10, "failed_count": 1, "failure_rate_pct": 10.0}]
            ),
            "transactions": pd.DataFrame(),
            "exceptions": pd.DataFrame(),
        },
    )

    app_path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(app_path).run(timeout=10)

    assert not app.exception
    assert [item.label for item in app.metric] == [
        "Total transactions",
        "Matched transactions",
        "Reconciliation rate",
        "Open exceptions",
        "Failed transactions",
        "Pending transactions",
    ]
    assert [item.value for item in app.metric] == [
        "10,000", "8,597", "85.97%", "1,503", "300", "200"
    ]
