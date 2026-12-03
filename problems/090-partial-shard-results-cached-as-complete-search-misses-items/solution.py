"""A response cache that stored partial search results for the full TTL.

The search API fans out to four index shards and, so one slow shard cannot
hang the page, returns whatever arrived before the per-shard timeout. A
response cache in front of it kept every 200 response for 60 seconds. When
one shard stalled for 20 seconds, the popular queries that refreshed during
the stall were cached without a quarter of their results and kept being
served that way for most of a minute after the shard had recovered.

The fix makes the response say it is incomplete (``partial`` plus the
missing shards) and lets the cache keep a partial response only for a few
seconds, never replacing a complete entry that is still fresh.
"""
from __future__ import annotations

from dataclasses import dataclass, field

FULL_TTL_SECONDS = 60
# Long enough to absorb a burst of identical queries during an outage,
# short enough that results heal soon after the shard recovers.
PARTIAL_TTL_SECONDS = 5


class FakeClock:
    """Manually advanced time, so tests are deterministic."""

    def __init__(self) -> None:
        self.now = 0

    def advance(self, seconds: int) -> None:
        self.now += seconds


@dataclass
class Shard:
    """One index shard; it times out while ``slow_from <= now < slow_until``."""

    name: str
    products: list[str]
    slow_from: int = -1
    slow_until: int = -1

    def answers_in_time(self, now: int) -> bool:
        return not (self.slow_from <= now < self.slow_until)

    def search(self, query: str) -> list[str]:
        return [product for product in self.products if query in product]


@dataclass(frozen=True)
class SearchResponse:
    """What the API returns: hits plus an explicit completeness flag."""

    hits: tuple[str, ...]
    missing_shards: tuple[str, ...] = ()

    @property
    def partial(self) -> bool:
        return bool(self.missing_shards)


def fan_out_search(shards: list[Shard], query: str, now: int) -> SearchResponse:
    """Query every shard; a shard that misses its timeout is recorded, not awaited."""
    hits: list[str] = []
    missing: list[str] = []
    for shard in shards:
        if shard.answers_in_time(now):
            hits.extend(shard.search(query))
        else:
            missing.append(shard.name)
    return SearchResponse(tuple(sorted(hits)), tuple(missing))


@dataclass
class CacheEntry:
    response: SearchResponse
    expires_at: int


@dataclass
class NaiveResponseCache:
    """Original cache: every 200 response is kept for the full TTL."""

    clock: FakeClock
    entries: dict[str, CacheEntry] = field(default_factory=dict)

    def get(self, query: str) -> SearchResponse | None:
        entry = self.entries.get(query)
        if entry is None or entry.expires_at <= self.clock.now:
            return None
        return entry.response

    def put(self, query: str, response: SearchResponse) -> None:
        self.entries[query] = CacheEntry(response, self.clock.now + FULL_TTL_SECONDS)


@dataclass
class CompletenessAwareCache(NaiveResponseCache):
    """Fixed cache: partial responses get a short TTL and never evict complete ones."""

    def put(self, query: str, response: SearchResponse) -> None:
        if not response.partial:
            self.entries[query] = CacheEntry(response, self.clock.now + FULL_TTL_SECONDS)
            return
        # A complete answer that is still fresh is better than a partial one.
        current = self.get(query)
        if current is not None and not current.partial:
            return
        self.entries[query] = CacheEntry(response, self.clock.now + PARTIAL_TTL_SECONDS)


def cache_control_header(response: SearchResponse) -> str:
    """Tell browsers and CDNs the same thing the server-side cache does."""
    if response.partial:
        return f"public, max-age={PARTIAL_TTL_SECONDS}"
    return f"public, max-age={FULL_TTL_SECONDS}"


def handle_search(cache: NaiveResponseCache, shards: list[Shard], query: str) -> SearchResponse:
    """Serve from cache, or fan out and cache the result."""
    cached = cache.get(query)
    if cached is not None:
        return cached
    response = fan_out_search(shards, query, cache.clock.now)
    cache.put(query, response)
    return response
