"""Create the MySQL 8 tables after the database has been created."""

from pathlib import Path

import mysql.connector
from mysql.connector import Error as MySQLError

from finrecon.config import DatabaseConfig


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_FILE = PROJECT_ROOT / "sql" / "schema" / "001_create_schema.sql"


def split_sql_statements(script: str) -> list[str]:
    """Split DDL at statement terminators, preserving semicolons in quoted text."""
    statements: list[str] = []
    current: list[str] = []
    quote: str | None = None
    escaped = False

    for character in script:
        if quote is not None:
            current.append(character)
            if escaped:
                escaped = False
            elif character == "\\" and quote in {"'", '"'}:
                escaped = True
            elif character == quote:
                quote = None
        elif character in {"'", '"', "`"}:
            quote = character
            current.append(character)
        elif character == ";":
            statement = "".join(current).strip()
            if statement:
                statements.append(statement)
            current.clear()
        else:
            current.append(character)

    if quote is not None:
        raise ValueError("Schema SQL contains an unterminated quoted value.")

    remainder = "".join(current).strip()
    if remainder:
        statements.append(remainder)
    return statements


def main() -> None:
    config = DatabaseConfig.from_environment()
    connection = None
    try:
        # Database creation is an administrative step handled by 000_create_database.sql.
        connection = mysql.connector.connect(
            host=config.host,
            port=config.port,
            database=config.database,
            user=config.user,
            password=config.password,
            autocommit=True,
            connection_timeout=5,
        )
        cursor = connection.cursor()
        script = SCHEMA_FILE.read_text(encoding="utf-8")
        for statement in split_sql_statements(script):
            cursor.execute(statement)
        cursor.close()
        print(f"Created or verified FinRecon tables in {config.database}.")
    except (OSError, MySQLError) as exc:
        raise SystemExit(f"Could not create the FinRecon schema: {exc}") from exc
    finally:
        if connection is not None and connection.is_connected():
            connection.close()


if __name__ == "__main__":
    main()
