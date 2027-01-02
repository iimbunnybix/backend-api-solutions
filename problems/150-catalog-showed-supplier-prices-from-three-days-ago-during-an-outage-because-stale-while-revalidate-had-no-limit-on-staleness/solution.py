"""Bound how long a stale-while-revalidate cache may serve old data.

The catalog cached supplier prices: once a price expired, the cache returned
the old price at once and refreshed it in the background. When the supplier
API went down, every background refresh failed, the failures were only logged,
and the cache kept serving the last good price for days as if it were current.

The fix serves a stale value only for a limited window after it expires; past
that window the cache raises instead. Every served value carries its age, and
failed refreshes are counted per key so monitoring can alert on them.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

FRESH_FOR_SECONDS = 300.0
# How long after expiry a stale price may still be shown while refreshes fail.
# Longer outages are better shown as "price unavailable" than as a wrong price.
MAX_STALE_SECONDS = 1800.0


class UpstreamError(Exception):
    """The supplier price API failed (timeout, 5xx, ...)."""


class StaleValueTooOld(Exception):
    """The only value available is older than the staleness limit allows."""

    def __init__(self, key: str, age_seconds: float) -> None:
        super().__init__(f"{key}: last good value is {age_seconds:.0f} s old, refusing to serve it")
        self.key = key
        self.age_seconds = age_seconds


class FakeClock:
    """A clock the tests move by hand."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@dataclass
class CachedValue:
    value: float
    fetched_at: float


@dataclass
class ServedValue:
    value: float
    age_seconds: float
    is_stale: bool


# --- the original, buggy version ---------------------------------------------
class NaiveStaleWhileRevalidateCache:
    """Original cache: after expiry it serves the old value for ever and only logs refresh failures."""

    def __init__(self, fetch: Callable[[str], float], clock: Callable[[], float]) -> None:
        self._fetch = fetch
        self._clock = clock
        self._entries: dict[str, CachedValue] = {}
        self._pending: set[str] = set()
        self.log: list[str] = []

    def get(self, key: str) -> float:
        """Return the cached value, scheduling a background refresh if it has expired."""
        entry = self._entries.get(key)
        if entry is None:
            entry = CachedValue(self._fetch(key), self._clock())
            self._entries[key] = entry
        elif self._clock() - entry.fetched_at >= FRESH_FOR_SECONDS:
            self._pending.add(key)
        # The bug: no upper bound on how old the returned value may be.
        return entry.value

    def run_background_refreshes(self) -> None:
        """Run the scheduled refreshes, as the background worker would."""
        for key in sorted(self._pending):
            try:
                self._entries[key] = CachedValue(self._fetch(key), self._clock())
            except UpstreamError as error:
                # Nobody reads this log line; the old value simply stays.
                self.log.append(f"refresh of {key} failed: {error}")
        self._pending.clear()


# --- the fix -------------------------------------------------------------------
class BoundedStaleCache:
    """Serves stale values for at most ``max_stale_seconds`` after expiry, then raises."""

    def __init__(self, fetch: Callable[[str], float], clock: Callable[[], float],
                 fresh_for_seconds: float = FRESH_FOR_SECONDS,
                 max_stale_seconds: float = MAX_STALE_SECONDS) -> None:
        self._fetch = fetch
        self._clock = clock
        self._fresh_for = fresh_for_seconds
        self._max_stale = max_stale_seconds
        self._entries: dict[str, CachedValue] = {}
        self._pending: set[str] = set()
        self.failed_refreshes: dict[str, int] = {}

    def get(self, key: str) -> ServedValue:
        """Return the value with its age; raise if it is too old to be trusted."""
        entry = self._entries.get(key)
        if entry is None:
            entry = self._fetch_and_store(key)
        age = self._clock() - entry.fetched_at
        if age < self._fresh_for:
            return ServedValue(entry.value, age, is_stale=False)
        self._pending.add(key)
        # Counted from expiry, so the limit means "this long past its TTL".
        if age - self._fresh_for > self._max_stale:
            raise StaleValueTooOld(key, age)
        return ServedValue(entry.value, age, is_stale=True)

    def run_background_refreshes(self) -> None:
        """Run the scheduled refreshes and count every failure per key."""
        for key in sorted(self._pending):
            try:
                self._fetch_and_store(key)
            except UpstreamError:
                self.failed_refreshes[key] = self.failed_refreshes.get(key, 0) + 1
        self._pending.clear()

    def _fetch_and_store(self, key: str) -> CachedValue:
        """Fetch a new value, store it and reset the key's failure count."""
        entry = CachedValue(self._fetch(key), self._clock())
        self._entries[key] = entry
        self.failed_refreshes.pop(key, None)
        return entry
