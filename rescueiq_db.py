"""Shared SQLite/PostgreSQL connection adapter for RescueIQ auxiliary modules.

The main Flask application keeps its existing adapter. This module lets the
drone and Butterfly simulation modules use the same Supabase PostgreSQL
database in serverless deployments while retaining SQLite for local demos.
"""
from __future__ import annotations

import os
import sqlite3

DATABASE_URL = os.environ.get("RESCUEIQ_DATABASE_URL", "").strip()
USE_POSTGRES = bool(DATABASE_URL)

try:
    import psycopg
except ImportError:
    psycopg = None

if USE_POSTGRES and psycopg is None:
    raise RuntimeError("PostgreSQL selected but psycopg is not installed.")


class HybridRow(dict):
    """Dictionary row with SQLite-compatible numeric indexing."""
    def __init__(self, columns, values):
        super().__init__(zip(columns, values))
        self._values = tuple(values)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return super().__getitem__(key)


def _row_factory(cursor):
    if cursor.description is None:
        from psycopg.rows import tuple_row
        return tuple_row(cursor)
    columns = [column.name for column in cursor.description]
    return lambda values: HybridRow(columns, values)


class PostgresConnection:
    def __init__(self, database_url):
        self.connection = psycopg.connect(
            database_url, row_factory=_row_factory, connect_timeout=5
        )

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            if exc_type is None:
                self.connection.commit()
            else:
                self.connection.rollback()
        finally:
            self.connection.close()
        return False

    @property
    def row_factory(self):
        return _row_factory

    @row_factory.setter
    def row_factory(self, value):
        # PostgreSQL rows are always HybridRow instances.
        pass

    @staticmethod
    def _sql(statement):
        return statement.replace("?", "%s")

    def execute(self, statement, parameters=None):
        return self.connection.execute(
            self._sql(statement), () if parameters is None else parameters
        )

    def executemany(self, statement, parameters):
        return self.connection.cursor().executemany(
            self._sql(statement), parameters
        )

    def executescript(self, script):
        cursor = None
        for statement in script.split(";"):
            if statement.strip():
                cursor = self.connection.execute(statement)
        return cursor

    def commit(self):
        self.connection.commit()


def connect_database(sqlite_path, timeout=15, foreign_keys=True):
    """Connect to Supabase PostgreSQL when configured, otherwise local SQLite."""
    if USE_POSTGRES:
        return PostgresConnection(DATABASE_URL)
    conn = sqlite3.connect(sqlite_path, timeout=timeout)
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout = {int(timeout * 1000)}")
    if foreign_keys:
        conn.execute("PRAGMA foreign_keys = ON")
    return conn
