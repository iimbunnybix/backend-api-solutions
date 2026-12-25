import unittest

from solution import (MAX_QUANTITY_PER_LINE, InvalidOrder, Inventory, OrderLine, OutOfStock,
                      naive_reserve, reserve)


def lamp_inventory(units: int = 3) -> Inventory:
    return Inventory({"lamp": units, "bulb": 10})


def two_lines_of_lamps() -> list[OrderLine]:
    """A 'buy again' line and a bundle line, both for the last lamps."""
    return [OrderLine("lamp", 2), OrderLine("bulb", 1), OrderLine("lamp", 2)]


class ReproduceProblem(unittest.TestCase):
    def test_repeated_sku_passes_the_per_line_check(self):
        inventory = lamp_inventory()
        naive_reserve(inventory, two_lines_of_lamps())   # no OutOfStock raised

    def test_stock_goes_negative_after_the_order(self):
        inventory = lamp_inventory()
        naive_reserve(inventory, two_lines_of_lamps())
        self.assertEqual(inventory.available("lamp"), -1)

    def test_single_line_for_the_same_total_is_rejected(self):
        inventory = lamp_inventory()
        with self.assertRaises(OutOfStock):
            naive_reserve(inventory, [OrderLine("lamp", 4)])


class FixChecksTotalsPerSku(unittest.TestCase):
    def test_repeated_sku_over_stock_is_rejected(self):
        with self.assertRaises(OutOfStock):
            reserve(lamp_inventory(), two_lines_of_lamps())

    def test_rejected_order_reserves_nothing(self):
        inventory = lamp_inventory()
        with self.assertRaises(OutOfStock):
            reserve(inventory, two_lines_of_lamps())
        self.assertEqual(inventory.stock, {"lamp": 3, "bulb": 10})

    def test_repeated_sku_within_stock_is_accepted_and_summed(self):
        inventory = lamp_inventory(units=4)
        taken = reserve(inventory, two_lines_of_lamps())
        self.assertEqual(taken, {"lamp": 4, "bulb": 1})
        self.assertEqual(inventory.available("lamp"), 0)

    def test_error_lists_every_short_sku(self):
        inventory = Inventory({"lamp": 1, "bulb": 0})
        with self.assertRaisesRegex(OutOfStock, "bulb short by 2, lamp short by 1"):
            reserve(inventory, [OrderLine("lamp", 2), OrderLine("bulb", 2)])

    def test_unknown_sku_counts_as_zero_stock(self):
        with self.assertRaises(OutOfStock):
            reserve(lamp_inventory(), [OrderLine("chair", 1)])


class FixRejectsMalformedOrders(unittest.TestCase):
    def test_negative_line_cannot_cancel_out_a_positive_one(self):
        # Without validation, lamp +5 and lamp -3 would sum to 2 and pass.
        with self.assertRaises(InvalidOrder):
            reserve(lamp_inventory(), [OrderLine("lamp", 5), OrderLine("lamp", -3)])

    def test_zero_quantity_is_rejected(self):
        with self.assertRaises(InvalidOrder):
            reserve(lamp_inventory(), [OrderLine("lamp", 0)])

    def test_huge_quantity_is_rejected(self):
        with self.assertRaises(InvalidOrder):
            reserve(lamp_inventory(), [OrderLine("lamp", MAX_QUANTITY_PER_LINE + 1)])

    def test_empty_order_is_rejected(self):
        with self.assertRaises(InvalidOrder):
            reserve(lamp_inventory(), [])


if __name__ == "__main__":
    unittest.main()
