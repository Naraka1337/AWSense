"""In-process TTL cache for live provider calls.

Cost Explorer bills per API request, and the overview/traffic endpoints call
``get_cost_usage()`` on every request. In live mode (``DATA_SOURCE=aws``) that
means real billed calls on every page load, so results are cached in-process
for about five minutes per (method, arguments) key.

Mock mode never caches: local sample data costs nothing and tests rely on
fresh provider results.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, TypeVar

from app.core.data_source import is_live_data_source

TTL_SECONDS = 300.0

_cache: dict[str, tuple[float, Any]] = {}

T = TypeVar("T")


def _cached(key: str, fetch: Callable[[], T]) -> T:
    """Return the cached value for ``key`` when live and fresh, else fetch."""
    if not is_live_data_source():
        return fetch()
    now = time.monotonic()
    entry = _cache.get(key)
    if entry is not None and now - entry[0] < TTL_SECONDS:
        return entry[1]
    value = fetch()
    _cache[key] = (now, value)
    return value


def cached_cost_usage(provider: Any, days: int = 30) -> list[dict[str, Any]]:
    """``provider.get_cost_usage(days=days)`` behind the live-mode TTL cache."""
    return _cached(
        f"cost_usage:{days}",
        lambda: provider.get_cost_usage(days=days),
    )


def cached_traffic_logs(provider: Any) -> list[dict[str, Any]]:
    """``provider.get_traffic_logs()`` behind the live-mode TTL cache."""
    return _cached("traffic_logs", provider.get_traffic_logs)


def clear_provider_cache() -> None:
    """Drop all cached entries (used by tests)."""
    _cache.clear()
