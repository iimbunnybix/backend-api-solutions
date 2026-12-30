import unittest

from solution import (COOKIE_LIMIT_BYTES, SESSION_COOKIE, CookieTooLarge, FakeBrowser,
                      NaiveCookieSessions, ServerSideSessions, checked_set_cookie,
                      run_checkout, sign, unsign)

SMALL_CART = 5
CART_AT_THE_EDGE = 25  # the delivery step pushes the cookie past 4096 bytes
BIG_CART = 40          # the cart alone is past 4096 bytes


def naive_checkout(item_count: int) -> tuple[dict, FakeBrowser]:
    browser = FakeBrowser()
    return run_checkout(NaiveCookieSessions(), browser, item_count), browser


def fixed_checkout(item_count: int) -> tuple[dict, FakeBrowser]:
    browser = FakeBrowser()
    return run_checkout(ServerSideSessions(), browser, item_count), browser


class ReproduceProblem(unittest.TestCase):
    def test_small_cart_reaches_the_payment_step(self):
        state, browser = naive_checkout(SMALL_CART)
        self.assertEqual(state["step"], "delivery")
        self.assertEqual(browser.dropped, 0)

    def test_25_item_cart_is_bounced_back_to_the_address_step(self):
        state, browser = naive_checkout(CART_AT_THE_EDGE)
        self.assertEqual(state["step"], "address")
        self.assertNotIn("delivery", state)
        self.assertEqual(browser.dropped, 1)

    def test_big_cart_arrives_at_payment_with_an_empty_cart(self):
        state, _ = naive_checkout(BIG_CART)
        self.assertEqual(state["step"], "delivery")
        self.assertNotIn("items", state)

    def test_server_gets_no_error_when_the_browser_drops_the_cookie(self):
        # save() returned normally every time: nothing in our logs.
        _, browser = naive_checkout(BIG_CART)
        self.assertGreater(browser.dropped, 0)


class FixServerSideSessions(unittest.TestCase):
    def test_big_cart_keeps_every_item_through_checkout(self):
        state, browser = fixed_checkout(BIG_CART)
        self.assertEqual(state["step"], "delivery")
        self.assertEqual(len(state["items"]), BIG_CART)
        self.assertEqual(browser.dropped, 0)

    def test_cookie_holds_only_a_short_session_id(self):
        _, browser = fixed_checkout(BIG_CART)
        self.assertLess(len(browser.cookies[SESSION_COOKIE]), 100)

    def test_session_id_is_issued_once_per_checkout(self):
        sessions, browser = ServerSideSessions(), FakeBrowser()
        run_checkout(sessions, browser, SMALL_CART)
        self.assertEqual(len(sessions.store), 1)

    def test_unknown_session_id_starts_an_empty_checkout(self):
        browser = FakeBrowser({SESSION_COOKIE: "made-up-id"})
        self.assertEqual(ServerSideSessions().load(browser), {})

    def test_two_shoppers_do_not_share_state(self):
        sessions = ServerSideSessions()
        first, second = FakeBrowser(), FakeBrowser()
        run_checkout(sessions, first, SMALL_CART)
        run_checkout(sessions, second, BIG_CART)
        self.assertEqual(len(sessions.load(first)["items"]), SMALL_CART)


class FixFailsLoudly(unittest.TestCase):
    def test_oversized_cookie_raises_instead_of_being_dropped(self):
        browser = FakeBrowser()
        with self.assertRaises(CookieTooLarge):
            checked_set_cookie(browser, "c", "x" * COOKIE_LIMIT_BYTES)
        self.assertEqual(browser.dropped, 0)

    def test_cookie_exactly_at_the_limit_is_sent(self):
        browser = FakeBrowser()
        checked_set_cookie(browser, "c", "x" * (COOKIE_LIMIT_BYTES - 1))
        self.assertIn("c", browser.cookies)

    def test_limit_counts_bytes_not_characters(self):
        with self.assertRaises(CookieTooLarge):
            checked_set_cookie(FakeBrowser(), "c", "é" * (COOKIE_LIMIT_BYTES // 2))


class SignedCookieFormat(unittest.TestCase):
    def test_signed_value_round_trips(self):
        key = b"k" * 32
        self.assertEqual(unsign(sign(b"payload", key), key), b"payload")

    def test_tampered_value_is_rejected(self):
        key = b"k" * 32
        value = sign(b"payload", key)
        self.assertIsNone(unsign("A" + value[1:], key))


if __name__ == "__main__":
    unittest.main()
