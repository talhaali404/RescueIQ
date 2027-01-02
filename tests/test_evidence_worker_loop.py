from __future__ import annotations

import pytest

from scripts import evidence_worker_loop


def test_worker_positive_int_uses_default(monkeypatch):
    monkeypatch.delenv("RESCUEIQ_TEST_WORKER_VALUE", raising=False)
    assert evidence_worker_loop.positive_int("RESCUEIQ_TEST_WORKER_VALUE", 12, 60) == 12


def test_worker_positive_int_accepts_valid_value(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_TEST_WORKER_VALUE", "25")
    assert evidence_worker_loop.positive_int("RESCUEIQ_TEST_WORKER_VALUE", 12, 60) == 25


@pytest.mark.parametrize("raw", ["0", "-1", "61", "not-a-number"])
def test_worker_positive_int_rejects_invalid_value(monkeypatch, raw):
    monkeypatch.setenv("RESCUEIQ_TEST_WORKER_VALUE", raw)
    with pytest.raises(ValueError):
        evidence_worker_loop.positive_int("RESCUEIQ_TEST_WORKER_VALUE", 12, 60)


def test_worker_positive_int_accepts_zero_when_configured(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_TEST_WORKER_VALUE", "0")
    assert evidence_worker_loop.positive_int(
        "RESCUEIQ_TEST_WORKER_VALUE", 12, 60, minimum=0
    ) == 0


def test_worker_positive_int_rejects_below_configured_minimum(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_TEST_WORKER_VALUE", "-1")
    with pytest.raises(ValueError):
        evidence_worker_loop.positive_int(
            "RESCUEIQ_TEST_WORKER_VALUE", 12, 60, minimum=0
        )
