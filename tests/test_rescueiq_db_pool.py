from contextlib import contextmanager

import rescueiq_db


class FakeConnection:
    def __init__(self):
        self.executed = []

    def execute(self, statement, parameters=()):
        self.executed.append((statement, parameters))
        return "cursor"

    def cursor(self):
        return self

    def executemany(self, statement, parameters):
        self.executed.append((statement, list(parameters)))
        return "cursor"

    def commit(self):
        self.executed.append(("COMMIT", ()))


class FakePool:
    def __init__(self):
        self.connection_calls = []
        self.connection_obj = FakeConnection()
        self.exit_args = None

    @contextmanager
    def connection(self, timeout):
        self.connection_calls.append(timeout)
        try:
            yield self.connection_obj
        except Exception as exc:
            self.exit_args = type(exc)
            raise
        else:
            self.exit_args = None


def test_auxiliary_postgres_adapter_leases_and_returns_pooled_connection(monkeypatch):
    pool = FakePool()
    monkeypatch.setattr(rescueiq_db, "USE_POSTGRES", True)
    monkeypatch.setattr(rescueiq_db, "_aux_pool", pool)

    with rescueiq_db.connect_database("unused") as db:
        assert db.execute("SELECT * FROM incidents WHERE id=?", (7,)) == "cursor"

    assert pool.connection_calls == [5]
    executed = pool.connection_obj.executed
    assert len(executed) == 3
    assert "set_config('role'" in executed[0][0]
    assert executed[1] == (
        "SELECT pg_catalog.set_config('rescueiq.user_id', %s, true)", ("",)
    )
    assert executed[2] == ("SELECT * FROM incidents WHERE id=%s", (7,))
    assert pool.exit_args is None


def test_auxiliary_pool_uses_single_connection_per_vercel_instance(monkeypatch):
    captured = {}

    class Pool:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def open(self, wait=False):
            captured["open_wait"] = wait

    monkeypatch.setattr(rescueiq_db, "ConnectionPool", Pool)
    monkeypatch.setattr(rescueiq_db, "DATABASE_URL", "postgresql://user:pass@db.example.test/app")
    monkeypatch.setattr(rescueiq_db, "_aux_pool", None)
    monkeypatch.setenv("VERCEL", "1")

    pool = rescueiq_db._get_aux_pool()

    assert isinstance(pool, Pool)
    assert captured["min_size"] == 0
    assert captured["max_size"] == 1
    assert captured["timeout"] == 5
    assert captured["kwargs"]["sslmode"] == "require"
    assert captured["kwargs"]["prepare_threshold"] is None
    assert captured["open_wait"] is False
