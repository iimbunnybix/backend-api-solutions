import unittest

from solution import (REQUEST_LIMIT, WINDOW_SECONDS, NaiveSlidingLogLimiter, SlidingLogLimiter,
                      aggressive_retry_client)

BURST = 150
HALF_SECOND = 0.5
ONE_HOUR = 3600.0


def fill_window(limiter, now: float = 0.0) -> None:
    """Use up the whole allowance for the partner key at one instant."""
    for _ in range(REQUEST_LIMIT):
        limiter.allow("partner", now)


class ReproduceProblem(unittest.TestCase):
    def test_client_retrying_every_half_second_is_locked_out_for_the_whole_hour(self):
        result = aggressive_retry_client(NaiveSlidingLogLimiter(), BURST, HALF_SECOND, ONE_HOUR)
        self.assertIsNone(result.first_success_after_burst)
        self.assertEqual(result.admitted, REQUEST_LIMIT)

    def test_rejected_attempt_takes_room_in_the_window(self):
        limiter = NaiveSlidingLogLimiter()
        fill_window(limiter)
        limiter.allow("partner", 30.0)
        # The admitted burst has expired, but the rejected attempt at 30 s still counts.
        self.assertEqual(len(limiter.logs["partner"]), REQUEST_LIMIT + 1)


class FixLogOnlyAdmittedRequests(unittest.TestCase):
    def test_same_client_gets_its_full_allowance_every_minute(self):
        result = aggressive_retry_client(SlidingLogLimiter(), BURST, HALF_SECOND, ONE_HOUR)
        self.assertEqual(result.first_success_after_burst, WINDOW_SECONDS)
        self.assertEqual(result.admitted, 6001)

    def test_request_over_the_limit_is_rejected(self):
        limiter = SlidingLogLimiter()
        fill_window(limiter)
        self.assertFalse(limiter.allow("partner", 1.0).allowed)

    def test_rejected_requests_are_not_logged(self):
        limiter = SlidingLogLimiter()
        fill_window(limiter)
        limiter.allow("partner", 30.0)
        self.assertEqual(len(limiter.logs["partner"]), REQUEST_LIMIT)

    def test_retry_after_points_at_when_the_oldest_request_expires(self):
        limiter = SlidingLogLimiter()
        fill_window(limiter, now=10.0)
        decision = limiter.allow("partner", 25.0)
        self.assertEqual(decision.retry_after_seconds, 45.0)

    def test_retrying_at_retry_after_succeeds(self):
        limiter = SlidingLogLimiter()
        fill_window(limiter, now=10.0)
        wait = limiter.allow("partner", 25.0).retry_after_seconds
        self.assertTrue(limiter.allow("partner", 25.0 + wait).allowed)

    def test_keys_are_limited_independently(self):
        limiter = SlidingLogLimiter()
        fill_window(limiter)
        self.assertTrue(limiter.allow("other-partner", 0.0).allowed)

    def test_well_behaved_client_is_unaffected_by_the_change(self):
        naive = aggressive_retry_client(NaiveSlidingLogLimiter(), BURST, 1.0, ONE_HOUR)
        fixed = aggressive_retry_client(SlidingLogLimiter(), BURST, 1.0, ONE_HOUR)
        self.assertEqual(naive, fixed)

    def test_non_positive_limit_is_rejected(self):
        with self.assertRaises(ValueError):
            SlidingLogLimiter(limit=0)


if __name__ == "__main__":
    unittest.main()
