import unittest

from solution import (REQUESTS_PER_WINDOW, WINDOW_SECONDS, FakeClock, FakeStore, WorkerCrashed,
                      allow, naive_allow, repair_keys_without_ttl, window_key)


def new_store() -> FakeStore:
    return FakeStore(FakeClock())


def send_requests(store: FakeStore, count: int, limiter=allow) -> list[bool]:
    return [limiter(store, "partner-key") for _ in range(count)]


def strand_counter(store: FakeStore) -> None:
    """Reproduce the crash: the first request of a window dies before EXPIRE."""
    try:
        naive_allow(store, "partner-key", crash_before_expire=True)
    except WorkerCrashed:
        pass


class ReproduceProblem(unittest.TestCase):
    def test_naive_limiter_resets_after_the_window_when_nothing_crashes(self):
        store = new_store()
        send_requests(store, REQUESTS_PER_WINDOW + 1, naive_allow)
        store.clock.now += WINDOW_SECONDS
        self.assertTrue(naive_allow(store, "partner-key"))

    def test_crash_between_incr_and_expire_leaves_a_counter_without_ttl(self):
        store = new_store()
        strand_counter(store)
        self.assertFalse(store.has_ttl(window_key("partner-key")))

    def test_stranded_counter_blocks_the_key_forever(self):
        store = new_store()
        strand_counter(store)
        send_requests(store, REQUESTS_PER_WINDOW, naive_allow)
        store.clock.now += 30 * 24 * 3600  # a month later
        self.assertFalse(naive_allow(store, "partner-key"))


class FixAtomicIncrementWithTtl(unittest.TestCase):
    def test_limit_is_enforced_within_a_window(self):
        results = send_requests(new_store(), REQUESTS_PER_WINDOW + 1)
        self.assertEqual(results.count(True), REQUESTS_PER_WINDOW)
        self.assertFalse(results[-1])

    def test_counter_resets_when_the_window_ends(self):
        store = new_store()
        send_requests(store, REQUESTS_PER_WINDOW + 1)
        store.clock.now += WINDOW_SECONDS
        self.assertTrue(allow(store, "partner-key"))

    def test_every_counter_has_a_ttl_after_the_first_request(self):
        store = new_store()
        allow(store, "partner-key")
        self.assertTrue(store.has_ttl(window_key("partner-key")))

    def test_counter_stranded_by_old_code_heals_on_next_request(self):
        store = new_store()
        strand_counter(store)
        allow(store, "partner-key")
        store.clock.now += WINDOW_SECONDS
        self.assertTrue(allow(store, "partner-key"))

    def test_later_requests_do_not_extend_the_window(self):
        store = new_store()
        allow(store, "partner-key")
        store.clock.now = WINDOW_SECONDS - 1
        allow(store, "partner-key")
        self.assertEqual(store.expires_at[window_key("partner-key")], WINDOW_SECONDS)

    def test_keys_are_limited_independently(self):
        store = new_store()
        send_requests(store, REQUESTS_PER_WINDOW + 1)
        self.assertTrue(allow(store, "other-key"))


class FixRepairStrandedKeys(unittest.TestCase):
    def test_repair_gives_stranded_keys_a_ttl(self):
        store = new_store()
        strand_counter(store)
        self.assertEqual(repair_keys_without_ttl(store), [window_key("partner-key")])
        store.clock.now += WINDOW_SECONDS
        self.assertTrue(allow(store, "partner-key"))

    def test_repair_ignores_healthy_and_unrelated_keys(self):
        store = new_store()
        allow(store, "partner-key")
        store.incr("session:123")
        self.assertEqual(repair_keys_without_ttl(store), [])


if __name__ == "__main__":
    unittest.main()
