"""TTL cache for live provider calls: hit, expiry, and mock-mode bypass."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services import provider_cache  # noqa: E402
from app.services.provider_cache import (  # noqa: E402
    cached_cost_usage,
    cached_traffic_logs,
    clear_provider_cache,
)


class _CountingProvider:
    """Provider double that counts how often each collector is invoked."""

    def __init__(self) -> None:
        self.cost_calls = 0
        self.traffic_calls = 0

    def get_cost_usage(self, days: int = 30) -> list[dict]:
        self.cost_calls += 1
        return [{"date": "2026-11-21", "cost_usd": float(self.cost_calls)}]

    def get_traffic_logs(self) -> list[dict]:
        self.traffic_calls += 1
        return [{"log_id": f"tr-{self.traffic_calls}"}]


@pytest.fixture(autouse=True)
def _clean_cache() -> None:
    clear_provider_cache()


def test_live_mode_cache_hit_calls_provider_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATA_SOURCE", "aws")
    provider = _CountingProvider()

    first = cached_cost_usage(provider, days=30)
    second = cached_cost_usage(provider, days=30)

    assert provider.cost_calls == 1
    assert first is second


def test_live_mode_cache_is_keyed_by_days(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_SOURCE", "aws")
    provider = _CountingProvider()

    cached_cost_usage(provider, days=30)
    cached_cost_usage(provider, days=1)

    assert provider.cost_calls == 2


def test_live_mode_cache_expiry_refetches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_SOURCE", "aws")
    monkeypatch.setattr(provider_cache, "TTL_SECONDS", 0.0)
    provider = _CountingProvider()

    cached_cost_usage(provider, days=30)
    cached_cost_usage(provider, days=30)

    assert provider.cost_calls == 2


def test_live_mode_traffic_logs_are_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_SOURCE", "aws")
    provider = _CountingProvider()

    cached_traffic_logs(provider)
    cached_traffic_logs(provider)

    assert provider.traffic_calls == 1


def test_mock_mode_never_caches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_SOURCE", "mock")
    provider = _CountingProvider()

    cached_cost_usage(provider, days=30)
    cached_cost_usage(provider, days=30)
    cached_traffic_logs(provider)
    cached_traffic_logs(provider)

    assert provider.cost_calls == 2
    assert provider.traffic_calls == 2
