import unittest

from solution import (ANONYMOUS_REQUESTS_PER_IP_PER_WINDOW, REQUESTS_PER_USER_PER_WINDOW,
                      WINDOW_SECONDS, FixedWindowLimiter, Request, allow,
                      carrier_nat_traffic, original_allow, replay_minute)

CARRIER_IP = "100.64.0.1"
PHONE_USERS = 300
REQUESTS_PER_PHONE = 5


class FakeClock:
    def __init__(self, now: float = 1_000_020.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def fresh_limiter() -> FixedWindowLimiter:
    return FixedWindowLimiter(FakeClock())


def carrier_minute() -> list[Request]:
    return carrier_nat_traffic(PHONE_USERS, REQUESTS_PER_PHONE, CARRIER_IP)


class ReproduceProblem(unittest.TestCase):
    def test_users_behind_one_carrier_ip_share_a_single_budget(self):
        result = replay_minute(original_allow, fresh_limiter(), carrier_minute())
        self.assertEqual(result.allowed, 60)
        self.assertEqual(result.rejected, 1_440)

    def test_almost_every_phone_user_sees_a_429(self):
        result = replay_minute(original_allow, fresh_limiter(), carrier_minute())
        self.assertEqual(result.users_throttled, 300)


class FixPerUserLimit(unittest.TestCase):
    def test_well_behaved_users_behind_nat_are_never_throttled(self):
        result = replay_minute(allow, fresh_limiter(), carrier_minute())
        self.assertEqual(result.rejected, 0)
        self.assertEqual(result.allowed, 1_500)

    def test_one_signed_in_user_is_still_capped(self):
        limiter = fresh_limiter()
        heavy_user = [Request(CARRIER_IP, "scraper")] * (REQUESTS_PER_USER_PER_WINDOW + 10)
        result = replay_minute(allow, limiter, heavy_user)
        self.assertEqual(result.rejected, 10)

    def test_a_heavy_user_does_not_use_up_a_neighbours_budget(self):
        limiter = fresh_limiter()
        for _ in range(REQUESTS_PER_USER_PER_WINDOW + 50):
            allow(limiter, Request(CARRIER_IP, "scraper"))
        self.assertTrue(allow(limiter, Request(CARRIER_IP, "neighbour")))

    def test_anonymous_requests_fall_back_to_a_larger_per_ip_budget(self):
        limiter = fresh_limiter()
        anonymous = [Request(CARRIER_IP)] * (ANONYMOUS_REQUESTS_PER_IP_PER_WINDOW + 1)
        result = replay_minute(allow, limiter, anonymous)
        self.assertEqual(result.allowed, ANONYMOUS_REQUESTS_PER_IP_PER_WINDOW)
        self.assertEqual(result.rejected, 1)

    def test_budget_resets_in_the_next_window(self):
        clock = FakeClock()
        limiter = FixedWindowLimiter(clock)
        for _ in range(REQUESTS_PER_USER_PER_WINDOW):
            allow(limiter, Request(CARRIER_IP, "alice"))
        self.assertFalse(allow(limiter, Request(CARRIER_IP, "alice")))
        clock.now += WINDOW_SECONDS
        self.assertTrue(allow(limiter, Request(CARRIER_IP, "alice")))


if __name__ == "__main__":
    unittest.main()
