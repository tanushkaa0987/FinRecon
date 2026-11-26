"""Validate CSVs, reconcile them in Python, then load them into MySQL 8."""

from pathlib import Path

from finrecon.database import connect_to_database, load_synthetic_project


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIRECTORY = PROJECT_ROOT / "data" / "synthetic"


def main() -> None:
    connection = connect_to_database()
    try:
        result = load_synthetic_project(connection, DATA_DIRECTORY)
    finally:
        connection.close()

    print(f"Loaded MySQL reconciliation run {result.run_id}.")
    for table_name, row_count in result.row_counts.items():
        print(f"{table_name}: {row_count:,} rows")


if __name__ == "__main__":
    main()
