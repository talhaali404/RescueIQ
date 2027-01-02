"""Shared pooled SQLite/PostgreSQL connection adapter for RescueIQ auxiliary modules.

The main Flask app owns its own request pool. This module provides a separate,
strictly bounded pool for drone and Butterfly modules so serverless requests do
not open an unbounded fresh PostgreSQL connection for every auxiliary query.
"""
from __future__ import annotations

import atexit
import os
import sqlite3
import threading

from flask import has_request_context, session

DATABASE_URL = os.environ.get("RESCUEIQ_DATABASE_URL", "").strip()
USE_POSTGRES = bool(DATABASE_URL)

try:
    import psycopg
    from psycopg.rows import tuple_row
    from psycopg_pool import ConnectionPool
except ImportError:
    psycopg = None
    tuple_row = None
    ConnectionPool = None

if USE_POSTGRES and (psycopg is None or ConnectionPool is None):
    raise RuntimeError("PostgreSQL selected but psycopg and psycopg-pool are not installed.")


def apply_request_identity(connection):
    """Select a server-only backend role and set transaction-local session identity.

    Use the dedicated non-BYPASSRLS role for HTTP requests so tenant policies
    are enforced. Trusted background workers without a Flask request context
    retain the server-only service_role for maintenance jobs that have no user
    identity. The compatibility fallback is service_role when the migration
    has not yet provisioned the dedicated role.
    """
    # Requests must use the tenant-aware role. A trusted worker without an
    # HTTP request has no end-user identity and may need cross-tenant maintenance.
    preferred_role = "rescueiq_app_runtime" if has_request_context() else "service_role"
    connection.execute(
        """
        SELECT pg_catalog.set_config('role', backend_role.rolname, true)
        FROM pg_catalog.pg_roles AS backend_role
        WHERE backend_role.rolname IN ('rescueiq_app_runtime', 'service_role')
          AND pg_catalog.pg_has_role(
              session_user, backend_role.oid, 'MEMBER'
          )
        ORDER BY CASE WHEN backend_role.rolname = %s THEN 0 ELSE 1 END
        LIMIT 1
        """,
        (preferred_role,),
    )

    value = ""
    if has_request_context():
        # Administrator login deliberately keeps the account in a pending
        # MFA session until the authenticator challenge/enrollment is complete.
        # RLS still needs that verified server-side identity while those routes
        # read the matching administrator row; otherwise the self-select policy
        # sees NULL and the MFA setup route silently redirects back to login.
        raw = session.get("user_id") or session.get("mfa_pending_user_id")
        if not isinstance(raw, bool) and isinstance(raw, (int, str)):
            candidate = str(raw)
            if candidate.isascii() and candidate.isdecimal():
                number = int(candidate)
                if 0 < number <= 9223372036854775807:
                    value = candidate
    connection.execute(
        "SELECT pg_catalog.set_config('rescueiq.user_id', %s, true)",
        (value,),
    )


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
        return tuple_row(cursor)
    columns = [column.name for column in cursor.description]
    return lambda values: HybridRow(columns, values)


_aux_pool = None
_aux_pool_lock = threading.Lock()


def _get_aux_pool():
    """Create one bounded pool per warm process, with conservative Vercel sizing."""
    global _aux_pool
    if _aux_pool is None:
        with _aux_pool_lock:
            if _aux_pool is None:
                hosted = os.environ.get("VERCEL", "").strip() == "1"
                pool = ConnectionPool(
                    conninfo=DATABASE_URL,
                    min_size=0,
                    max_size=1 if hosted else 2,
                    timeout=5,
                    kwargs={
                        "row_factory": _row_factory,
                        "connect_timeout": 5,
                        **({"sslmode": "require", "prepare_threshold": None} if hosted else {}),
                    },
                    open=False,
                    name="rescueiq-auxiliary",
                )
                pool.open(wait=False)
                _aux_pool = pool
    return _aux_pool


def _close_aux_pool():
    if _aux_pool is not None:
        _aux_pool.close()


atexit.register(_close_aux_pool)


class PostgresConnection:
    """SQLite-compatible facade over a connection leased from the shared pool."""
    def __init__(self, pool):
        self._pool_context = pool.connection(timeout=5)
        self.connection = None

    def __enter__(self):
        self.connection = self._pool_context.__enter__()
        try:
            apply_request_identity(self.connection)
        except Exception as exc:
            self._pool_context.__exit__(type(exc), exc, exc.__traceback__)
            self.connection = None
            raise
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return self._pool_context.__exit__(exc_type, exc_value, traceback)
        finally:
            self.connection = None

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
        if self.connection is None:
            raise RuntimeError("Database connection must be used inside a context manager.")
        return self.connection.execute(
            self._sql(statement), () if parameters is None else parameters
        )

    def executemany(self, statement, parameters):
        if self.connection is None:
            raise RuntimeError("Database connection must be used inside a context manager.")
        return self.connection.cursor().executemany(
            self._sql(statement), parameters
        )

    def executescript(self, script):
        if self.connection is None:
            raise RuntimeError("Database connection must be used inside a context manager.")
        cursor = None
        for statement in script.split(";"):
            if statement.strip():
                cursor = self.connection.execute(statement)
        return cursor

    def commit(self):
        if self.connection is None:
            raise RuntimeError("Database connection must be used inside a context manager.")
        self.connection.commit()
        apply_request_identity(self.connection)


def set_device_rls_context(db, token_hash):
    """Attach a verified, hashed device credential to the current transaction.

    Call only after hashing the bearer token received by a device endpoint.
    The value is transaction-local and never persisted on a pooled connection.
    """
    if USE_POSTGRES:
        db.execute(
            "SELECT pg_catalog.set_config('rescueiq.device_token_hash', ?, true)",
            (token_hash,),
        )


def connect_database(sqlite_path, timeout=15, foreign_keys=True):
    """Connect to Supabase PostgreSQL when configured, otherwise local SQLite."""
    if USE_POSTGRES:
        return PostgresConnection(_get_aux_pool())
    conn = sqlite3.connect(sqlite_path, timeout=timeout)
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout = {int(timeout * 1000)}")
    if foreign_keys:
        conn.execute("PRAGMA foreign_keys = ON")
    return conn
