"""Some API keys stayed rate limited forever after a worker crashed mid-request.

The fixed-window limiter counted requests with two separate store calls:
``INCR key`` and then, for the first request of a window, ``EXPIRE key 60``.
When a worker was killed (deploy, OOM) or lost its connection between those two
calls, the counter existed with no expiry. It never reset, so once it passed the
limit that API key got 429 on every request until someone deleted the key by hand.

The fix makes "increment and make sure it expires" one atomic operation (in Redis:
a Lua script or MULTI/EXEC), and repairs any key that is found without a TTL.
"""
from __future__ import annotations

from dataclasses import dataclass, field

REQUESTS_PER_WINDOW = 100
WINDOW_SECONDS = 60


class WorkerCrashed(RuntimeError):
    """Simulates the process dying or the connection dropping mid-request."""


@dataclass
class FakeClock:
    now: float = 0.0


@dataclass
class FakeStore:
    """A tiny Redis-like key/value store with per-key expiry."""

    clock: FakeClock
    values: dict[str, int] = field(default_factory=dict)
    expires_at: dict[str, float] = field(default_factory=dict)

    def _drop_if_expired(self, key: str) -> None:
        deadline = self.expires_at.get(key)
        if deadline is not None and self.clock.now >= deadline:
            self.values.pop(key, None)
            self.expires_at.pop(key, None)

    def incr(self, key: str) -> int:
        self._drop_if_expired(key)
        self.values[key] = self.values.get(key, 0) + 1
        return self.values[key]

    def expire(self, key: str, seconds: int) -> None:
        if key in self.values:
            self.expires_at[key] = self.clock.now + seconds

    def has_ttl(self, key: str) -> bool:
        return key in self.expires_at

    def incr_with_ttl(self, key: str, seconds: int) -> int:
        """INCR and set a TTL if the key has none, as one atomic step.

        In Redis this is a short Lua script; nothing can run, and no crash
        can land, between the two halves.
        """
        count = self.incr(key)
        if not self.has_ttl(key):
            self.expire(key, seconds)
        return count


def window_key(api_key: str) -> str:
    return f"ratelimit:{api_key}"


def naive_allow(store: FakeStore, api_key: str, crash_before_expire: bool = False) -> bool:
    """Original limiter: INCR, then EXPIRE only on the window's first request."""
    key = window_key(api_key)
    count = store.incr(key)
    if count == 1:
        if crash_before_expire:
            # The worker dies here: the counter exists but will never expire.
            raise WorkerCrashed("killed between INCR and EXPIRE")
        store.expire(key, WINDOW_SECONDS)
    return count <= REQUESTS_PER_WINDOW


def allow(store: FakeStore, api_key: str) -> bool:
    """Fixed limiter: one atomic increment that always leaves a TTL behind."""
    count = store.incr_with_ttl(window_key(api_key), WINDOW_SECONDS)
    return count <= REQUESTS_PER_WINDOW


def repair_keys_without_ttl(store: FakeStore, prefix: str = "ratelimit:") -> list[str]:
    """One-off cleanup for keys stranded by the old code: give them a TTL again."""
    repaired = []
    for key in list(store.values):
        if key.startswith(prefix) and not store.has_ttl(key):
            store.expire(key, WINDOW_SECONDS)
            repaired.append(key)
    return repaired
