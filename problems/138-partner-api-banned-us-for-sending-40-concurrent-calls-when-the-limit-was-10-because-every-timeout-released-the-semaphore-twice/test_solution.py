import threading
import unittest

from solution import (CARRIER_MAX_CONCURRENT_CALLS, CarrierClient, CarrierTimeout,
                      call_ignoring_timeouts, get_rate, naive_get_rate, new_limiter,
                      permits_available)

TIMEOUT_BURST = 30


def run_burst(fetch_with_limiter, limiter, timeouts: int) -> None:
    """A carrier incident: ``timeouts`` lookups time out, then one succeeds."""
    client = CarrierClient(timeouts_before_success=timeouts)
    for index in range(timeouts + 1):
        call_ignoring_timeouts(lambda: fetch_with_limiter(limiter, client, f"P{index}"))


class ReproduceProblem(unittest.TestCase):
    def test_each_timeout_adds_one_permit(self):
        limiter = threading.Semaphore(CARRIER_MAX_CONCURRENT_CALLS)
        run_burst(naive_get_rate, limiter, timeouts=1)
        self.assertEqual(permits_available(limiter), CARRIER_MAX_CONCURRENT_CALLS + 1)

    def test_limit_of_ten_allows_forty_calls_after_a_timeout_burst(self):
        limiter = threading.Semaphore(CARRIER_MAX_CONCURRENT_CALLS)
        run_burst(naive_get_rate, limiter, timeouts=TIMEOUT_BURST)
        self.assertEqual(permits_available(limiter), 40)


class FixReleaseExactlyOnce(unittest.TestCase):
    def test_limit_stays_ten_after_a_timeout_burst(self):
        limiter = new_limiter()
        run_burst(get_rate, limiter, timeouts=TIMEOUT_BURST)
        self.assertEqual(permits_available(limiter), CARRIER_MAX_CONCURRENT_CALLS)

    def test_successful_call_returns_the_rate_and_frees_its_permit(self):
        limiter = new_limiter()
        self.assertEqual(get_rate(limiter, CarrierClient(), "P1"), 7.5)
        self.assertEqual(permits_available(limiter), CARRIER_MAX_CONCURRENT_CALLS)

    def test_timeout_still_reaches_the_caller(self):
        with self.assertRaises(CarrierTimeout):
            get_rate(new_limiter(), CarrierClient(timeouts_before_success=1), "P1")

    def test_unexpected_error_also_frees_the_permit(self):
        class BrokenClient:
            def get_rate(self, parcel_id: str) -> float:
                raise KeyError(parcel_id)
        limiter = new_limiter()
        with self.assertRaises(KeyError):
            get_rate(limiter, BrokenClient(), "P1")
        self.assertEqual(permits_available(limiter), CARRIER_MAX_CONCURRENT_CALLS)

    def test_bounded_limiter_exposes_a_double_release(self):
        limiter = new_limiter()
        with self.assertRaises(ValueError):
            run_burst(naive_get_rate, limiter, timeouts=1)

    def test_eleventh_concurrent_call_cannot_start(self):
        limiter = new_limiter()
        for _ in range(CARRIER_MAX_CONCURRENT_CALLS):
            self.assertTrue(limiter.acquire(blocking=False))
        self.assertFalse(limiter.acquire(blocking=False))


if __name__ == "__main__":
    unittest.main()
