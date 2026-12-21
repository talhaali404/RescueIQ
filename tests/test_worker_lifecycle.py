"""Lifecycle and recovery behavior for the standalone escalation worker."""
import worker


def test_failed_cycle_does_not_write_success_heartbeat(monkeypatch):
    calls = {"heartbeat": 0}

    def fail_escalations():
        raise OSError("simulated database outage")

    def record_heartbeat():
        calls["heartbeat"] += 1

    monkeypatch.setattr(worker, "process_escalations", fail_escalations)
    monkeypatch.setattr(worker, "record_worker_heartbeat", record_heartbeat)

    try:
        worker.run_worker_cycle()
    except OSError as exc:
        assert str(exc) == "simulated database outage"
    else:
        raise AssertionError("worker cycle should propagate the failed escalation pass")

    assert calls["heartbeat"] == 0


def test_worker_cycle_recovers_after_transient_failure(monkeypatch):
    attempts = {"count": 0}
    heartbeats = {"count": 0}

    def process_then_recover():
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise OSError("temporary database outage")

    def record_heartbeat():
        heartbeats["count"] += 1

    monkeypatch.setattr(worker, "process_escalations", process_then_recover)
    monkeypatch.setattr(worker, "record_worker_heartbeat", record_heartbeat)

    for expected in (1, 2):
        try:
            worker.run_worker_cycle()
        except OSError:
            assert expected == 1
        else:
            assert expected == 2

    assert attempts["count"] == 2
    assert heartbeats["count"] == 1


def test_failure_backoff_doubles_and_caps():
    assert worker.next_failure_backoff(5) == 10
    assert worker.next_failure_backoff(30) == 60
    assert worker.next_failure_backoff(60) == 60
    assert worker.next_failure_backoff(0) == 2


def test_successful_cycle_records_heartbeat_after_processing(monkeypatch):
    order = []
    monkeypatch.setattr(worker, "process_escalations", lambda: order.append("process"))
    monkeypatch.setattr(worker, "record_worker_heartbeat", lambda: order.append("heartbeat"))

    worker.run_worker_cycle()

    assert order == ["process", "heartbeat"]
