"""Warm-restart cache snapshot that stored monotonic-clock expiry times.

A pricing API keeps a local cache and writes it to disk on shutdown, so a
restarted process starts warm instead of hammering the database. Each entry's
expiry was stored as a ``time.monotonic()`` reading. A monotonic clock only
means something inside one boot of one machine (on Linux it counts from boot),
so after a reboot the saved readings were far in the future: 5-minute entries
lived for days, and customers saw old prices.

The fix keeps monotonic time for expiry checks inside a running process (it
never jumps), but writes the snapshot as wall-clock expiry times, which do mean
the same thing after a reboot or on another host. On load, each entry's
remaining lifetime is recomputed and clamped to the cache's TTL, so even a
wrong wall clock cannot keep an entry alive longer than one TTL.
"""
from __future__ import annotations

from dataclasses import dataclass

PRICE_TTL_SECONDS = 300.0


class HostClock:
    """Fake host clocks: wall time (shared by all hosts) and monotonic time.

    ``monotonic`` starts at the host's uptime, like ``time.monotonic()`` on
    Linux, which counts seconds since boot.
    """

    def __init__(self, wall_now: float, uptime_seconds: float):
        self.wall_now = wall_now
        self.monotonic_now = uptime_seconds

    def wall(self) -> float:
        return self.wall_now

    def monotonic(self) -> float:
        return self.monotonic_now

    def advance(self, seconds: float) -> None:
        """Both clocks move forward together while the host is running."""
        self.wall_now += seconds
        self.monotonic_now += seconds


@dataclass
class Entry:
    value: object
    expires_at_monotonic: float


class LocalCache:
    """In-process TTL cache. Expiry uses the monotonic clock (never jumps)."""

    def __init__(self, clock: HostClock, ttl_seconds: float = PRICE_TTL_SECONDS):
        self.clock = clock
        self.ttl_seconds = ttl_seconds
        self.entries: dict[str, Entry] = {}

    def set(self, key: str, value: object) -> None:
        """Store a value that expires ``ttl_seconds`` from now."""
        expires = self.clock.monotonic() + self.ttl_seconds
        self.entries[key] = Entry(value, expires)

    def get(self, key: str) -> object | None:
        """Return the value, or None if missing or expired."""
        entry = self.entries.get(key)
        if entry is None:
            return None
        if self.clock.monotonic() >= entry.expires_at_monotonic:
            del self.entries[key]
            return None
        return entry.value

    def remaining_seconds(self, key: str) -> float:
        """Seconds until ``key`` expires (0 if missing or expired)."""
        entry = self.entries.get(key)
        if entry is None:
            return 0.0
        return max(0.0, entry.expires_at_monotonic - self.clock.monotonic())


# --- Original snapshot format: raw monotonic readings -----------------------

def naive_save_snapshot(cache: LocalCache) -> dict:
    """Original: dump the monotonic expiry readings as they are."""
    snapshot = {}
    for key, entry in cache.entries.items():
        snapshot[key] = {"value": entry.value, "expires_at": entry.expires_at_monotonic}
    return snapshot


def naive_load_snapshot(snapshot: dict, clock: HostClock) -> LocalCache:
    """Original: trust the saved readings on the new process's clock."""
    cache = LocalCache(clock)
    for key, saved in snapshot.items():
        cache.entries[key] = Entry(saved["value"], saved["expires_at"])
    return cache


# --- Fixed snapshot format: wall-clock expiry, clamped on load -------------

def save_snapshot(cache: LocalCache) -> dict:
    """Write expiry as wall-clock time, which survives reboots and host moves."""
    snapshot = {}
    wall_now = cache.clock.wall()
    for key in list(cache.entries):
        remaining = cache.remaining_seconds(key)
        # Expired entries are not worth saving.
        if remaining <= 0:
            continue
        snapshot[key] = {
            "value": cache.entries[key].value,
            "expires_at_wall": wall_now + remaining,
        }
    return snapshot


def load_snapshot(snapshot: dict, clock: HostClock,
                  ttl_seconds: float = PRICE_TTL_SECONDS) -> LocalCache:
    """Rebuild a cache, converting wall expiry back to this process's clock."""
    cache = LocalCache(clock, ttl_seconds)
    for key, saved in snapshot.items():
        remaining = remaining_lifetime(saved, clock.wall(), ttl_seconds)
        if remaining <= 0:
            continue
        cache.entries[key] = Entry(saved["value"], clock.monotonic() + remaining)
    return cache


def remaining_lifetime(saved: dict, wall_now: float, ttl_seconds: float) -> float:
    """How long a saved entry may still live, never more than one TTL.

    The clamp protects against a wall clock that was wrong when the snapshot
    was written (or is wrong now): an entry can never outlive its TTL.
    """
    remaining = saved.get("expires_at_wall", 0.0) - wall_now
    return min(max(remaining, 0.0), ttl_seconds)
