import unittest
from datetime import date

from solution import (DAYS, ORDERS_PER_DAY, PAGE_SIZE, Order, OrdersTable, build_orders,
                      compare_export, fetch_all_pages, fixed_sort_key, naive_sort_key, run_export)

TOTAL_ORDERS = DAYS * ORDERS_PER_DAY
SEED = 7


class FixedScanStart(OrdersTable):
    """A table whose scans start at the given positions, one per query, in turn."""

    def __init__(self, orders: list[Order], starts: list[int]):
        super().__init__(orders, seed=0)
        self.starts = starts
        self.query_count = 0

    def scan(self) -> list[Order]:
        """Read every row once, starting at the next scripted position."""
        start = self.starts[self.query_count % len(self.starts)]
        self.query_count += 1
        return self.orders[start:] + self.orders[:start]


def same_day_orders() -> list[Order]:
    """Four orders placed on the same day, so they all tie on order_date."""
    return [Order(order_id, date(2026, 12, 1)) for order_id in (1, 2, 3, 4)]


class ReproduceProblem(unittest.TestCase):
    def test_tied_rows_come_back_in_scan_order(self):
        table = FixedScanStart(same_day_orders(), starts=[2])
        page = table.select_page(naive_sort_key, limit=4, offset=0)
        self.assertEqual([order.order_id for order in page], [3, 4, 1, 2])

    def test_second_page_repeats_a_row_from_the_first_page(self):
        # Query 1 scans from row 0, query 2 from row 2.
        table = FixedScanStart(same_day_orders(), starts=[0, 2])
        first_page = table.select_page(naive_sort_key, limit=2, offset=0)
        second_page = table.select_page(naive_sort_key, limit=2, offset=2)
        ids = [order.order_id for order in first_page + second_page]
        self.assertEqual(ids, [1, 2, 1, 2])

    def test_full_export_duplicates_and_skips_orders(self):
        report = run_export(naive_sort_key, SEED)
        self.assertEqual(report.rows_exported, TOTAL_ORDERS)
        self.assertEqual(report.duplicated_orders, 201)
        self.assertEqual(report.missing_orders, 201)


class FixUniqueSortOrder(unittest.TestCase):
    def test_tie_breaker_orders_same_day_rows_by_id_descending(self):
        table = FixedScanStart(same_day_orders(), starts=[2])
        page = table.select_page(fixed_sort_key, limit=4, offset=0)
        self.assertEqual([order.order_id for order in page], [4, 3, 2, 1])

    def test_pages_do_not_overlap_whatever_the_scan_start(self):
        table = FixedScanStart(same_day_orders(), starts=[0, 2])
        first_page = table.select_page(fixed_sort_key, limit=2, offset=0)
        second_page = table.select_page(fixed_sort_key, limit=2, offset=2)
        ids = [order.order_id for order in first_page + second_page]
        self.assertEqual(ids, [4, 3, 2, 1])

    def test_full_export_has_every_order_exactly_once(self):
        for seed in (1, SEED, 42):
            with self.subTest(seed=seed):
                report = run_export(fixed_sort_key, seed)
                self.assertEqual((report.duplicated_orders, report.missing_orders), (0, 0))

    def test_newest_day_is_exported_first(self):
        orders = build_orders()
        seen_ids = fetch_all_pages(OrdersTable(orders, SEED), fixed_sort_key)
        self.assertEqual(seen_ids[0], TOTAL_ORDERS)
        self.assertEqual(seen_ids[-1], 1)

    def test_empty_table_exports_nothing(self):
        table = OrdersTable([], SEED)
        self.assertEqual(fetch_all_pages(table, fixed_sort_key), [])

    def test_last_partial_page_is_included(self):
        orders = build_orders(days=1, orders_per_day=PAGE_SIZE + 1)
        seen_ids = fetch_all_pages(OrdersTable(orders, SEED), fixed_sort_key)
        self.assertEqual(compare_export(seen_ids, orders).missing_orders, 0)


if __name__ == "__main__":
    unittest.main()
