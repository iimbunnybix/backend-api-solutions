import unittest

from solution import collect_all_pages, create_catalog, list_products, naive_list_products

# Six priced products (cents) and four that have no price yet.
CATALOG = {1: 500, 2: None, 3: 300, 4: None, 5: 300,
           6: 900, 7: None, 8: 100, 9: None, 10: 700}
EXPECTED_ORDER = [8, 3, 5, 1, 10, 6, 2, 4, 7, 9]
UNPRICED_IDS = {2, 4, 7, 9}


class ReproduceProblem(unittest.TestCase):
    def test_unpriced_products_never_appear_when_a_page_ends_on_a_priced_row(self):
        seen = collect_all_pages(naive_list_products, create_catalog(CATALOG), page_size=3)
        self.assertEqual(seen, [8, 3, 5, 1, 10, 6])
        self.assertTrue(UNPRICED_IDS.isdisjoint(seen))

    def test_page_after_one_ending_inside_the_unpriced_block_is_empty(self):
        connection = create_catalog(CATALOG)
        first = naive_list_products(connection, None, page_size=8)
        self.assertEqual(first.product_ids, [8, 3, 5, 1, 10, 6, 2, 4])
        second = naive_list_products(connection, first.next_cursor, page_size=8)
        self.assertEqual(second.product_ids, [])


class FixNullAwareCursor(unittest.TestCase):
    def test_every_product_is_listed_once_in_order_for_any_page_size(self):
        for page_size in range(1, 12):
            with self.subTest(page_size=page_size):
                seen = collect_all_pages(list_products, create_catalog(CATALOG), page_size)
                self.assertEqual(seen, EXPECTED_ORDER)

    def test_catalog_where_no_product_has_a_price(self):
        catalog = {1: None, 2: None, 3: None, 4: None}
        seen = collect_all_pages(list_products, create_catalog(catalog), page_size=3)
        self.assertEqual(seen, [1, 2, 3, 4])

    def test_catalog_where_every_product_has_a_price(self):
        catalog = {1: 50, 2: 10, 3: 30}
        seen = collect_all_pages(list_products, create_catalog(catalog), page_size=2)
        self.assertEqual(seen, [2, 3, 1])

    def test_empty_catalog_returns_one_empty_page(self):
        page = list_products(create_catalog({}), None)
        self.assertEqual(page.product_ids, [])
        self.assertIsNone(page.next_cursor)

    def test_cursor_inside_the_unpriced_block_records_no_price(self):
        connection = create_catalog(CATALOG)
        first = list_products(connection, None, page_size=7)
        self.assertIsNone(first.next_cursor.price)
        self.assertEqual(first.next_cursor.product_id, 2)

    def test_product_added_later_without_a_price_is_still_reached(self):
        connection = create_catalog(CATALOG)
        first = list_products(connection, None, page_size=3)
        connection.execute("INSERT INTO products (id, price) VALUES (11, NULL)")
        seen = list(first.product_ids)
        cursor = first.next_cursor
        while cursor is not None:
            page = list_products(connection, cursor, 3)
            seen.extend(page.product_ids)
            cursor = page.next_cursor
        self.assertEqual(seen, EXPECTED_ORDER + [11])


if __name__ == "__main__":
    unittest.main()
