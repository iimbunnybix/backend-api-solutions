import unittest

from solution import (ITEM_INVALID, ITEM_LOCKED, ITEM_OK, ITEM_SERVER_ERROR, BatchResponse,
                      ItemResult, StockUpdate, naive_sync, sync)


class FakeStorefront:
    """A batch endpoint that answers 207 with one status per item.

    - negative quantities are rejected with 422
    - SKUs in ``locked`` return 409 for their first ``lock_attempts`` tries
    - results come back in reverse order, like a parallel server might
    """

    def __init__(self, locked=(), lock_attempts=1, drop_results_for=(), batch_status=207):
        self.stock: dict[str, int] = {}
        self.locked = set(locked)
        self.lock_attempts = lock_attempts
        self.drop_results_for = set(drop_results_for)
        self.batch_status = batch_status
        self.attempts: dict[str, int] = {}
        self.calls = 0

    def post_batch(self, updates):
        self.calls += 1
        if self.batch_status != 207:
            return BatchResponse(self.batch_status, [])
        results = []
        for update in updates:
            results.append(self._apply(update))
        results.reverse()
        results = [r for r in results if r.sku not in self.drop_results_for]
        return BatchResponse(207, results)

    def _apply(self, update):
        self.attempts[update.sku] = self.attempts.get(update.sku, 0) + 1
        if update.quantity < 0:
            return ItemResult(update.sku, ITEM_INVALID, "quantity must be >= 0")
        if update.sku in self.locked and self.attempts[update.sku] <= self.lock_attempts:
            return ItemResult(update.sku, ITEM_LOCKED, "sku is being edited")
        self.stock[update.sku] = update.quantity
        return ItemResult(update.sku, ITEM_OK)


def updates(*pairs):
    return [StockUpdate(sku, quantity) for sku, quantity in pairs]


def morning_batch():
    return updates(("SKU-1", 5), ("SKU-2", 0), ("SKU-3", -2), ("SKU-4", 7))


class ReproduceProblem(unittest.TestCase):
    def test_naive_client_reports_rejected_item_as_saved(self):
        store = FakeStorefront()
        believed_saved = naive_sync(store, morning_batch())
        self.assertIn("SKU-3", believed_saved)
        self.assertNotIn("SKU-3", store.stock)

    def test_naive_client_drops_locked_item_without_retry(self):
        store = FakeStorefront(locked={"SKU-4"})
        believed_saved = naive_sync(store, morning_batch())
        self.assertIn("SKU-4", believed_saved)
        self.assertNotIn("SKU-4", store.stock)


class FixPerItemResults(unittest.TestCase):
    def test_only_items_the_server_accepted_are_reported_saved(self):
        store = FakeStorefront()
        report = sync(store, morning_batch())
        self.assertEqual(sorted(report.saved), ["SKU-1", "SKU-2", "SKU-4"])
        self.assertEqual(sorted(report.saved), sorted(store.stock))

    def test_invalid_item_is_reported_and_not_retried(self):
        store = FakeStorefront()
        report = sync(store, morning_batch())
        self.assertIn("422", report.failed["SKU-3"])
        self.assertEqual(store.attempts["SKU-3"], 1)

    def test_locked_item_is_retried_until_saved(self):
        store = FakeStorefront(locked={"SKU-4"}, lock_attempts=2)
        report = sync(store, morning_batch())
        self.assertEqual(store.stock["SKU-4"], 7)
        self.assertEqual(store.attempts["SKU-4"], 3)
        self.assertEqual(report.still_pending, [])

    def test_retry_resends_only_the_failed_items(self):
        store = FakeStorefront(locked={"SKU-4"})
        sync(store, morning_batch())
        self.assertEqual(store.attempts["SKU-1"], 1)

    def test_item_still_locked_after_last_attempt_stays_pending(self):
        store = FakeStorefront(locked={"SKU-4"}, lock_attempts=10)
        report = sync(store, morning_batch(), max_attempts=3)
        self.assertEqual(report.still_pending, updates(("SKU-4", 7)))
        self.assertNotIn("SKU-4", report.saved)

    def test_missing_result_is_not_counted_as_saved(self):
        store = FakeStorefront(drop_results_for={"SKU-2"})
        report = sync(store, morning_batch(), max_attempts=1)
        self.assertNotIn("SKU-2", report.saved)
        self.assertEqual(report.still_pending, updates(("SKU-2", 0)))

    def test_results_in_a_different_order_are_matched_by_sku(self):
        store = FakeStorefront()   # always answers in reverse order
        report = sync(store, updates(("A", 1), ("B", -1)))
        self.assertEqual(report.saved, ["A"])
        self.assertIn("B", report.failed)

    def test_whole_batch_rejected_keeps_everything_pending(self):
        store = FakeStorefront(batch_status=ITEM_SERVER_ERROR)
        report = sync(store, morning_batch(), max_attempts=2)
        self.assertEqual(report.saved, [])
        self.assertEqual(report.still_pending, morning_batch())
        self.assertEqual(store.calls, 2)

    def test_empty_outbox_makes_no_request(self):
        store = FakeStorefront()
        report = sync(store, [])
        self.assertEqual(store.calls, 0)
        self.assertEqual(report.saved, [])

    def test_zero_attempts_is_rejected(self):
        with self.assertRaises(ValueError):
            sync(FakeStorefront(), morning_batch(), max_attempts=0)


if __name__ == "__main__":
    unittest.main()
