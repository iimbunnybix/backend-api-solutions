import unittest

from solution import ImportRow, naive_import, open_database, safe_import, stock_by_sku

WAREHOUSE = "PUNE-1"


def seeded_catalog():
    """A catalog where LAMP and DESK already exist from last week's import."""
    connection = open_database()
    connection.executemany("INSERT INTO products (sku, name) VALUES (?, ?)",
                           [("LAMP", "Desk lamp"), ("DESK", "Standing desk")])
    return connection


def todays_feed() -> list[ImportRow]:
    """Two known SKUs mixed with two new ones, as suppliers send them."""
    return [
        ImportRow("LAMP", "Desk lamp", WAREHOUSE, 5),
        ImportRow("CHAIR", "Office chair", WAREHOUSE, 7),
        ImportRow("DESK", "Standing desk", WAREHOUSE, 2),
        ImportRow("MAT", "Floor mat", WAREHOUSE, 9),
    ]


EXPECTED_STOCK = {"CHAIR": 7, "DESK": 2, "LAMP": 5, "MAT": 9}


class ReproduceProblem(unittest.TestCase):
    def test_existing_skus_shift_quantities_onto_the_wrong_products(self):
        connection = seeded_catalog()
        naive_import(connection, todays_feed())
        # LAMP's 5 landed on CHAIR, CHAIR's 7 landed on MAT.
        self.assertEqual(stock_by_sku(connection, WAREHOUSE), {"CHAIR": 5, "MAT": 7})

    def test_rows_past_the_returned_ids_are_silently_dropped(self):
        connection = seeded_catalog()
        naive_import(connection, todays_feed())
        stock = stock_by_sku(connection, WAREHOUSE)
        self.assertNotIn("LAMP", stock)
        self.assertNotIn("DESK", stock)

    def test_naive_import_is_correct_only_when_every_sku_is_new(self):
        connection = open_database()
        naive_import(connection, todays_feed())
        self.assertEqual(stock_by_sku(connection, WAREHOUSE), EXPECTED_STOCK)


class FixJoinBySku(unittest.TestCase):
    def test_mixed_new_and_existing_skus_get_their_own_quantities(self):
        connection = seeded_catalog()
        safe_import(connection, todays_feed())
        self.assertEqual(stock_by_sku(connection, WAREHOUSE), EXPECTED_STOCK)

    def test_existing_products_keep_their_original_ids(self):
        connection = seeded_catalog()
        id_by_sku = safe_import(connection, todays_feed())
        self.assertEqual((id_by_sku["LAMP"], id_by_sku["DESK"]), (1, 2))

    def test_new_products_are_created_once(self):
        connection = seeded_catalog()
        safe_import(connection, todays_feed())
        count = connection.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        self.assertEqual(count, 4)

    def test_batch_where_every_sku_already_exists_still_writes_stock(self):
        connection = seeded_catalog()
        safe_import(connection, [ImportRow("DESK", "Standing desk", WAREHOUSE, 3)])
        self.assertEqual(stock_by_sku(connection, WAREHOUSE), {"DESK": 3})

    def test_reimporting_the_same_feed_updates_quantities_in_place(self):
        connection = seeded_catalog()
        safe_import(connection, todays_feed())
        safe_import(connection, [ImportRow("MAT", "Floor mat", WAREHOUSE, 1)])
        self.assertEqual(stock_by_sku(connection, WAREHOUSE)["MAT"], 1)

    def test_duplicate_sku_in_one_batch_is_rejected_and_nothing_is_written(self):
        connection = seeded_catalog()
        feed = [ImportRow("MAT", "Floor mat", WAREHOUSE, 9),
                ImportRow("MAT", "Floor mat", WAREHOUSE, 4)]
        with self.assertRaises(ValueError):
            safe_import(connection, feed)
        self.assertEqual(stock_by_sku(connection, WAREHOUSE), {})

    def test_empty_batch_writes_nothing(self):
        connection = seeded_catalog()
        self.assertEqual(safe_import(connection, []), {})
        self.assertEqual(stock_by_sku(connection, WAREHOUSE), {})


if __name__ == "__main__":
    unittest.main()
