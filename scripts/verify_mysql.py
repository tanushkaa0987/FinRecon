"""Check MySQL 8, imported rows, SQL reports, routines, and exception trigger."""

from datetime import date
from pathlib import Path
import re
import sys

import mysql.connector
import pandas as pd
from mysql.connector import Error as MySQLError

from finrecon.config import DatabaseConfig
from finrecon.database import (
    CSV_FILES,
    build_exception_rows,
    read_synthetic_csvs,
)
from finrecon.reconciliation import reconcile_transactions


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIRECTORY = PROJECT_ROOT / "data" / "synthetic"
QUERY_DIRECTORY = PROJECT_ROOT / "sql" / "queries"


def _execute_query_file(cursor, path: Path) -> list[tuple[list[str], list[tuple]]]:
    sql = "\n".join(
        line for line in path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("--")
    )
    outputs: list[tuple[list[str], list[tuple]]] = []
    for statement in (part.strip() for part in sql.split(";")):
        if not statement:
            continue
        cursor.execute(statement)
        if cursor.with_rows:
            columns = [column[0] for column in cursor.description]
            outputs.append((columns, cursor.fetchall()))
        else:
            outputs.append(([], []))
    return outputs


def main() -> None:
    config = DatabaseConfig.from_environment()
    connection = None
    cursor = None
    try:
        connection = mysql.connector.connect(
            host=config.host,
            port=config.port,
            database=config.database,
            user=config.user,
            password=config.password,
            connection_timeout=5,
        )
        cursor = connection.cursor()
        cursor.execute("SELECT VERSION()")
        version = str(cursor.fetchone()[0])
        if not version.startswith("8."):
            raise RuntimeError(f"Expected MySQL 8, connected to version {version}.")
        print(f"Connectivity: MySQL {version}")

        datasets = read_synthetic_csvs(DATA_DIRECTORY)
        reconciliation = reconcile_transactions(
            datasets["transactions"], datasets["bank_statements"]
        )
        expected_counts = {
            name: len(pd.read_csv(DATA_DIRECTORY / filename, keep_default_na=False))
            for name, filename in CSV_FILES.items()
        }
        expected_counts.update(
            {
                "reconciliation_runs": 1,
                "reconciliation_results": len(reconciliation.results),
                "reconciliation_exceptions": len(build_exception_rows(reconciliation)),
                "reconciliation_audit": len(reconciliation.audit_log),
            }
        )
        for table, expected in expected_counts.items():
            cursor.execute(f"SELECT COUNT(*) FROM `{table}`")
            actual = int(cursor.fetchone()[0])
            if actual != expected:
                raise RuntimeError(
                    f"{table} count mismatch: expected {expected}, found {actual}."
                )
            print(f"Record count {table}: {actual:,} OK")

        relationship_checks = {
            "transactions without customer": """SELECT COUNT(*) FROM transactions t
                LEFT JOIN customers c ON c.customer_id=t.customer_id
                WHERE c.customer_id IS NULL""",
            "bank rows with invalid transaction link": """SELECT COUNT(*) FROM bank_statements b
                LEFT JOIN transactions t ON t.transaction_id=b.transaction_id
                WHERE b.transaction_id IS NOT NULL AND t.transaction_id IS NULL""",
            "settlements without transaction": """SELECT COUNT(*) FROM settlements s
                LEFT JOIN transactions t ON t.transaction_id=s.transaction_id
                WHERE t.transaction_id IS NULL""",
            "disputes without transaction": """SELECT COUNT(*) FROM disputes d
                LEFT JOIN transactions t ON t.transaction_id=d.transaction_id
                WHERE t.transaction_id IS NULL""",
        }
        for label, query in relationship_checks.items():
            cursor.execute(query)
            if int(cursor.fetchone()[0]) != 0:
                raise RuntimeError(f"Referential-integrity check failed: {label}.")
            print(f"Referential integrity: {label}: 0 OK")

        cursor.execute(
            """SELECT CONSTRAINT_TYPE, COUNT(*)
               FROM information_schema.TABLE_CONSTRAINTS
               WHERE CONSTRAINT_SCHEMA = %s
                 AND TABLE_NAME IN (
                    'customers', 'transactions', 'bank_statements', 'settlements',
                    'disputes', 'reconciliation_runs', 'reconciliation_results',
                    'reconciliation_exceptions', 'reconciliation_audit'
                 )
                 AND CONSTRAINT_TYPE IN ('PRIMARY KEY', 'FOREIGN KEY')
               GROUP BY CONSTRAINT_TYPE""",
            (config.database,),
        )
        constraint_counts = dict(cursor.fetchall())
        if constraint_counts.get("PRIMARY KEY", 0) != 9:
            raise RuntimeError("Expected one primary key on each of the nine tables.")
        if constraint_counts.get("FOREIGN KEY", 0) != 12:
            raise RuntimeError("Expected 12 declared foreign-key relationships.")
        print("Constraints: 9 primary keys and 12 foreign keys OK")

        for path in sorted(QUERY_DIRECTORY.glob("*.sql")):
            if path.name.startswith("10_"):
                continue  # The plan comparison is executed after version inspection.
            outputs = _execute_query_file(cursor, path)
            print(f"SQL report {path.name}: {len(outputs)} statement(s)")
            for statement_number, (columns, rows) in enumerate(outputs, start=1):
                print(f"  statement {statement_number}: {len(rows):,} row(s)")
                for row in rows[:5]:
                    print("   ", dict(zip(columns, row)))

        match = re.match(r"^(\d+)\.(\d+)\.(\d+)", version)
        if match is None:
            raise RuntimeError(f"Could not parse MySQL version string {version!r}.")
        version_tuple = tuple(int(part) for part in match.groups())
        explain_file = (QUERY_DIRECTORY / "10_explain_plan_comparison.sql").read_text(
            encoding="utf-8"
        )
        if version_tuple < (8, 0, 18):
            explain_file = explain_file.replace("EXPLAIN ANALYZE", "EXPLAIN")
        explain_script = "\n".join(
            line for line in explain_file.splitlines()
            if not line.lstrip().startswith("--")
        )
        for plan_number, statement in enumerate(
            (part.strip() for part in explain_script.split(";")), start=1
        ):
            if not statement:
                continue
            cursor.execute(statement)
            print(f"EXPLAIN plan {plan_number}:")
            for row in cursor.fetchall():
                print("   ", row)

        cursor.execute(
            "SELECT fn_success_rate_pct(%s, %s)",
            (date(2025, 1, 1), date(2025, 12, 31)),
        )
        print(f"Stored function: success rate {cursor.fetchone()[0]}%")

        cursor.callproc(
            "sp_monthly_transaction_summary",
            [date(2025, 1, 1), date(2025, 12, 31)],
        )
        procedure_rows = []
        for result in cursor.stored_results():
            procedure_rows.extend(result.fetchall())
        if len(procedure_rows) != 12:
            raise RuntimeError(
                f"Expected 12 monthly procedure rows, received {len(procedure_rows)}."
            )
        print(f"Stored procedure: {len(procedure_rows)} monthly rows OK")

        cursor.execute(
            "SELECT exception_id FROM reconciliation_exceptions "
            "WHERE exception_status = 'OPEN' LIMIT 1"
        )
        first_exception = cursor.fetchone()
        if first_exception is None:
            raise RuntimeError("No open exception is available to verify the trigger.")
        connection.commit()
        connection.start_transaction()
        cursor.execute(
            "UPDATE reconciliation_exceptions SET exception_status = 'RESOLVED' "
            "WHERE exception_id = %s",
            (first_exception[0],),
        )
        cursor.execute(
            "SELECT resolved_at FROM reconciliation_exceptions WHERE exception_id = %s",
            (first_exception[0],),
        )
        if cursor.fetchone()[0] is None:
            connection.rollback()
            raise RuntimeError("Exception-resolution trigger did not set resolved_at.")
        connection.rollback()
        print("Trigger: resolution timestamp set; verification rolled back cleanly")
        print("All MySQL verification checks passed.")
    except (OSError, MySQLError, RuntimeError) as exc:
        if connection is not None and connection.in_transaction:
            connection.rollback()
        print(f"MySQL verification failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


if __name__ == "__main__":
    main()
