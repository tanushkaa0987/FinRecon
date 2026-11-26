"""Streamlit presentation layer for financial reconciliation analytics."""

from dataclasses import replace
from datetime import date

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st
from matplotlib.ticker import FuncFormatter

from finrecon.config import DatabaseConfig
from finrecon.dashboard_data import (
    DashboardFilters,
    fetch_exceptions,
    fetch_kpis,
    fetch_transactions,
    get_filter_options,
    load_dashboard_data,
)
from finrecon.database import connect_to_database
from finrecon.excel_export import build_excel_workbook


COLORS = {
    "ink": "#182b3a",
    "muted": "#627386",
    "teal": "#167c72",
    "blue": "#416b8a",
    "amber": "#bb7a21",
    "red": "#b84a4a",
    "grid": "#e5ebef",
}


def _configure_matplotlib() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9,
            "axes.labelcolor": COLORS["muted"],
            "axes.edgecolor": COLORS["grid"],
            "xtick.color": COLORS["muted"],
            "ytick.color": COLORS["muted"],
            "text.color": COLORS["ink"],
            "axes.titleweight": "semibold",
            "axes.titlecolor": COLORS["ink"],
        }
    )


def _bar_chart(frame: pd.DataFrame, label: str, value: str, title: str, color: str):
    fig, ax = plt.subplots(figsize=(7.2, 3.3), constrained_layout=True)
    if frame.empty:
        ax.text(0.5, 0.5, "No records for these filters", ha="center", va="center", color=COLORS["muted"])
        ax.set_axis_off()
    else:
        plot = frame.sort_values(value, ascending=True)
        bars = ax.barh(plot[label].astype(str), plot[value].astype(float), color=color, height=0.62)
        ax.bar_label(bars, padding=4, fmt="%g", color=COLORS["muted"], fontsize=8)
        ax.set_title(title, loc="left", pad=12, fontsize=11)
        ax.grid(axis="x", color=COLORS["grid"], linewidth=0.8)
        ax.set_axisbelow(True)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.spines["bottom"].set_color(COLORS["grid"])
        ax.tick_params(axis="y", length=0)
        ax.tick_params(axis="x", length=0)
        ax.set_xlabel("")
    return fig


def _monthly_chart(frame: pd.DataFrame):
    fig, ax = plt.subplots(figsize=(7.2, 3.3), constrained_layout=True)
    if frame.empty:
        ax.text(0.5, 0.5, "No records for these filters", ha="center", va="center", color=COLORS["muted"])
        ax.set_axis_off()
    else:
        months = pd.to_datetime(frame["month_start"])
        volumes = pd.to_numeric(frame["volume_inr"], errors="coerce").fillna(0)
        ax.bar(months, volumes, width=20, color=COLORS["blue"])
        ax.set_title("Monthly transaction volume · INR", loc="left", pad=12, fontsize=11)
        ax.grid(axis="y", color=COLORS["grid"], linewidth=0.8)
        ax.set_axisbelow(True)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.spines["bottom"].set_color(COLORS["grid"])
        ax.tick_params(axis="both", length=0)
        ax.set_ylabel("")
        ax.set_xlabel("")
        ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"₹{value / 1000:,.0f}k"))
        fig.autofmt_xdate(rotation=0, ha="center")
    return fig


def _show_chart(column, frame: pd.DataFrame, label: str, value: str, title: str, color: str) -> None:
    fig = _bar_chart(frame, label, value, title, color)
    with column.container(border=True):
        st.pyplot(fig, use_container_width=True)
    plt.close(fig)


def _display_frame(frame: pd.DataFrame, *, empty_message: str) -> None:
    if frame.empty:
        st.info(empty_message)
        return
    st.dataframe(frame, use_container_width=True, hide_index=True, height=380)


