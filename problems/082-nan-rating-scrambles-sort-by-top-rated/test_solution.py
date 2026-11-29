import math
import unittest

from solution import (Product, average_rating, clean_rating, is_sorted_by_rating,
                      naive_top_rated, top_rated)


def rated(product_id: int, rating: float, reviews: int = 10) -> Product:
    """A product whose reviews average exactly ``rating``."""
    return Product(product_id, f"product-{product_id}", rating * reviews, reviews)


def unrated(product_id: int) -> Product:
    """A brand-new product with no reviews yet."""
    return Product(product_id, f"product-{product_id}", 0.0, 0)


def catalogue_page() -> list[Product]:
    """Listing order as it comes from the database (by product id)."""
    return [rated(1, 3.0), rated(2, 1.0), unrated(3), rated(4, 4.9),
            rated(5, 2.0), rated(6, 4.5)]


def ids(products: list[Product]) -> list[int]:
    return [product.product_id for product in products]


class ReproduceProblem(unittest.TestCase):
    def test_one_unrated_product_breaks_the_order(self):
        listing = naive_top_rated(catalogue_page())
        self.assertFalse(is_sorted_by_rating(listing))

    def test_one_star_product_is_listed_above_the_best_product(self):
        listing = naive_top_rated(catalogue_page())
        self.assertEqual(ids(listing), [1, 2, 3, 4, 6, 5])

    def test_without_the_nan_the_naive_sort_was_fine(self):
        products = [product for product in catalogue_page() if product.review_count]
        self.assertTrue(is_sorted_by_rating(naive_top_rated(products)))


class FixTotalOrderSort(unittest.TestCase):
    def test_listing_is_sorted_highest_first(self):
        self.assertEqual(ids(top_rated(catalogue_page())), [4, 6, 1, 5, 2, 3])

    def test_unrated_products_go_last(self):
        listing = top_rated([unrated(9), rated(1, 1.0), unrated(8)])
        self.assertEqual(ids(listing), [1, 8, 9])

    def test_order_does_not_depend_on_input_order(self):
        forwards = top_rated(catalogue_page())
        backwards = top_rated(list(reversed(catalogue_page())))
        self.assertEqual(ids(forwards), ids(backwards))

    def test_ties_prefer_more_reviews_then_lower_id(self):
        listing = top_rated([rated(7, 4.0, reviews=3), rated(5, 4.0, reviews=50),
                             rated(6, 4.0, reviews=3)])
        self.assertEqual(ids(listing), [5, 6, 7])

    def test_nan_and_infinity_are_treated_as_no_rating(self):
        self.assertIsNone(clean_rating(math.nan))
        self.assertIsNone(clean_rating(math.inf))

    def test_out_of_range_rating_is_treated_as_no_rating(self):
        corrupted = Product(1, "corrupted", 600.0, 10)
        self.assertIsNone(average_rating(corrupted))

    def test_valid_rating_is_kept(self):
        self.assertEqual(clean_rating(4.25), 4.25)


if __name__ == "__main__":
    unittest.main()
