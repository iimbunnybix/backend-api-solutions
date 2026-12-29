import random
import unittest
from decimal import Decimal

from solution import (InvoiceLine, invoice_tax, line_tax, naive_line_tax,
                      processor_invoice_tax, random_invoice, reconcile, to_decimal)

SEED = 142
INVOICE_COUNT = 10_000
MAX_LINES = 5
MAX_PRICE_CENTS = 20_000


def nightly_invoices() -> list[list[InvoiceLine]]:
    """Seeded batch of invoices like one night of billing."""
    rng = random.Random(SEED)
    return [random_invoice(rng, MAX_LINES, MAX_PRICE_CENTS) for _ in range(INVOICE_COUNT)]


def lines(*prices: str) -> list[InvoiceLine]:
    """Invoice lines from price strings."""
    return [InvoiceLine(Decimal(price)) for price in prices]


class ReproduceProblem(unittest.TestCase):
    def test_half_cent_tax_rounds_down_to_the_even_cent(self):
        # 31.80 * 7.5% = 2.385; banker's rounding picks the even cent, 2.38
        self.assertEqual(naive_line_tax(Decimal("31.80")), Decimal("2.38"))

    def test_naive_tax_disagrees_with_the_processor(self):
        invoice = lines("31.80")
        self.assertNotEqual(invoice_tax(invoice, naive_line_tax), processor_invoice_tax(invoice))

    def test_nightly_reconciliation_flags_354_invoices(self):
        result = reconcile(nightly_invoices(), naive_line_tax)
        self.assertEqual(result.mismatched_invoices, 354)
        self.assertEqual(result.total_difference, Decimal("3.63"))

    def test_half_cent_rounds_up_only_when_the_upper_cent_is_even(self):
        self.assertEqual(naive_line_tax(Decimal("31.40")), Decimal("2.36"))  # 2.355


class FixRoundsHalfUp(unittest.TestCase):
    def test_half_cent_tax_rounds_up(self):
        self.assertEqual(line_tax(Decimal("31.80")), Decimal("2.39"))

    def test_small_half_cent_tax_rounds_up(self):
        self.assertEqual(line_tax(Decimal("0.60")), Decimal("0.05"))  # 0.045

    def test_less_than_half_a_cent_rounds_down(self):
        self.assertEqual(line_tax(Decimal("0.06")), Decimal("0.00"))  # 0.0045

    def test_more_than_half_a_cent_rounds_up(self):
        self.assertEqual(line_tax(Decimal("1.01")), Decimal("0.08"))  # 0.07575

    def test_exact_cent_amount_is_unchanged(self):
        self.assertEqual(line_tax(Decimal("2.00")), Decimal("0.15"))

    def test_refund_tax_mirrors_the_charge(self):
        self.assertEqual(line_tax(Decimal("-31.80")), -line_tax(Decimal("31.80")))

    def test_refund_matches_the_processor(self):
        invoice = lines("-31.80", "-0.60")
        self.assertEqual(invoice_tax(invoice, line_tax), processor_invoice_tax(invoice))

    def test_nightly_reconciliation_has_no_mismatches(self):
        result = reconcile(nightly_invoices(), line_tax)
        self.assertEqual(result.mismatched_invoices, 0)
        self.assertEqual(result.total_difference, Decimal("0.00"))


class FixRejectsFloats(unittest.TestCase):
    def test_float_amount_is_refused(self):
        with self.assertRaises(TypeError):
            to_decimal(31.8)

    def test_string_amount_is_parsed_exactly(self):
        self.assertEqual(to_decimal("31.80"), Decimal("31.80"))


if __name__ == "__main__":
    unittest.main()
