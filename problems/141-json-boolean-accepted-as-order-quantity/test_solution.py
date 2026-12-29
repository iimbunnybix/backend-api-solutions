import json
import unittest

from solution import (MAX_QUANTITY, OrderLine, ValidationError, naive_parse_order_line,
                      parse_order_line, validate_quantity)


def order_body(quantity: object, sku: object = "KETTLE-RED") -> str:
    """JSON request body for one order line."""
    return json.dumps({"sku": sku, "quantity": quantity})


class ReproduceProblem(unittest.TestCase):
    def test_true_quantity_creates_an_order_for_one_unit(self):
        line = naive_parse_order_line('{"sku": "KETTLE-RED", "quantity": true}')
        self.assertEqual(line, OrderLine("KETTLE-RED", 1))

    def test_false_quantity_creates_an_order_for_zero_units(self):
        line = naive_parse_order_line('{"sku": "KETTLE-RED", "quantity": false}')
        self.assertEqual(line.quantity, 0)

    def test_bool_is_an_int_in_python(self):
        self.assertTrue(isinstance(True, int))


class FixRejectsNonIntegers(unittest.TestCase):
    def assert_rejected(self, quantity: object, expected_type: str) -> None:
        with self.assertRaises(ValidationError) as context:
            parse_order_line(order_body(quantity))
        self.assertEqual(context.exception.field_name, "quantity")
        self.assertIn(f"got {expected_type}", str(context.exception))

    def test_true_is_rejected(self):
        self.assert_rejected(True, "boolean")

    def test_false_is_rejected(self):
        self.assert_rejected(False, "boolean")

    def test_float_with_zero_fraction_is_rejected(self):
        self.assert_rejected(2.0, "number")

    def test_numeric_string_is_rejected(self):
        self.assert_rejected("2", "string")

    def test_null_is_rejected(self):
        self.assert_rejected(None, "null")

    def test_missing_quantity_is_rejected(self):
        with self.assertRaises(ValidationError):
            parse_order_line('{"sku": "KETTLE-RED"}')

    def test_array_body_is_rejected(self):
        with self.assertRaises(ValidationError) as context:
            parse_order_line("[1, 2]")
        self.assertEqual(context.exception.field_name, "body")


class FixEnforcesRange(unittest.TestCase):
    def test_zero_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_quantity(0)

    def test_negative_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_quantity(-3)

    def test_above_maximum_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_quantity(MAX_QUANTITY + 1)

    def test_minimum_and_maximum_are_accepted(self):
        self.assertEqual(validate_quantity(1), 1)
        self.assertEqual(validate_quantity(MAX_QUANTITY), MAX_QUANTITY)

    def test_valid_order_line_is_parsed(self):
        self.assertEqual(parse_order_line(order_body(3)), OrderLine("KETTLE-RED", 3))

    def test_empty_sku_is_rejected(self):
        with self.assertRaises(ValidationError) as context:
            parse_order_line(order_body(3, sku=" "))
        self.assertEqual(context.exception.field_name, "sku")


if __name__ == "__main__":
    unittest.main()
