import copy
import unittest

from solution import (InvalidPatch, LineItem, PatchConflict, Quote,
                      apply_patch, naive_apply_patch)


def make_quote() -> Quote:
    """A quote with four lines, as both sales reps first loaded it."""
    return Quote(items=[
        LineItem("li_1", "LAPTOP-14", 10),
        LineItem("li_2", "DOCK-USB-C", 10),
        LineItem("li_3", "MONITOR-27", 10),
        LineItem("li_4", "WARRANTY-3Y", 10),
    ])


def skus(quote: Quote) -> list[str]:
    return [item.sku for item in quote.items]


class ReproduceProblem(unittest.TestCase):
    def test_stale_index_removes_a_different_line(self):
        quote = make_quote()
        # Rep A removes the laptop (index 0) and saves first.
        naive_apply_patch(quote, [{"op": "remove", "path": "/items/0"}])
        # Rep B, on the old view, removes the monitor, which was index 2.
        naive_apply_patch(quote, [{"op": "remove", "path": "/items/2"}])
        # The monitor is still on the quote and the warranty is gone.
        self.assertEqual(skus(quote), ["DOCK-USB-C", "MONITOR-27"])

    def test_stale_index_changes_quantity_of_the_wrong_line(self):
        quote = make_quote()
        naive_apply_patch(quote, [{"op": "remove", "path": "/items/0"}])
        naive_apply_patch(quote, [{"op": "replace", "path": "/items/1/quantity", "value": 50}])
        # Rep B meant the dock (old index 1) but the monitor got 50 units.
        self.assertEqual(quote.items[1].sku, "MONITOR-27")
        self.assertEqual(quote.items[1].quantity, 50)


class FixApplyPatch(unittest.TestCase):
    def test_concurrent_removals_remove_exactly_the_chosen_lines(self):
        quote = make_quote()
        apply_patch(quote, [{"op": "remove", "path": "/items/li_1"}])
        apply_patch(quote, [{"op": "remove", "path": "/items/li_3"}])
        self.assertEqual(skus(quote), ["DOCK-USB-C", "WARRANTY-3Y"])

    def test_quantity_change_lands_on_the_chosen_line(self):
        quote = make_quote()
        apply_patch(quote, [{"op": "remove", "path": "/items/li_1"}])
        apply_patch(quote, [{"op": "replace", "path": "/items/li_2/quantity", "value": 50}])
        self.assertEqual([item.quantity for item in quote.items], [50, 10, 10])

    def test_editing_a_line_someone_else_removed_is_a_conflict(self):
        quote = make_quote()
        apply_patch(quote, [{"op": "remove", "path": "/items/li_2"}])
        with self.assertRaises(PatchConflict):
            apply_patch(quote, [{"op": "replace", "path": "/items/li_2/quantity", "value": 5}])

    def test_conflict_leaves_the_quote_unchanged(self):
        quote = make_quote()
        before = copy.deepcopy(quote)
        with self.assertRaises(PatchConflict):
            apply_patch(quote, [{"op": "remove", "path": "/items/li_1"},
                                {"op": "remove", "path": "/items/li_missing"}])
        self.assertEqual(quote, before)

    def test_successful_patch_bumps_the_version_once(self):
        quote = make_quote()
        apply_patch(quote, [{"op": "remove", "path": "/items/li_1"},
                            {"op": "remove", "path": "/items/li_4"}])
        self.assertEqual(quote.version, 2)

    def test_using_a_line_after_removing_it_is_rejected(self):
        quote = make_quote()
        with self.assertRaises(InvalidPatch):
            apply_patch(quote, [{"op": "remove", "path": "/items/li_1"},
                                {"op": "replace", "path": "/items/li_1/quantity", "value": 2}])

    def test_non_positive_or_boolean_quantity_is_rejected(self):
        for bad_value in [0, -3, True, "5"]:
            with self.subTest(value=bad_value):
                with self.assertRaises(InvalidPatch):
                    apply_patch(make_quote(), [{"op": "replace", "path": "/items/li_1/quantity",
                                                "value": bad_value}])

    def test_malformed_paths_and_ops_are_rejected(self):
        bad_operations = [
            {"op": "remove", "path": "/customer"},
            {"op": "remove", "path": "/items/"},
            {"op": "remove", "path": "/items/li_1/sku"},
            {"op": "move", "path": "/items/li_1"},
            {"op": "remove", "path": "/items/li_1/quantity"},
        ]
        for operation in bad_operations:
            with self.subTest(operation=operation):
                with self.assertRaises(InvalidPatch):
                    apply_patch(make_quote(), [operation])


if __name__ == "__main__":
    unittest.main()
