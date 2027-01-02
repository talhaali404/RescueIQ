"""Shared PostgreSQL fixed-window storage for Flask-Limiter.

The backend stores only SHA-256 hashes of limiter keys. PostgreSQL UPSERT
serializes increments across Vercel instances without a separate Redis service.
"""
from __future__ import annotations

import hashlib
import time
from typing import Any, Callable

from limits.storage import Storage


class SupabasePostgresStorage(Storage):
    """Atomic fixed-window limiter storage backed by the existing Supabase DB."""

    STORAGE_SCHEME = ["rescueiq-postgres"]

    def __init__(
        self,
        uri: str | None = None,
        connect_factory: Callable[[], Any] | None = None,
        **options: Any,
    ) -> None:
        super().__init__(uri, **options)
        if not callable(connect_factory):
            raise RuntimeError("PostgreSQL rate-limit storage requires the application DB connection factory.")
        self._connect_factory = connect_factory

    @property
    def base_exceptions(self) -> type[Exception] | tuple[type[Exception], ...]:
        return Exception

    @staticmethod
    def _key_hash(key: str) -> str:
        return hashlib.sha256(str(key).encode("utf-8")).hexdigest()

    @staticmethod
    def _value(row: Any, name: str, index: int = 0) -> Any:
        if row is None:
            return None
        if hasattr(row, "get"):
            return row.get(name)
        return row[index]

    def check(self) -> bool:
        with self._connect_factory() as db:
            db.execute("SELECT 1").fetchone()
        return True

    def incr(self, key: str, expiry: int, *args: Any, amount: int = 1, **kwargs: Any) -> int:
        # limits 4.x uses (key, expiry, amount); earlier supported releases may
        # pass elastic_expiry before amount. Accept both fixed-window call forms.
        elastic_expiry = bool(kwargs.pop("elastic_expiry", False))
        if kwargs:
            raise TypeError("Unsupported rate-limit increment options.")
        if len(args) == 1:
            if isinstance(args[0], bool):
                elastic_expiry = args[0]
            else:
                amount = args[0]
        elif len(args) == 2:
            elastic_expiry = bool(args[0])
            amount = args[1]
        elif len(args) > 2:
            raise TypeError("Unsupported rate-limit increment arguments.")
        window_seconds = max(1, int(expiry))
        increment = max(1, int(amount))
        with self._connect_factory() as db:
            row = db.execute(
                """
                INSERT INTO public.rate_limit_counters (
                    key_hash, counter, expires_at, updated_at
                )
                VALUES (?, ?, NOW() + (? * INTERVAL '1 second'), NOW())
                ON CONFLICT (key_hash) DO UPDATE
                SET counter = CASE
                        WHEN public.rate_limit_counters.expires_at <= NOW()
                        THEN EXCLUDED.counter
                        ELSE public.rate_limit_counters.counter + EXCLUDED.counter
                    END,
                    expires_at = CASE
                        WHEN public.rate_limit_counters.expires_at <= NOW() OR ?
                        THEN EXCLUDED.expires_at
                        ELSE public.rate_limit_counters.expires_at
                    END,
                    updated_at = NOW()
                RETURNING counter
                """,
                (self._key_hash(key), increment, window_seconds, elastic_expiry),
            ).fetchone()
        value = self._value(row, "counter")
        if value is None:
            raise RuntimeError("PostgreSQL rate-limit increment returned no counter.")
        return int(value)

    def get(self, key: str) -> int:
        with self._connect_factory() as db:
            row = db.execute(
                """
                SELECT counter
                FROM public.rate_limit_counters
                WHERE key_hash = ? AND expires_at > NOW()
                """,
                (self._key_hash(key),),
            ).fetchone()
        value = self._value(row, "counter")
        return int(value or 0)

    def get_expiry(self, key: str) -> int:
        with self._connect_factory() as db:
            row = db.execute(
                """
                SELECT EXTRACT(EPOCH FROM expires_at)::BIGINT AS expiry
                FROM public.rate_limit_counters
                WHERE key_hash = ? AND expires_at > NOW()
                """,
                (self._key_hash(key),),
            ).fetchone()
        value = self._value(row, "expiry")
        return int(value) if value is not None else int(time.time())

    def clear(self, key: str) -> None:
        with self._connect_factory() as db:
            db.execute(
                "DELETE FROM public.rate_limit_counters WHERE key_hash = ?",
                (self._key_hash(key),),
            )

    def reset(self) -> int:
        with self._connect_factory() as db:
            cursor = db.execute("DELETE FROM public.rate_limit_counters")
            return int(getattr(cursor, "rowcount", 0) or 0)
