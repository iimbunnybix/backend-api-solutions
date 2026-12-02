"""Cache-aside lookups that treat a cached 0, "" or [] as a cache miss.

The product API caches stock counts with ``cached = cache.get(key); if cached:
return cached``. A sold-out product has a stock count of 0, which is falsy in
Python, so every page view of a sold-out item skipped the cache and queried
the database again, even though the 0 had been cached a second earlier.
The same happened for empty review lists and empty descriptions.

The fix compares against a dedicated "not found" sentinel object instead of
truthiness, so any stored value, including 0, "", [] and False, is a hit.
"""
from __future__ import annotations

from typing import Any, Callable, Dict

# A unique object that can never be a real cached value. ``None`` is not used
# because a loader may legitimately return None and want it cached too.
MISSING = object()

Loader = Callable[[str], Any]


class InMemoryCache:
    """A tiny cache with a ``get(key, default)`` API like most cache clients."""

    def __init__(self) -> None:
        self._entries: Dict[str, Any] = {}

    def get(self, key: str, default: Any = None) -> Any:
        return self._entries.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._entries[key] = value


class CountingDatabase:
    """Fake database that records how many queries it served."""

    def __init__(self, rows: Dict[str, Any]) -> None:
        self._rows = rows
        self.query_count = 0

    def load(self, key: str) -> Any:
        """Return the stored value for ``key`` (None if absent) and count it."""
        self.query_count += 1
        return self._rows.get(key)


def naive_cached_get(cache: InMemoryCache, key: str, loader: Loader) -> Any:
    """Original version: a falsy cached value is mistaken for a miss."""
    cached = cache.get(key)
    if cached:
        return cached
    value = loader(key)
    cache.set(key, value)
    return value


def cached_get(cache: InMemoryCache, key: str, loader: Loader) -> Any:
    """Fixed version: only the MISSING sentinel means "not in the cache".

    Asking the cache for MISSING as the default lets us tell "the key is
    absent" apart from "the key holds 0 / '' / [] / None".
    """
    cached = cache.get(key, MISSING)
    if cached is not MISSING:
        return cached
    value = loader(key)
    cache.set(key, value)
    return value
