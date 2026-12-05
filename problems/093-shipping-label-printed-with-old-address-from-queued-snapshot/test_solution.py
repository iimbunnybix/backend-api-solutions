import random
import unittest

from solution import (PRINTED, PRINTED_WITH_NEWER_DATA, SKIPPED_ALREADY_SHIPPED,
                      SKIPPED_CANCELLED, SKIPPED_MISSING, STATUS_CANCELLED, LabelPrinter,
                      Order, OrderStore, enqueue_label_job, naive_enqueue_label_job,
                      naive_run_label_job, run_label_job)

ORDERS_IN_BACKLOG = 1_000
ADDRESS_CHANGE_SHARE = 0.03   # customers who fix their address while queued
CANCEL_SHARE = 0.01           # customers who cancel while queued
SEED = 93


def old_address(number: int) -> str:
    return f"{number} Old Street"


def new_address(number: int) -> str:
    return f"{number} New Road"


def make_store() -> OrderStore:
    """A store holding ORDERS_IN_BACKLOG freshly paid orders."""
    store = OrderStore()
    for number in range(ORDERS_IN_BACKLOG):
        store.add(Order(f"ord-{number}", old_address(number)))
    return store


def customer_changes_while_queued(store: OrderStore) -> tuple[set[str], set[str]]:
    """Some customers edit their address or cancel before the worker runs."""
    rng = random.Random(SEED)
    changed, cancelled = set(), set()
    for number in range(ORDERS_IN_BACKLOG):
        order_id = f"ord-{number}"
        roll = rng.random()
        if roll < CANCEL_SHARE:
            store.set_status(order_id, STATUS_CANCELLED)
            cancelled.add(order_id)
        elif roll < CANCEL_SHARE + ADDRESS_CHANGE_SHARE:
            store.change_address(order_id, new_address(number))
            changed.add(order_id)
    return changed, cancelled


def wrong_labels(printer: LabelPrinter, store: OrderStore) -> int:
    """Labels whose address is not the order's current address, or for cancelled orders."""
    wrong = 0
    for order_id, address in printer.labels:
        order = store.get(order_id)
        if order.status == STATUS_CANCELLED or order.address != address:
            wrong += 1
    return wrong


class ReproduceProblem(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        self.printer = LabelPrinter()
        queue: list[dict] = []
        for number in range(ORDERS_IN_BACKLOG):
            naive_enqueue_label_job(queue, self.store.get(f"ord-{number}"))
        self.changed, self.cancelled = customer_changes_while_queued(self.store)
        for job in queue:
            naive_run_label_job(job, self.printer)

    def test_backlog_has_customers_who_changed_or_cancelled(self):
        self.assertEqual((len(self.changed), len(self.cancelled)), (32, 13))

    def test_snapshot_jobs_print_every_changed_or_cancelled_order_wrong(self):
        self.assertEqual(wrong_labels(self.printer, self.store), 45)

    def test_cancelled_order_still_gets_a_label(self):
        cancelled_id = sorted(self.cancelled)[0]
        printed_ids = [order_id for order_id, _ in self.printer.labels]
        self.assertIn(cancelled_id, printed_ids)


class FixReReadOnRun(unittest.TestCase):
    def setUp(self):
        self.store = make_store()
        self.printer = LabelPrinter()
        self.queue = []
        for number in range(ORDERS_IN_BACKLOG):
            enqueue_label_job(self.queue, self.store.get(f"ord-{number}"))
        self.changed, self.cancelled = customer_changes_while_queued(self.store)
        self.outcomes = [run_label_job(job, self.store, self.printer)
                         for job in self.queue]

    def test_no_label_has_a_stale_address_or_a_cancelled_order(self):
        self.assertEqual(wrong_labels(self.printer, self.store), 0)

    def test_changed_address_is_printed_and_reported(self):
        self.assertEqual(self.outcomes.count(PRINTED_WITH_NEWER_DATA), len(self.changed))

    def test_cancelled_orders_are_skipped(self):
        self.assertEqual(self.outcomes.count(SKIPPED_CANCELLED), len(self.cancelled))

    def test_unchanged_orders_print_normally(self):
        unchanged = ORDERS_IN_BACKLOG - len(self.changed) - len(self.cancelled)
        self.assertEqual(self.outcomes.count(PRINTED), unchanged)


class EdgeCases(unittest.TestCase):
    def setUp(self):
        self.store = OrderStore()
        self.store.add(Order("ord-1", "1 Old Street"))
        self.printer = LabelPrinter()
        self.queue = []

    def test_job_carries_no_order_data(self):
        enqueue_label_job(self.queue, self.store.get("ord-1"))
        self.assertEqual(vars(self.queue[0]), {"order_id": "ord-1", "enqueued_version": 1})

    def test_duplicate_job_does_not_print_a_second_label(self):
        enqueue_label_job(self.queue, self.store.get("ord-1"))
        enqueue_label_job(self.queue, self.store.get("ord-1"))
        outcomes = [run_label_job(job, self.store, self.printer) for job in self.queue]
        self.assertEqual(outcomes, [PRINTED, SKIPPED_ALREADY_SHIPPED])
        self.assertEqual(len(self.printer.labels), 1)

    def test_deleted_order_is_skipped(self):
        enqueue_label_job(self.queue, self.store.get("ord-1"))
        empty_store = OrderStore()
        self.assertEqual(run_label_job(self.queue[0], empty_store, self.printer),
                         SKIPPED_MISSING)
        self.assertEqual(self.printer.labels, [])

    def test_snapshot_is_not_updated_by_later_changes(self):
        naive_queue: list[dict] = []
        naive_enqueue_label_job(naive_queue, self.store.get("ord-1"))
        self.store.change_address("ord-1", "1 New Road")
        naive_run_label_job(naive_queue[0], self.printer)
        self.assertEqual(self.printer.labels, [("ord-1", "1 Old Street")])


if __name__ == "__main__":
    unittest.main()
