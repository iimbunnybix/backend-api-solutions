import unittest

from solution import (STATUS_CREATED, STATUS_KEY_REUSED_WITH_DIFFERENT_BODY, CheckoutRequest,
                      NaiveCheckoutService, OrderBook, ScopedCheckoutService)

SHARED_KEY = "cart-1042"


def alice_request(key: str = SHARED_KEY) -> CheckoutRequest:
    return CheckoutRequest("acct-alice", key, {"items": ["lamp"], "ship_to": "1 Elm St"})


def bob_request(key: str = SHARED_KEY) -> CheckoutRequest:
    return CheckoutRequest("acct-bob", key, {"items": ["desk"], "ship_to": "9 Oak Ave"})


class ReproduceProblem(unittest.TestCase):
    def setUp(self):
        self.order_book = OrderBook()
        self.service = NaiveCheckoutService(self.order_book)

    def test_second_customer_receives_first_customers_confirmation(self):
        self.service.checkout(alice_request())
        response = self.service.checkout(bob_request())
        self.assertEqual(response.body["ship_to"], "1 Elm St")
        self.assertEqual(response.body["account_id"], "acct-alice")

    def test_second_customers_order_is_never_placed(self):
        self.service.checkout(alice_request())
        self.service.checkout(bob_request())
        self.assertEqual([order["account_id"] for order in self.order_book.orders], ["acct-alice"])


class FixScopesKeysToAccount(unittest.TestCase):
    def setUp(self):
        self.order_book = OrderBook()
        self.service = ScopedCheckoutService(self.order_book)

    def test_same_key_from_two_accounts_places_two_orders(self):
        self.service.checkout(alice_request())
        response = self.service.checkout(bob_request())
        self.assertEqual(response.status, STATUS_CREATED)
        self.assertFalse(response.replayed)
        self.assertEqual(len(self.order_book.orders), 2)

    def test_customer_never_sees_another_accounts_order(self):
        self.service.checkout(alice_request())
        response = self.service.checkout(bob_request())
        self.assertEqual(response.body["account_id"], "acct-bob")
        self.assertEqual(response.body["ship_to"], "9 Oak Ave")

    def test_true_retry_from_same_account_replays_without_new_order(self):
        first = self.service.checkout(alice_request())
        retry = self.service.checkout(alice_request())
        self.assertTrue(retry.replayed)
        self.assertEqual(retry.body, first.body)
        self.assertEqual(len(self.order_book.orders), 1)

    def test_retry_with_reordered_body_keys_still_replays(self):
        self.service.checkout(alice_request())
        reordered = CheckoutRequest("acct-alice", SHARED_KEY, {"ship_to": "1 Elm St", "items": ["lamp"]})
        self.assertTrue(self.service.checkout(reordered).replayed)

    def test_reused_key_with_different_body_is_refused(self):
        self.service.checkout(alice_request())
        different = CheckoutRequest("acct-alice", SHARED_KEY, {"items": ["sofa"], "ship_to": "1 Elm St"})
        response = self.service.checkout(different)
        self.assertEqual(response.status, STATUS_KEY_REUSED_WITH_DIFFERENT_BODY)
        self.assertEqual(len(self.order_book.orders), 1)

    def test_different_keys_from_same_account_are_separate_orders(self):
        self.service.checkout(alice_request("cart-1"))
        self.service.checkout(alice_request("cart-2"))
        self.assertEqual(len(self.order_book.orders), 2)


if __name__ == "__main__":
    unittest.main()
