import unittest

from solution import CountingDatabase, InMemoryCache, cached_get, naive_cached_get

PAGE_VIEWS = 100


def make_store():
    """A cache and a database holding in-stock, sold-out and empty values."""
    database = CountingDatabase({
        "stock:in-stock-sku": 12,
        "stock:sold-out-sku": 0,
        "reviews:new-sku": [],
        "description:draft-sku": "",
        "featured:old-sku": False,
    })
    return InMemoryCache(), database


def view_many_times(getter, cache, database, key):
    """Simulate PAGE_VIEWS requests and return the last value seen."""
    value = None
    for _ in range(PAGE_VIEWS):
        value = getter(cache, key, database.load)
    return value


class ReproduceProblem(unittest.TestCase):
    def test_sold_out_stock_queries_database_on_every_view(self):
        cache, database = make_store()
        value = view_many_times(naive_cached_get, cache, database, "stock:sold-out-sku")
        self.assertEqual(value, 0)
        self.assertEqual(database.query_count, PAGE_VIEWS)

    def test_in_stock_item_is_cached_normally(self):
        cache, database = make_store()
        view_many_times(naive_cached_get, cache, database, "stock:in-stock-sku")
        self.assertEqual(database.query_count, 1)

    def test_empty_review_list_is_never_served_from_cache(self):
        cache, database = make_store()
        view_many_times(naive_cached_get, cache, database, "reviews:new-sku")
        self.assertEqual(database.query_count, PAGE_VIEWS)


class FixSentinelLookup(unittest.TestCase):
    def test_sold_out_stock_queries_database_once(self):
        cache, database = make_store()
        value = view_many_times(cached_get, cache, database, "stock:sold-out-sku")
        self.assertEqual(value, 0)
        self.assertEqual(database.query_count, 1)

    def test_every_falsy_value_is_a_cache_hit(self):
        for key in ["reviews:new-sku", "description:draft-sku", "featured:old-sku"]:
            with self.subTest(key=key):
                cache, database = make_store()
                view_many_times(cached_get, cache, database, key)
                self.assertEqual(database.query_count, 1)

    def test_missing_row_cached_as_none_is_a_hit(self):
        cache, database = make_store()
        value = view_many_times(cached_get, cache, database, "stock:unknown-sku")
        self.assertIsNone(value)
        self.assertEqual(database.query_count, 1)

    def test_truthy_values_still_return_cached_value(self):
        cache, database = make_store()
        self.assertEqual(cached_get(cache, "stock:in-stock-sku", database.load), 12)
        self.assertEqual(cached_get(cache, "stock:in-stock-sku", database.load), 12)
        self.assertEqual(database.query_count, 1)

    def test_cached_zero_is_returned_as_zero_not_reloaded_value(self):
        cache, database = make_store()
        cache.set("stock:in-stock-sku", 0)
        self.assertEqual(cached_get(cache, "stock:in-stock-sku", database.load), 0)
        self.assertEqual(database.query_count, 0)


if __name__ == "__main__":
    unittest.main()
