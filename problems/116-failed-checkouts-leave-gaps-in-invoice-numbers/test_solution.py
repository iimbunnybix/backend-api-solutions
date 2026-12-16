import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from solution import Sequence, connect, create_invoice, missing_numbers, naive_create_invoice

SERIES = "IN-2026"
CHECKOUTS = 100
FAIL_EVERY = 10


class CheckoutFailed(Exception):
    pass


def lines_saved() -> None:
    """The invoice lines were saved without a problem."""


def lines_fail() -> None:
    raise CheckoutFailed("stock reservation expired")


def lines_for_checkout(checkout: int):
    """Every tenth checkout fails."""
    return lines_fail if checkout % FAIL_EVERY == 0 else lines_saved


class InvoiceTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.database = connect(":memory:")
        self.addCleanup(self.database.close)

    def run_checkouts(self, create) -> None:
        """Run 100 checkouts; `create` receives the save_lines step of each one."""
        for checkout in range(1, CHECKOUTS + 1):
            try:
                create(lines_for_checkout(checkout))
            except CheckoutFailed:
                continue


class ReproduceProblem(InvoiceTestCase):
    def test_each_failed_checkout_leaves_a_gap(self):
        sequence = Sequence()

        def create(save_lines) -> None:
            naive_create_invoice(self.database, sequence, SERIES, "priya", save_lines)

        self.run_checkouts(create)
        # Checkout 100 failed too, but no higher number exists to reveal it yet.
        self.assertEqual(missing_numbers(self.database, SERIES),
                         [10, 20, 30, 40, 50, 60, 70, 80, 90])


class FixCounterInTransaction(InvoiceTestCase):
    def create(self, save_lines=lines_saved, series: str = SERIES) -> int:
        return create_invoice(self.database, series, "priya", save_lines)

    def test_failed_checkouts_leave_no_gap(self):
        self.run_checkouts(self.create)
        self.assertEqual(missing_numbers(self.database, SERIES), [])
        self.assertEqual(self.create(), 91)

    def test_failure_after_taking_the_number_gives_the_number_back(self):
        self.create()
        # Invoice 2 already exists, so the insert fails after the counter was raised.
        self.database.execute("INSERT INTO invoices VALUES (?, 2, 'imported')", (SERIES,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.create()
        self.database.execute("DELETE FROM invoices WHERE number = 2")
        self.assertEqual(self.create(), 2)

    def test_each_series_has_its_own_numbers(self):
        self.assertEqual(self.create(series="IN-2026"), 1)
        self.assertEqual(self.create(series="IN-2026"), 2)
        self.assertEqual(self.create(series="IN-2027"), 1)

    def test_no_invoices_means_nothing_is_missing(self):
        self.assertEqual(missing_numbers(self.database, SERIES), [])


class FixParallelRequests(unittest.TestCase):
    THREADS = 8
    INVOICES_PER_THREAD = 10

    def test_parallel_requests_get_different_numbers_without_gaps(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "shop.db")
            connect(path).close()
            numbers: list[int] = []

            def create_several() -> None:
                # Like a real worker: each thread has its own connection.
                database = connect(path)
                for _ in range(self.INVOICES_PER_THREAD):
                    numbers.append(create_invoice(database, SERIES, "omar", lines_saved))
                database.close()

            threads = [threading.Thread(target=create_several) for _ in range(self.THREADS)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        expected = list(range(1, self.THREADS * self.INVOICES_PER_THREAD + 1))
        self.assertEqual(sorted(numbers), expected)


if __name__ == "__main__":
    unittest.main()
