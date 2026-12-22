import unittest

from solution import (
    NaiveCache,
    ProductDatabase,
    ResultCache,
    is_one_shot_iterator,
    list_products,
    materialize,
    naive_list_products,
)

LAMPS = "lamps"


def sample_database() -> ProductDatabase:
    return ProductDatabase([
        {"sku": "L-1", "name": "Desk lamp", "category": LAMPS},
        {"sku": "S-1", "name": "Sofa", "category": "sofas"},
        {"sku": "L-2", "name": "Floor lamp", "category": LAMPS},
        {"sku": "L-3", "name": "Wall lamp", "category": LAMPS},
    ])


EXPECTED_LAMPS = {
    "total": 3,
    "items": [
        {"sku": "L-1", "name": "Desk lamp"},
        {"sku": "L-2", "name": "Floor lamp"},
        {"sku": "L-3", "name": "Wall lamp"},
    ],
}


class ReproduceProblem(unittest.TestCase):
    def test_first_visitor_sees_a_total_but_no_items(self):
        cache = NaiveCache(sample_database().stream_products)
        self.assertEqual(naive_list_products(cache, LAMPS), {"total": 3, "items": []})

    def test_later_visitors_see_nothing_at_all(self):
        cache = NaiveCache(sample_database().stream_products)
        naive_list_products(cache, LAMPS)
        self.assertEqual(naive_list_products(cache, LAMPS), {"total": 0, "items": []})


class FixMaterializedResults(unittest.TestCase):
    def test_first_visitor_sees_every_product(self):
        cache = ResultCache(sample_database().stream_products)
        self.assertEqual(list_products(cache, LAMPS), EXPECTED_LAMPS)

    def test_later_visitors_get_the_same_products_from_the_cache(self):
        database = sample_database()
        cache = ResultCache(database.stream_products)
        list_products(cache, LAMPS)
        self.assertEqual(list_products(cache, LAMPS), EXPECTED_LAMPS)
        self.assertEqual(database.query_count, 1)

    def test_empty_category_is_cached_as_empty(self):
        database = sample_database()
        cache = ResultCache(database.stream_products)
        list_products(cache, "beds")
        self.assertEqual(list_products(cache, "beds"), {"total": 0, "items": []})
        self.assertEqual(database.query_count, 1)

    def test_cached_rows_cannot_be_changed_by_one_request(self):
        cache = ResultCache(sample_database().stream_products)
        rows = cache.get(LAMPS)
        with self.assertRaises(AttributeError):
            rows.append({"sku": "X"})


class FixCacheRefusesGenerators(unittest.TestCase):
    def test_storing_a_generator_raises(self):
        cache = ResultCache(sample_database().stream_products)
        with self.assertRaises(TypeError):
            cache.put(LAMPS, sample_database().stream_products(LAMPS))

    def test_generator_is_detected_as_one_shot(self):
        self.assertTrue(is_one_shot_iterator(sample_database().stream_products(LAMPS)))

    def test_list_and_tuple_are_reusable(self):
        self.assertFalse(is_one_shot_iterator([]))
        self.assertFalse(is_one_shot_iterator(materialize(iter([]))))


if __name__ == "__main__":
    unittest.main()
