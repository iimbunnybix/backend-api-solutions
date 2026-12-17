import sqlite3
import unittest

from solution import (NAIVE_ON_DELETE, SAFE_ON_DELETE, CategoryInUse, UnknownCategory, count_products,
                      delete_category, move_products_and_delete, naive_delete_category,
                      open_shop_database, revenue_cents)

GARDEN = 1
OUTDOOR = 2
EMPTY_CATEGORY = 3
MISSING_CATEGORY = 99
GARDEN_PRODUCTS = 4
SALES_PER_PRODUCT = 25
PRICE_CENTS = 2000
# 4 products x 25 sales x 20.00, plus one outdoor sale of 20.00.
FULL_REVENUE_CENTS = 202_000


def shop(on_delete: str) -> sqlite3.Connection:
    """A shop with 100 garden sales and 1 outdoor sale."""
    connection = open_shop_database(on_delete)
    with connection:
        connection.executemany("INSERT INTO categories VALUES (?, ?)",
                               [(GARDEN, "Garden"), (OUTDOOR, "Outdoor"), (EMPTY_CATEGORY, "Old")])
        for product_id in range(1, GARDEN_PRODUCTS + 1):
            add_sold_product(connection, product_id, GARDEN, SALES_PER_PRODUCT)
        add_sold_product(connection, GARDEN_PRODUCTS + 1, OUTDOOR, sales=1)
    return connection


def add_sold_product(connection: sqlite3.Connection, product_id: int, category_id: int, sales: int) -> None:
    connection.execute("INSERT INTO products VALUES (?, ?, ?)", (product_id, category_id, f"product {product_id}"))
    for _ in range(sales):
        connection.execute("INSERT INTO sold_lines (product_id, amount_cents) VALUES (?, ?)",
                           (product_id, PRICE_CENTS))


class ShopTestCase(unittest.TestCase):
    on_delete = SAFE_ON_DELETE

    def setUp(self):
        self.connection = shop(self.on_delete)
        self.addCleanup(self.connection.close)


class ReproduceProblem(ShopTestCase):
    on_delete = NAIVE_ON_DELETE

    def test_deleting_one_category_erases_its_sales(self):
        self.assertEqual(revenue_cents(self.connection), FULL_REVENUE_CENTS)
        naive_delete_category(self.connection, GARDEN)
        self.assertEqual(count_products(self.connection, GARDEN), 0)
        self.assertEqual(revenue_cents(self.connection), PRICE_CENTS)

    def test_database_reports_only_one_deleted_row(self):
        self.assertEqual(naive_delete_category(self.connection, GARDEN), 1)


class FixRefuseToDeleteUsedCategory(ShopTestCase):
    def test_category_with_products_is_not_deleted(self):
        with self.assertRaisesRegex(CategoryInUse, "still has 4 products"):
            delete_category(self.connection, GARDEN)
        self.assertEqual(count_products(self.connection, GARDEN), GARDEN_PRODUCTS)
        self.assertEqual(revenue_cents(self.connection), FULL_REVENUE_CENTS)

    def test_empty_category_is_deleted(self):
        delete_category(self.connection, EMPTY_CATEGORY)
        with self.assertRaises(UnknownCategory):
            delete_category(self.connection, EMPTY_CATEGORY)

    def test_even_the_old_code_cannot_erase_sales_with_the_new_schema(self):
        with self.assertRaises(sqlite3.IntegrityError):
            naive_delete_category(self.connection, GARDEN)
        self.assertEqual(revenue_cents(self.connection), FULL_REVENUE_CENTS)


class FixMoveProductsFirst(ShopTestCase):
    def test_products_and_sales_survive_the_move(self):
        move_products_and_delete(self.connection, GARDEN, OUTDOOR)
        self.assertEqual(count_products(self.connection, OUTDOOR), GARDEN_PRODUCTS + 1)
        self.assertEqual(revenue_cents(self.connection), FULL_REVENUE_CENTS)
        with self.assertRaises(UnknownCategory):
            delete_category(self.connection, GARDEN)

    def test_moving_to_a_missing_category_changes_nothing(self):
        with self.assertRaises(sqlite3.IntegrityError):
            move_products_and_delete(self.connection, GARDEN, MISSING_CATEGORY)
        self.assertEqual(count_products(self.connection, GARDEN), GARDEN_PRODUCTS)

    def test_moving_a_missing_category_is_an_error(self):
        with self.assertRaises(UnknownCategory):
            move_products_and_delete(self.connection, MISSING_CATEGORY, OUTDOOR)

    def test_moving_to_the_same_category_is_refused(self):
        with self.assertRaises(ValueError):
            move_products_and_delete(self.connection, GARDEN, GARDEN)


if __name__ == "__main__":
    unittest.main()