def _create_filters(options: dict[str, object]) -> DashboardFilters:
    first_date = options["first_date"] or date.today()
    last_date = options["last_date"] or date.today()
    if first_date > last_date:
        first_date, last_date = last_date, first_date
    with st.sidebar:
        st.markdown("## Filters")
        date_selection = st.date_input(
            "Activity date range",
            value=(first_date, last_date),
            min_value=first_date,
            max_value=last_date,
            help="The end date is included in all reports.",
        )
        if isinstance(date_selection, tuple) and len(date_selection) == 2:
            start_date, end_date = date_selection
        elif isinstance(date_selection, tuple) and len(date_selection) == 1:
            start_date = end_date = date_selection[0]
        else:
            start_date = end_date = date_selection

        method_options = list(options["payment_methods"])
        status_options = list(options["transaction_statuses"])
        category_options = list(options["exception_types"])
        selected_methods = st.multiselect("Payment method", method_options, default=method_options)
        selected_statuses = st.multiselect("Transaction status", status_options, default=status_options)
        selected_categories = st.multiselect("Exception category", category_options, default=category_options)
        open_only = st.toggle("Open exceptions only", value=True)
        st.divider()
        st.caption("All demonstration data is synthetic; no real customer records are used.")

    return DashboardFilters(
        start_date=start_date,
        end_date=end_date,
        payment_methods=tuple(selected_methods),
        transaction_statuses=tuple(selected_statuses),
        exception_types=tuple(selected_categories),
        open_exceptions_only=open_only,
    )


