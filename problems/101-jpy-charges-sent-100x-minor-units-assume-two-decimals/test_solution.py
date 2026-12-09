import unittest
from decimal import Decimal

from solution import AmountError, from_minor_units, naive_to_minor_units, to_minor_units


class ReproduceProblem(unittest.TestCase):
    def test_yen_charge_is_sent_one_hundred_times_too_large(self):
        self.assertEqual(naive_to_minor_units("500", "JPY"), 50_000)

    def test_kuwaiti_dinar_charge_is_sent_ten_times_too_small(self):
        self.assertEqual(naive_to_minor_units("1.250", "KWD"), 125)

    def test_fractional_yen_is_silently_accepted(self):
        self.assertEqual(naive_to_minor_units("10.5", "JPY"), 1_050)


class FixWithCurrencyExponents(unittest.TestCase):
    def test_dollars_are_converted_to_cents(self):
        self.assertEqual(to_minor_units("19.99", "USD"), 1_999)

    def test_yen_has_no_minor_unit(self):
        self.assertEqual(to_minor_units("500", "JPY"), 500)

    def test_dinar_uses_three_decimal_places(self):
        self.assertEqual(to_minor_units("1.250", "KWD"), 1_250)
        self.assertEqual(to_minor_units("2.5", "BHD"), 2_500)

    def test_currency_code_is_case_insensitive(self):
        self.assertEqual(to_minor_units("5", "jpy"), 5)

    def test_more_decimals_than_currency_allows_is_rejected(self):
        with self.assertRaises(AmountError):
            to_minor_units("10.5", "JPY")
        with self.assertRaises(AmountError):
            to_minor_units("1.999", "USD")

    def test_trailing_zeros_beyond_exponent_are_fine(self):
        self.assertEqual(to_minor_units("500.00", "JPY"), 500)

    def test_unknown_currency_is_rejected_not_guessed(self):
        with self.assertRaises(AmountError):
            to_minor_units("10", "XYZ")

    def test_non_numbers_and_non_positive_amounts_are_rejected(self):
        for bad in ["abc", "NaN", "Infinity", "0", "-5"]:
            with self.subTest(amount=bad):
                with self.assertRaises(AmountError):
                    to_minor_units(bad, "USD")

    def test_no_float_rounding_on_large_amounts(self):
        self.assertEqual(to_minor_units("12345678901234.57", "USD"), 1_234_567_890_123_457)

    def test_round_trip_back_to_decimal(self):
        self.assertEqual(from_minor_units(1_250, "KWD"), Decimal("1.250"))
        self.assertEqual(from_minor_units(500, "JPY"), Decimal("500"))


if __name__ == "__main__":
    unittest.main()
