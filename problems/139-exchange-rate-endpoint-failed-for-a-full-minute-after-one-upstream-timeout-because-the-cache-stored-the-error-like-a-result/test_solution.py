import unittest

from solution import (
    ERROR_BACKOFF_SECONDS,
    MAX_STALE_SECONDS,
    NaiveCache,
    ResilientCache,
    UpstreamError,
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class FakeProvider:
    """Rate provider that fails during the listed seconds; counts calls."""

    def __init__(self, clock: FakeClock, failing_seconds: set[int]) -> None:
        self.clock = clock
        self.failing_seconds = failing_seconds
        self.calls = 0

    def load_usd_inr(self) -> float:
        self.calls += 1
        if int(self.clock.now) in self.failing_seconds:
            raise UpstreamError("timeout")
        return 83.2


def count_failures(cache, clock: FakeClock, provider: FakeProvider, start: int, seconds: int) -> int:
    """Send one request per second and count how many raised."""
    failures = 0
    for second in range(start, start + seconds):
        clock.now = float(second)
        try:
            cache.get("USD-INR", provider.load_usd_inr)
        except UpstreamError:
            failures += 1
    return failures


class ReproduceProblem(unittest.TestCase):
    def test_one_timeout_makes_every_request_fail_for_a_minute(self):
        clock = FakeClock()
        provider = FakeProvider(clock, failing_seconds={0})
        failures = count_failures(NaiveCache(clock), clock, provider, start=0, seconds=60)
        self.assertEqual(failures, 60)
        self.assertEqual(provider.calls, 1)


class FixWithoutStaleValue(unittest.TestCase):
    def test_failure_is_remembered_only_for_the_backoff_window(self):
        clock = FakeClock()
        provider = FakeProvider(clock, failing_seconds={0})
        failures = count_failures(ResilientCache(clock), clock, provider, start=0, seconds=60)
        self.assertEqual(failures, int(ERROR_BACKOFF_SECONDS))

    def test_failing_provider_is_not_called_on_every_request(self):
        clock = FakeClock()
        provider = FakeProvider(clock, failing_seconds=set(range(10)))
        count_failures(ResilientCache(clock), clock, provider, start=0, seconds=10)
        self.assertEqual(provider.calls, 5)


class FixWithStaleValue(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()
        self.provider = FakeProvider(self.clock, failing_seconds=set(range(60, 70)))
        self.cache = ResilientCache(self.clock)
        self.cache.get("USD-INR", self.provider.load_usd_inr)  # good value at t=0

    def test_outage_is_hidden_by_the_last_good_value(self):
        failures = count_failures(self.cache, self.clock, self.provider, start=60, seconds=10)
        self.assertEqual(failures, 0)

    def test_value_older_than_the_stale_limit_is_not_served(self):
        self.clock.now = MAX_STALE_SECONDS
        self.provider.failing_seconds = {int(MAX_STALE_SECONDS)}
        with self.assertRaises(UpstreamError):
            self.cache.get("USD-INR", self.provider.load_usd_inr)

    def test_fresh_value_is_used_again_once_the_provider_recovers(self):
        count_failures(self.cache, self.clock, self.provider, start=60, seconds=11)
        calls_before = self.provider.calls
        self.clock.now = 75.0
        self.assertEqual(self.cache.get("USD-INR", self.provider.load_usd_inr), 83.2)
        self.assertEqual(self.provider.calls, calls_before)


if __name__ == "__main__":
    unittest.main()
