import unittest

from solution import (ALLOWED_ORIGIN, CORS_ERROR, REQUESTS_PER_WINDOW, Api, FakeBrowser,
                      FakeClock, Request, fixed_api, is_preflight, naive_api)

DASHBOARD_ORDER_COUNT = 80  # under the documented 100 requests per minute
SECONDS_BETWEEN_CALLS = 0.5
POLL_INTERVAL_SECONDS = 10


def load_dashboard(make_api, order_count: int = DASHBOARD_ORDER_COUNT):
    """The dashboard fetches one order detail URL per row, twice a second."""
    clock = FakeClock()
    api = make_api(clock)
    browser = FakeBrowser(clock, api)
    results = []
    for order_id in range(order_count):
        results.append(browser.fetch("GET", f"/orders/{order_id}"))
        clock.now += SECONDS_BETWEEN_CALLS
    return results, browser, api


def poll_one_url(make_api, polls: int) -> FakeBrowser:
    """The status widget polls the same URL every 10 seconds."""
    clock = FakeClock()
    browser = FakeBrowser(clock, make_api(clock))
    for _ in range(polls):
        browser.fetch("GET", "/status")
        clock.now += POLL_INTERVAL_SECONDS
    return browser


class ReproduceProblem(unittest.TestCase):
    def test_only_50_of_80_calls_succeed_under_a_100_per_minute_limit(self):
        results, _, _ = load_dashboard(naive_api)
        self.assertEqual(results.count(200), 50)

    def test_every_new_url_costs_a_preflight_plus_the_call(self):
        _, browser, api = load_dashboard(naive_api)
        self.assertEqual(browser.preflights_sent, DASHBOARD_ORDER_COUNT)
        self.assertEqual(api.handled_calls, 50)

    def test_app_sees_a_cors_error_instead_of_429(self):
        results, _, _ = load_dashboard(naive_api)
        self.assertEqual(results[50:], [CORS_ERROR] * 30)
        self.assertNotIn(429, results)

    def test_polling_one_url_preflights_every_time_without_max_age(self):
        browser = poll_one_url(naive_api, polls=6)
        self.assertEqual(browser.preflights_sent, 6)


class FixPreflightsAreFree(unittest.TestCase):
    def test_all_80_calls_succeed(self):
        results, _, api = load_dashboard(fixed_api)
        self.assertEqual(results, [200] * DASHBOARD_ORDER_COUNT)
        self.assertEqual(api.handled_calls, DASHBOARD_ORDER_COUNT)

    def test_real_calls_are_still_limited_at_the_documented_rate(self):
        results, _, _ = load_dashboard(fixed_api, order_count=REQUESTS_PER_WINDOW + 10)
        self.assertEqual(results.count(200), REQUESTS_PER_WINDOW)

    def test_app_can_read_the_429_and_retry_after(self):
        clock = FakeClock()
        api = fixed_api(clock)
        browser = FakeBrowser(clock, api)
        for order_id in range(REQUESTS_PER_WINDOW):
            browser.fetch("GET", f"/orders/{order_id}")
        self.assertEqual(browser.fetch("GET", "/orders/extra"), 429)
        response = api.handle(Request("GET", "/x", browser.client_ip, {"Origin": ALLOWED_ORIGIN}))
        self.assertEqual(response.headers["Retry-After"], "60")
        self.assertIn("Retry-After", response.headers["Access-Control-Expose-Headers"])

    def test_cached_preflight_is_reused_for_the_same_url(self):
        browser = poll_one_url(fixed_api, polls=6)
        self.assertEqual(browser.preflights_sent, 1)

    def test_preflight_cache_expires_after_two_hours(self):
        clock = FakeClock()
        browser = FakeBrowser(clock, fixed_api(clock))
        browser.fetch("GET", "/status")
        clock.now = 7200
        browser.fetch("GET", "/status")
        self.assertEqual(browser.preflights_sent, 2)


class PreflightDetection(unittest.TestCase):
    def test_options_with_cors_headers_is_a_preflight(self):
        headers = {"Origin": ALLOWED_ORIGIN, "Access-Control-Request-Method": "GET"}
        self.assertTrue(is_preflight(Request("OPTIONS", "/a", "1.2.3.4", headers)))

    def test_plain_options_without_cors_headers_is_counted(self):
        clock = FakeClock()
        api = Api(clock, count_preflights=False, preflight_max_age=None, cors_on_429=True)
        for _ in range(REQUESTS_PER_WINDOW):
            api.handle(Request("OPTIONS", "/a", "1.2.3.4"))
        self.assertEqual(api.handle(Request("GET", "/a", "1.2.3.4")).status, 429)

    def test_limit_resets_in_the_next_window(self):
        clock = FakeClock()
        api = fixed_api(clock)
        for _ in range(REQUESTS_PER_WINDOW + 1):
            api.handle(Request("GET", "/a", "1.2.3.4"))
        clock.now = 60
        self.assertEqual(api.handle(Request("GET", "/a", "1.2.3.4")).status, 200)


if __name__ == "__main__":
    unittest.main()
