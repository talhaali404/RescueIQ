"""Copy RescueIQ's primary SQLite database into a fresh PostgreSQL database.

This is a one-way, non-destructive data-copy utility. It never modifies or
deletes the SQLite source and refuses to copy into non-empty target tables.
It does not switch the Flask application runtime to PostgreSQL.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCHEMA = ROOT / "migrations" / "postgresql" / "001_initial_schema.sql"
TABLE_ORDER = (
    "users",
    "password_reset_tokens",
    "response_teams",
    "incidents",
    "app_settings",
    "escalation_history",
    "audit_events",
    "notifications",
)
REQUIRED_SOURCE_TABLES = {"users", "incidents", "response_teams"}
VERSION = "001_initial_schema"


def _sqlite_tables(source: sqlite3.Connection) -> set[str]:
    return {
        row[0]
        for row in source.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }


def _postgres_columns(destination: psycopg.Connection, table: str) -> list[str]:
    rows = destination.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = %s
        ORDER BY ordinal_position
        """,
        (table,),
    ).fetchall()
    return [row[0] for row in rows]


def _assert_empty_target(destination: psycopg.Connection) -> None:
    for table in TABLE_ORDER:
        count = destination.execute(
            sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(table))
        ).fetchone()[0]
        if count:
            raise RuntimeError(
                f"Target table '{table}' already contains {count} row(s). "
                "Migration stopped without copying data. Use a fresh, dedicated database."
            )


def _copy_table(
    source: sqlite3.Connection,
    destination: psycopg.Connection,
    table: str,
) -> int:
    source_columns = [
        row[1] for row in source.execute(
            f'PRAGMA table_info("{table}")'
        ).fetchall()
    ]
    target_columns = _postgres_columns(destination, table)

    missing_columns = sorted(set(source_columns) - set(target_columns))
    if missing_columns:
        raise RuntimeError(
            f"Target schema for '{table}' is missing source columns: "
            f"{', '.join(missing_columns)}. Migration stopped to prevent data loss."
        )

    columns = source_columns
    if not columns:
        return 0

    # Table and column names come only from the fixed migration allow-list and
    # SQLite's own schema metadata; values are always parameterized on INSERT.
    quoted_columns = ", ".join(f'"{column}"' for column in columns)
    source_cursor = source.execute(
        f'SELECT {quoted_columns} FROM "{table}"'
    )
    insert_statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(table),
        sql.SQL(", ").join(sql.Identifier(column) for column in columns),
        sql.SQL(", ").join(sql.Placeholder() for _ in columns),
    )

    copied = 0
    while True:
        batch = source_cursor.fetchmany(500)
        if not batch:
            break
        destination.cursor().executemany(
            insert_statement, [tuple(row) for row in batch]
        )
        copied += len(batch)
    return copied


def migrate(
    source_path: str | Path,
    database_url: str,
    schema_path: str | Path = DEFAULT_SCHEMA,
) -> dict[str, int]:
    """Copy all available primary application tables and verify row counts."""
    source_path = Path(source_path).expanduser().resolve()
    schema_path = Path(schema_path).resolve()
    if not source_path.is_file():
        raise FileNotFoundError(f"SQLite source database not found: {source_path}")
    if not database_url.startswith(("postgresql://", "postgres://")):
        raise ValueError("Target must be a PostgreSQL connection URL.")
    if not schema_path.is_file():
        raise FileNotFoundError(f"PostgreSQL schema file not found: {schema_path}")

    schema_sql = schema_path.read_text(encoding="utf-8")
    source_uri = f"file:{source_path.as_posix()}?mode=ro"
    copied_counts: dict[str, int] = {}

    with sqlite3.connect(source_uri, uri=True) as source:
        source.row_factory = sqlite3.Row
        existing = _sqlite_tables(source)
        missing = REQUIRED_SOURCE_TABLES - existing
        if missing:
            raise RuntimeError(
                "SQLite source is missing required tables: "
                + ", ".join(sorted(missing))
            )

        with psycopg.connect(database_url) as destination:
            destination.execute(schema_sql)
            _assert_empty_target(destination)

            for table in TABLE_ORDER:
                if table not in existing:
                    copied_counts[table] = 0
                    continue
                copied_counts[table] = _copy_table(source, destination, table)

            for table in ("users", "password_reset_tokens", "response_teams", "incidents", "escalation_history", "audit_events", "notifications"):
                destination.execute(
                    sql.SQL(
                        """
                        SELECT setval(
                            pg_get_serial_sequence(%s, 'id'),
                            COALESCE(MAX(id), 1),
                            MAX(id) IS NOT NULL
                        )
                        FROM {}
                        """
                    ).format(sql.Identifier(table)),
                    (table,),
                )

            destination.execute(
                """
                INSERT INTO schema_migrations(version)
                VALUES (%s)
                ON CONFLICT(version) DO NOTHING
                """,
                (VERSION,),
            )

            for table, expected in copied_counts.items():
                actual = destination.execute(
                    sql.SQL("SELECT COUNT(*) FROM {}").format(
                        sql.Identifier(table)
                    )
                ).fetchone()[0]
                if actual != expected:
                    raise RuntimeError(
                        f"Row-count verification failed for '{table}': "
                        f"SQLite={expected}, PostgreSQL={actual}."
                    )

    return copied_counts


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Copy RescueIQ's primary SQLite data to a fresh PostgreSQL database."
    )
    parser.add_argument(
        "--source",
        default=os.environ.get("RESCUEIQ_SQLITE_SOURCE", "rescueiq.db"),
        help="Path to the existing SQLite database (default: RESCUEIQ_SQLITE_SOURCE or rescueiq.db).",
    )
    parser.add_argument(
        "--database-url",
        default=os.environ.get("RESCUEIQ_POSTGRES_DSN"),
        help="PostgreSQL URL (default: RESCUEIQ_POSTGRES_DSN).",
    )
    parser.add_argument(
        "--schema",
        default=str(DEFAULT_SCHEMA),
        help="Path to the PostgreSQL schema SQL file.",
    )
    args = parser.parse_args()

    if not args.database_url:
        parser.error("Provide --database-url or set RESCUEIQ_POSTGRES_DSN.")

    counts = migrate(args.source, args.database_url, args.schema)
    print("Migration completed and row counts verified:")
    for table, count in counts.items():
        print(f"  {table}: {count}")
    print("SQLite source was left unchanged. Flask still uses SQLite until a separate runtime cutover.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
