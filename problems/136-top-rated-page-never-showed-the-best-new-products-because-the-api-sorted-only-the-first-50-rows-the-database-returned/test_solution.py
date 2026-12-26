import random
import unittest

from solution import (TOP_RATED_PAGE_SIZE, Product, ProductTable, naive_top_rated,
                      top_rated)

CATEGORY = "headphones"
CATALOG_SIZE = 500
OLD_PRODUCTS = 300


def build_catalog() -> list[Product]:
    """300 older products rated 3.0-4.5, then 200 newer, better ones rated 4.0-5.0.

    Ratings are rounded to one decimal, so many products share a rating.
    """
    rng = random.Random(42)
    products = []
    for product_id in range(1, CATALOG_SIZE + 1):
        if product_id <= OLD_PRODUCTS:
            rating = round(rng.uniform(3.0, 4.5), 1)
        else:
            rating = round(rng.uniform(4.0, 5.0), 1)
        products.append(Product(product_id, CATEGORY, rating))
    return products


def true_top(products: list[Product], count: int) -> list[Product]:
    """The answer computed by brute force over the whole catalog."""
    return sorted(products, key=lambda row: (-row.rating, row.product_id))[:count]


class ReproduceProblem(unittest.TestCase):
    def setUp(self):
        self.catalog = build_catalog()
        self.table = ProductTable(self.catalog)

    def test_naive_page_contains_only_old_products(self):
        page = naive_top_rated(self.table, CATEGORY)
        self.assertTrue(all(row.product_id <= 50 for row in page))

    def test_none_of_the_real_top_ten_is_shown(self):
        shown = {row.product_id for row in naive_top_rated(self.table, CATEGORY)}
        best = {row.product_id for row in true_top(self.catalog, TOP_RATED_PAGE_SIZE)}
        self.assertEqual(shown & best, set())

    def test_best_shown_rating_is_below_the_real_best(self):
        shown = naive_top_rated(self.table, CATEGORY)
        self.assertEqual(shown[0].rating, 4.5)
        self.assertEqual(true_top(self.catalog, 1)[0].rating, 5.0)


class FixSortsBeforeLimiting(unittest.TestCase):
    def setUp(self):
        self.catalog = build_catalog()
        self.table = ProductTable(self.catalog)

    def test_first_page_matches_the_brute_force_answer(self):
        self.assertEqual(top_rated(self.table, CATEGORY),
                         true_top(self.catalog, TOP_RATED_PAGE_SIZE))

    def test_result_does_not_depend_on_storage_order(self):
        shuffled = list(self.catalog)
        random.Random(1).shuffle(shuffled)
        self.assertEqual(top_rated(ProductTable(shuffled), CATEGORY),
                         top_rated(self.table, CATEGORY))

    def test_pages_never_repeat_or_skip_products_with_equal_ratings(self):
        seen = []
        for page in range(1, CATALOG_SIZE // TOP_RATED_PAGE_SIZE + 1):
            seen.extend(row.product_id for row in top_rated(self.table, CATEGORY, page))
        self.assertEqual(len(seen), CATALOG_SIZE)
        self.assertEqual(len(set(seen)), CATALOG_SIZE)

    def test_equal_ratings_are_ordered_by_product_id(self):
        table = ProductTable([Product(9, CATEGORY, 4.8), Product(3, CATEGORY, 4.8)])
        self.assertEqual([row.product_id for row in top_rated(table, CATEGORY)], [3, 9])

    def test_other_categories_are_excluded(self):
        table = ProductTable([Product(1, "speakers", 5.0), Product(2, CATEGORY, 3.0)])
        self.assertEqual(top_rated(table, CATEGORY), [Product(2, CATEGORY, 3.0)])

    def test_page_past_the_end_is_empty(self):
        self.assertEqual(top_rated(self.table, CATEGORY, page=999), [])

    def test_page_zero_is_rejected(self):
        with self.assertRaises(ValueError):
            top_rated(self.table, CATEGORY, page=0)


if __name__ == "__main__":
    unittest.main()