def _render_exports(config: DatabaseConfig, filters: DashboardFilters, kpis: dict[str, object]) -> None:
    """Prepare complete filtered report exports only when requested."""
    signature = repr(filters)
    stored = st.session_state.get("finrecon_export")
    if stored and stored["signature"] != signature:
        st.session_state.pop("finrecon_export", None)
        stored = None

    if st.button("Prepare full filtered report", type="secondary"):
        with st.spinner("Preparing report rows…"):
            full_filters = replace(filters, transaction_search="", exception_search="")
            connection = connect_to_database(config)
            try:
                transaction_rows = fetch_transactions(connection, full_filters, limit=None)
                exception_rows = fetch_exceptions(connection, full_filters, limit=None)
            finally:
                connection.close()
            summary_frame = pd.DataFrame(
                [
                    {"metric": "Total transactions", "value": kpis["total_transactions"]},
                    {"metric": "Matched transactions", "value": kpis["matched_transactions"]},
                    {"metric": "Reconciliation rate (%)", "value": kpis["reconciliation_rate_pct"]},
                    {"metric": "Open exceptions", "value": kpis["open_exceptions"]},
                    {"metric": "Failed transactions", "value": kpis["failed_transactions"]},
                    {"metric": "Pending transactions", "value": kpis["pending_transactions"]},
                ]
            )
            workbook = build_excel_workbook(
                {
                    "Transaction Details": transaction_rows,
                    "Unmatched Transactions": exception_rows,
                    "Summary": summary_frame,
                }
            )
            st.session_state["finrecon_export"] = {
                "signature": signature,
                "transactions": transaction_rows.to_csv(index=False).encode("utf-8-sig"),
                "exceptions": exception_rows.to_csv(index=False).encode("utf-8-sig"),
                "workbook": workbook,
                "transaction_count": len(transaction_rows),
                "exception_count": len(exception_rows),
            }
        stored = st.session_state["finrecon_export"]

    if stored:
        st.caption(
            f"Prepared {stored['transaction_count']:,} transactions and "
            f"{stored['exception_count']:,} exception records for the current filters."
        )
        c1, c2, c3 = st.columns(3)
        c1.download_button(
            "Transactions CSV",
            data=stored["transactions"],
            file_name="finrecon_transactions.csv",
            mime="text/csv",
        )
        c2.download_button(
            "Exceptions CSV",
            data=stored["exceptions"],
            file_name="finrecon_exceptions.csv",
            mime="text/csv",
        )
        c3.download_button(
            "Excel workbook",
            data=stored["workbook"],
            file_name="finrecon_report.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


def render_dashboard() -> None:
    """Render the FinRecon dashboard and handle environment/database errors."""
    st.set_page_config(
        page_title="FinRecon | Reconciliation Analytics",
        page_icon="↔",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(
        """
        <style>
        :root {color-scheme: light;}
        [data-testid="stAppViewContainer"], [data-testid="stHeader"] {background: #142735;}
        [data-testid="stAppViewContainer"] {color: #edf3f6;}
        .block-container {max-width: 1480px; padding-top: 1.7rem; padding-bottom: 3rem;}
        [data-testid="stSidebar"] {background: #eaf0f3; border-right: 1px solid #cbd7de;}
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
        [data-testid="stSidebar"] [data-testid="stWidgetLabel"],
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] p,
        [data-testid="stSidebar"] small {color: #203746 !important;}
        [data-testid="stSidebar"] [data-baseweb="select"] > div,
        [data-testid="stSidebar"] input,
        [data-testid="stSidebar"] button {
            color: #203746 !important; background: #fff; border-color: #bdcbd3;}
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {color: #536b79 !important;}
        [data-testid="stMetric"] {box-sizing: border-box; min-height: 116px; width: 100%;
            background: #fff; border: 1px solid #d8e2e8; padding: 1rem 1.05rem;
            border-radius: 10px; box-shadow: 0 2px 8px rgba(5, 25, 38, .10);}
        [data-testid="stMetricLabel"] {color: #536879; font-size: .86rem;
            line-height: 1.35; white-space: normal; overflow: visible;}
        [data-testid="stMetricValue"] {color: #183247; font-size: clamp(1.45rem, 2vw, 1.95rem);
            font-weight: 650; line-height: 1.2; white-space: nowrap; overflow: visible;}
        [data-testid="stMetricValue"] div {overflow: visible;}
        [data-testid="stVerticalBlockBorderWrapper"] {background: #fff;
            border-color: #d6e0e6; border-radius: 10px;}
        [data-testid="stAppViewContainer"] [data-testid="stCaptionContainer"] {color: #c2d0d8;}
        [data-testid="stAppViewContainer"] [data-testid="stMarkdownContainer"] p {color: #e2ebef;}
        h1, h2, h3, h4 {color: #f3f7f9; letter-spacing: -.015em;}
        [data-testid="stTabs"] button[role="tab"] {color: #cfdae0; font-weight: 600;}
        [data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
            color: #7ed2c5; border-bottom-color: #55b8a9;}
        .fr-eyebrow {color: #78c9bb; font-size: .74rem; font-weight: 700;
            letter-spacing: .13em; text-transform: uppercase; margin-bottom: -.55rem;}
        .fr-note {border: 1px solid #38505f; border-left: 3px solid #45a99a;
            background: #1b3342; color: #dce8ed; padding: .75rem 1rem; border-radius: 7px;}
        </style>
        """,
        unsafe_allow_html=True,
    )
    _configure_matplotlib()

    with st.sidebar:
        st.markdown("# FinRecon")
        st.caption("Financial operations analytics")
        st.divider()

    st.markdown('<div class="fr-eyebrow">FINANCIAL OPERATIONS · RECONCILIATION</div>', unsafe_allow_html=True)
    st.title("FinRecon")
    st.subheader("Transaction control room")
    st.caption("A ledger-first view of bank matching, payment performance, and exception workload.")
    st.markdown(
        '<div class="fr-note">Portfolio demonstration · All customer and transaction records are synthetic.</div>',
        unsafe_allow_html=True,
    )
    st.markdown("All synthetic data is generated for this portfolio demonstration.")

    try:
        config = DatabaseConfig.from_environment()
    except ValueError as exc:
        st.error(str(exc))
        st.info("Add the local MySQL values to the gitignored `.env` file, then rerun the app.")
        return

    connection = None
    try:
        connection = connect_to_database(config)
        options = get_filter_options(connection)
        if options["first_date"] is None:
            st.warning("The transactions table is empty. Load the synthetic datasets before using the dashboard.")
            return
        filters = _create_filters(options)
        if not filters.payment_methods or not filters.transaction_statuses or not filters.exception_types:
            st.info("Select at least one payment method, transaction status, and exception category to view results.")
            return
        data = load_dashboard_data(connection, filters)
    except Exception:
        # Keep connector diagnostics and credentials out of the interface.
        st.error("FinRecon could not load dashboard data from MySQL.")
        st.caption("Check that MySQL is running, `.env` values are correct, and Phase 4 data is loaded.")
        return
    finally:
        if connection is not None:
            connection.close()

    kpis = data["kpis"]
    kpi_rows = (
        (
            ("Total transactions", f"{kpis['total_transactions']:,}"),
            ("Matched transactions", f"{kpis['matched_transactions']:,}"),
            ("Reconciliation rate", f"{kpis['reconciliation_rate_pct']:.2f}%"),
        ),
        (
            ("Open exceptions", f"{kpis['open_exceptions']:,}"),
            ("Failed transactions", f"{kpis['failed_transactions']:,}"),
            ("Pending transactions", f"{kpis['pending_transactions']:,}"),
        ),
    )
    for metric_row in kpi_rows:
        metric_columns = st.columns(3, gap="medium")
        for column, (label, value) in zip(metric_columns, metric_row):
            column.metric(label, value)
    st.caption("Transaction KPIs count ledger transactions. Bank statement rows and exception records are reported separately.")

    overview_tab, investigation_tab, reports_tab = st.tabs(
        ["Overview", "Exception investigation", "Reports & exports"]
    )
    with overview_tab:
        left, right = st.columns(2, gap="large")
        _show_chart(
            left, data["reconciliation_status"], "reconciliation_status", "result_count",
            "Reconciliation result rows", COLORS["teal"],
        )
        _show_chart(
            right, data["exception_categories"], "exception_type", "exception_count",
            "Open exceptions by category", COLORS["amber"],
        )
        left, right = st.columns(2, gap="large")
        monthly_fig = _monthly_chart(data["monthly_volume"])
        with left.container(border=True):
            st.pyplot(monthly_fig, use_container_width=True)
        plt.close(monthly_fig)
        _show_chart(
            right, data["payment_performance"], "payment_method", "failure_rate_pct",
            "Failure rate by payment method · %", COLORS["red"],
        )
        st.caption("Payment-method failure rates use all statuses, even when the transaction-status filter narrows other views.")

    with investigation_tab:
        st.subheader("Transaction records")
        transaction_search = st.text_input(
            "Search transaction ID or reference", key="transaction_search"
        )
        transaction_filters = replace(filters, transaction_search=transaction_search)
        if transaction_search.strip():
            table_connection = None
            try:
                table_connection = connect_to_database(config)
                transaction_rows = fetch_transactions(table_connection, transaction_filters)
            except Exception:
                transaction_rows = data["transactions"]
                st.warning("Search could not refresh from MySQL; showing the dashboard result set.")
            finally:
                if table_connection is not None:
                    table_connection.close()
        else:
            transaction_rows = data["transactions"]
        st.caption(f"Showing up to {len(transaction_rows):,} rows; narrow the date range or search to find a specific record.")
        _display_frame(transaction_rows, empty_message="No transactions match these filters.")

        st.subheader("Exception detail")
        exception_search = st.text_input(
            "Search reference, category, reason, or exception ID", key="exception_search"
        )
        exception_filters = replace(
            filters,
            exception_search=exception_search,
        )
        if exception_search.strip():
            table_connection = None
            try:
                table_connection = connect_to_database(config)
                exception_rows = fetch_exceptions(table_connection, exception_filters)
            except Exception:
                exception_rows = data["exceptions"]
                st.warning("Exception search could not refresh from MySQL; showing the dashboard result set.")
            finally:
                if table_connection is not None:
                    table_connection.close()
        else:
            exception_rows = data["exceptions"]
        st.caption("Amount difference is bank amount minus transaction amount when both values are available.")
        _display_frame(exception_rows, empty_message="No exceptions match these filters.")

    with reports_tab:
        st.subheader("Download reports")
        st.write(
            "Prepare exports for the selected date, payment-method, status, and exception-category filters. "
            "The workbook contains transaction details, exception records, and a KPI summary."
        )
        try:
            _render_exports(config, filters, kpis)
        except Exception:
            st.error("Could not prepare the report export. Verify the MySQL connection and try again.")
