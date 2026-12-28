"""Stop one upstream timeout from being served to every caller for a whole minute.

The exchange-rate endpoint cached the rate provider's answer for 60 seconds.
The cache stored whatever the loader produced, and when the provider timed out
once, the *exception* was cached like a result: every request for the next
minute failed instantly, although the provider recovered a second later.

The fix treats failures differently from results: an error is remembered only
for a short back-off window (so a struggling provider is not hammered), and if
an older good value exists it is served as "stale" instead of failing.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

RESULT_TTL_SECONDS = 60.0
# Long enough to stop a retry stampede on a failing provider, short enough
# that a recovered provider is used again almost at once.
ERROR_BACKOFF_SECONDS = 2.0
# How old a good value may be and still be shown when the provider is down.
MAX_STALE_SECONDS = 600.0


class UpstreamError(Exception):
    """The rate provider failed (timeout, 5xx, ...)."""


@dataclass
class CacheEntry:
    stored_at: float
    value: float | None = None
    error: Exception | None = None


class NaiveCache:
    """Original cache: stores the loader's outcome, success or failure, for 60 s."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._entries: dict[str, CacheEntry] = {}

    def get(self, key: str, loader: Callable[[], float]) -> float:
        """Return the cached outcome or load a new one."""
        now = self._clock()
        entry = self._entries.get(key)
        if entry is None or now - entry.stored_at >= RESULT_TTL_SECONDS:
            try:
                entry = CacheEntry(stored_at=now, value=loader())
            except UpstreamError as error:
                # The bug: the failure is cached with the same TTL as a result.
                entry = CacheEntry(stored_at=now, error=error)
            self._entries[key] = entry
        if entry.error is not None:
            raise entry.error
        return entry.value


class ResilientCache:
    """Caches results for 60 s, errors for 2 s, and falls back to stale values."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._last_good: dict[str, CacheEntry] = {}
        self._last_error: dict[str, CacheEntry] = {}

    def get(self, key: str, loader: Callable[[], float]) -> float:
        """Return a fresh value, a stale value during an outage, or raise."""
        now = self._clock()
        good = self._last_good.get(key)
        if good is not None and now - good.stored_at < RESULT_TTL_SECONDS:
            return good.value
        if self._in_error_backoff(key, now):
            return self._stale_or_raise(key, now)
        try:
            value = loader()
        except UpstreamError as error:
            self._last_error[key] = CacheEntry(stored_at=now, error=error)
            return self._stale_or_raise(key, now)
        self._last_good[key] = CacheEntry(stored_at=now, value=value)
        self._last_error.pop(key, None)
        return value

    def _in_error_backoff(self, key: str, now: float) -> bool:
        """True if the provider failed for this key moments ago."""
        failure = self._last_error.get(key)
        return failure is not None and now - failure.stored_at < ERROR_BACKOFF_SECONDS

    def _stale_or_raise(self, key: str, now: float) -> float:
        """Serve the last good value if it is not too old, else re-raise the failure."""
        good = self._last_good.get(key)
        if good is not None and now - good.stored_at < MAX_STALE_SECONDS:
            # A rate from a few minutes ago beats an error page at checkout.
            return good.value
        raise self._last_error[key].error
