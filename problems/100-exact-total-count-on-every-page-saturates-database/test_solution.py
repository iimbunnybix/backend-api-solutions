import unittest

from solution import (COUNT_CAP, PAGE_SIZE, FakeOrdersTable, list_orders,
                      original_list_orders)

BIG_MERCHANT_ORDERS = 300_000
SMALL_MERCHANT_ORDERS = 37


def big_merchant_table() -> FakeOrdersTable:
    """300,000 orders, four in five of them shipped (240,000 matches)."""
    statuses = []
    for order_id in range(BIG_MERCHANT_ORDERS):
        statuses.append("pending" if order_id % 5 == 0 else "shipped")
    return FakeOrdersTable(statuses)


def table_with(count: int) -> FakeOrdersTable:
    """A table where exactly ``count`` orders are shipped."""
    return FakeOrdersTable(["shipped"] * count)


def rows_scanned_for(table: FakeOrdersTable, handler, page: int = 1) -> int:
    """How many index entries one request reads."""
    table.rows_scanned = 0
    handler(table, "shipped", page)
    return table.rows_scanned


class ReproduceProblem(unittest.TestCase):
    def test_first_page_reads_every_matching_row(self):
        table = big_merchant_table()
        self.assertEqual(rows_scanned_for(table, original_list_orders), 240_050)

    def test_hundred_page_views_read_24_million_rows(self):
        table = big_merchant_table()
        total = 0
        for _ in range(100):
            total += rows_scanned_for(table, original_list_orders)
        self.assertEqual(total, 24_005_000)

    def test_original_returns_exact_total(self):
        page = original_list_orders(big_merchant_table(), "shipped", 1)
        self.assertEqual(page.total_label, "240000")


class FixWithCappedCount(unittest.TestCase):
    def test_first_page_reads_a_bounded_number_of_rows(self):
        table = big_merchant_table()
        self.assertEqual(rows_scanned_for(table, list_orders), 10_052)

    def test_work_does_not_grow_with_table_size(self):
        small = rows_scanned_for(table_with(20_000), list_orders)
        large = rows_scanned_for(big_merchant_table(), list_orders)
        self.assertEqual(small, large)

    def test_large_total_is_shown_as_capped(self):
        page = list_orders(big_merchant_table(), "shipped", 1)
        self.assertEqual(page.total_label, "10000+")

    def test_small_merchant_still_gets_exact_total(self):
        page = list_orders(table_with(SMALL_MERCHANT_ORDERS), "shipped", 1)
        self.assertEqual(page.total_label, "37")

    def test_exactly_cap_matches_is_exact_not_plus(self):
        page = list_orders(table_with(COUNT_CAP), "shipped", 1)
        self.assertEqual(page.total_label, "10000")

    def test_one_over_cap_is_shown_as_plus(self):
        page = list_orders(table_with(COUNT_CAP + 1), "shipped", 1)
        self.assertEqual(page.total_label, "10000+")

    def test_same_items_as_original(self):
        table = big_merchant_table()
        for page_number in (1, 2, 7):
            fixed = list_orders(table, "shipped", page_number)
            original = original_list_orders(table, "shipped", page_number)
            self.assertEqual(fixed.order_ids, original.order_ids)

    def test_has_next_true_when_more_rows_exist(self):
        page = list_orders(table_with(PAGE_SIZE + 1), "shipped", 1)
        self.assertTrue(page.has_next)

    def test_has_next_false_on_exactly_full_last_page(self):
        page = list_orders(table_with(PAGE_SIZE), "shipped", 1)
        self.assertFalse(page.has_next)
        self.assertEqual(len(page.order_ids), PAGE_SIZE)

    def test_empty_result_has_zero_total_and_no_next(self):
        page = list_orders(table_with(0), "shipped", 1)
        self.assertEqual((page.total_label, page.has_next, page.order_ids),
                         ("0", False, []))

    def test_page_zero_is_rejected(self):
        with self.assertRaises(ValueError):
            list_orders(table_with(10), "shipped", 0)


if __name__ == "__main__":
    unittest.main()
