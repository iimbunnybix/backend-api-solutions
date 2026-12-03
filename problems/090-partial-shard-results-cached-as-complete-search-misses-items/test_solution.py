import unittest

from solution import (FULL_TTL_SECONDS, PARTIAL_TTL_SECONDS, CompletenessAwareCache,
                      FakeClock, NaiveResponseCache, SearchResponse, Shard,
                      cache_control_header, handle_search)

QUERY = "lamp"
STALL_START, STALL_END = 110, 130     # shard-c times out for 20 seconds
SIMULATED_SECONDS = 600


def make_shards() -> list[Shard]:
    """Four shards; shard-c holds a quarter of the lamps and stalls briefly."""
    return [
        Shard("shard-a", ["desk lamp", "chair"]),
        Shard("shard-b", ["floor lamp"]),
        Shard("shard-c", ["reading lamp"], slow_from=STALL_START, slow_until=STALL_END),
        Shard("shard-d", ["lamp shade", "rug"]),
    ]


ALL_LAMPS = ("desk lamp", "floor lamp", "lamp shade", "reading lamp")


def seconds_served_incomplete_while_healthy(cache_class) -> int:
    """One request per second for 10 minutes; count bad answers after recovery."""
    clock = FakeClock()
    cache = cache_class(clock)
    shards = make_shards()
    bad_seconds = 0
    for _ in range(SIMULATED_SECONDS):
        response = handle_search(cache, shards, QUERY)
        shard_is_healthy = not (STALL_START <= clock.now < STALL_END)
        if shard_is_healthy and response.hits != ALL_LAMPS:
            bad_seconds += 1
        clock.advance(1)
    return bad_seconds


class ReproduceProblem(unittest.TestCase):
    def test_partial_result_is_served_for_50_seconds_after_the_shard_recovers(self):
        self.assertEqual(seconds_served_incomplete_while_healthy(NaiveResponseCache), 50)

    def test_partial_result_is_kept_for_the_full_ttl(self):
        clock = FakeClock()
        clock.now = STALL_START
        cache = NaiveResponseCache(clock)
        handle_search(cache, make_shards(), QUERY)
        self.assertEqual(cache.entries[QUERY].expires_at, STALL_START + FULL_TTL_SECONDS)


class FixCompletenessAwareCache(unittest.TestCase):
    def test_results_heal_as_soon_as_the_shard_recovers(self):
        self.assertEqual(seconds_served_incomplete_while_healthy(CompletenessAwareCache), 0)

    def test_response_names_the_missing_shard(self):
        clock = FakeClock()
        clock.now = STALL_START
        response = handle_search(CompletenessAwareCache(clock), make_shards(), QUERY)
        self.assertTrue(response.partial)
        self.assertEqual(response.missing_shards, ("shard-c",))
        self.assertNotIn("reading lamp", response.hits)

    def test_partial_result_expires_after_the_short_ttl(self):
        clock = FakeClock()
        clock.now = STALL_START
        cache = CompletenessAwareCache(clock)
        handle_search(cache, make_shards(), QUERY)
        self.assertEqual(cache.entries[QUERY].expires_at, STALL_START + PARTIAL_TTL_SECONDS)

    def test_partial_result_never_replaces_a_fresh_complete_one(self):
        clock = FakeClock()
        cache = CompletenessAwareCache(clock)
        complete = SearchResponse(ALL_LAMPS)
        cache.put(QUERY, complete)
        cache.put(QUERY, SearchResponse(ALL_LAMPS[:3], ("shard-c",)))
        self.assertEqual(cache.get(QUERY), complete)

    def test_partial_result_replaces_an_expired_complete_one(self):
        clock = FakeClock()
        cache = CompletenessAwareCache(clock)
        cache.put(QUERY, SearchResponse(ALL_LAMPS))
        clock.advance(FULL_TTL_SECONDS)
        partial = SearchResponse(ALL_LAMPS[:3], ("shard-c",))
        cache.put(QUERY, partial)
        self.assertEqual(cache.get(QUERY), partial)

    def test_complete_result_is_cached_for_the_full_ttl(self):
        clock = FakeClock()
        cache = CompletenessAwareCache(clock)
        handle_search(cache, make_shards(), QUERY)
        self.assertEqual(cache.entries[QUERY].expires_at, FULL_TTL_SECONDS)

    def test_cache_control_header_matches_completeness(self):
        self.assertEqual(cache_control_header(SearchResponse(ALL_LAMPS)), "public, max-age=60")
        partial = SearchResponse(ALL_LAMPS[:3], ("shard-c",))
        self.assertEqual(cache_control_header(partial), "public, max-age=5")


if __name__ == "__main__":
    unittest.main()
