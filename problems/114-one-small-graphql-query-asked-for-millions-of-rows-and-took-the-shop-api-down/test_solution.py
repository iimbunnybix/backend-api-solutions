import unittest

from solution import (DEFAULT_ITEMS_PER_LIST, MAX_QUERY_DEPTH, MAX_QUERY_ROWS, ListField,
                      QueryRejected, ShopDatabase, naive_run_query, run_query, worst_case_rows)


def nested_query(names: list[str], first: int | None) -> tuple[ListField, ...]:
    """Build names[0] { names[1] { ... } }, asking for `first` items at every level."""
    fields: tuple[ListField, ...] = ()
    for name in reversed(names):
        fields = (ListField(name, first, fields),)
    return fields


ABUSIVE_QUERY = nested_query(["customers", "orders", "items", "reviews"], first=20)
NORMAL_QUERY = (ListField("orders", 20, (ListField("items", 10),)),)


class ReproduceProblem(unittest.TestCase):
    def test_four_small_lists_load_168420_rows(self):
        database = ShopDatabase()
        naive_run_query(ABUSIVE_QUERY, database)
        self.assertEqual(database.rows_loaded, 168_420)

    def test_the_same_query_at_the_list_limit_asks_for_millions_of_rows(self):
        query = nested_query(["customers", "orders", "items", "reviews"], first=50)
        self.assertEqual(worst_case_rows(query), 6_377_550)


class FixQueryCost(unittest.TestCase):
    def test_abusive_query_is_rejected_before_any_row_is_loaded(self):
        database = ShopDatabase()
        with self.assertRaisesRegex(QueryRejected, "168420 rows"):
            run_query(ABUSIVE_QUERY, database)
        self.assertEqual(database.rows_loaded, 0)

    def test_normal_query_runs_and_its_price_matches_the_rows_loaded(self):
        database = ShopDatabase()
        self.assertEqual(run_query(NORMAL_QUERY, database), 220)
        self.assertEqual(database.rows_loaded, 220)

    def test_many_lists_side_by_side_are_added_up(self):
        # A depth limit alone would accept this query, which repeats one small list.
        repeated = tuple(ListField("orders", 50, (ListField("items", 50),)) for _ in range(4))
        self.assertEqual(worst_case_rows(repeated), 10_200)
        with self.assertRaises(QueryRejected):
            run_query(repeated, ShopDatabase())

    def test_list_without_a_size_is_priced_at_the_default_size(self):
        self.assertEqual(worst_case_rows((ListField("orders"),)), DEFAULT_ITEMS_PER_LIST)

    def test_query_exactly_at_the_budget_is_allowed(self):
        # 50 orders, each with 50 + 50 + 50 + 49 nested rows: 50 + 50 * 199 = 10,000.
        children = tuple(ListField("items", 50) for _ in range(3)) + (ListField("notes", 49),)
        query = (ListField("orders", 50, children),)
        self.assertEqual(worst_case_rows(query), MAX_QUERY_ROWS)
        self.assertEqual(run_query(query, ShopDatabase()), MAX_QUERY_ROWS)

    def test_empty_query_costs_nothing(self):
        self.assertEqual(run_query((), ShopDatabase()), 0)


class FixLimitsCannotBeTricked(unittest.TestCase):
    def test_negative_size_cannot_make_the_price_smaller(self):
        query = (ListField("orders", 50), ListField("orders", -50))
        with self.assertRaises(QueryRejected):
            run_query(query, ShopDatabase())

    def test_list_above_the_item_limit_is_rejected(self):
        with self.assertRaises(QueryRejected):
            run_query((ListField("orders", 51),), ShopDatabase())

    def test_deep_chain_of_single_items_is_rejected(self):
        allowed = nested_query(["friend"] * MAX_QUERY_DEPTH, first=1)
        too_deep = nested_query(["friend"] * (MAX_QUERY_DEPTH + 1), first=1)
        self.assertEqual(run_query(allowed, ShopDatabase()), MAX_QUERY_DEPTH)
        with self.assertRaisesRegex(QueryRejected, "deeper"):
            run_query(too_deep, ShopDatabase())


if __name__ == "__main__":
    unittest.main()
