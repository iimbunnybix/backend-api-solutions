"""Round invoice tax half-up, like the payment processor, instead of half-even.

The billing service computed each line's tax with Decimal and rounded it with
`Decimal.quantize(CENT)`. quantize uses the context's default rounding mode,
ROUND_HALF_EVEN ("banker's rounding"), so an exact half cent goes to the even
cent: 2.345 becomes 2.34 but 2.355 becomes 2.36. The payment processor and the
tax rules round half cents up, so about half of all half-cent lines differed by
one cent and the nightly reconciliation flagged those invoices.

The fix names the rounding mode explicitly (ROUND_HALF_UP) at the one place a
line amount is rounded, and only accepts amounts as strings or Decimals so no
float error sneaks in before rounding.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable

CENT = Decimal("0.01")
CENTS_PER_UNIT = 100
TAX_RATE = Decimal("0.075")  # 7.5% sales tax
# The same rate as an integer fraction, for the processor's integer arithmetic.
TAX_RATE_NUMERATOR = 75
TAX_RATE_DENOMINATOR = 1000

TaxFunction = Callable[[Decimal], Decimal]


@dataclass(frozen=True)
class InvoiceLine:
    """One invoice line; price is the pre-tax line amount."""
    price: Decimal


def to_decimal(amount: str | Decimal) -> Decimal:
    """Parse an amount; floats are refused because they are already inexact."""
    if isinstance(amount, float):
        raise TypeError("amounts must be strings or Decimal, not float")
    return Decimal(amount)


def naive_line_tax(price: Decimal) -> Decimal:
    """Original: quantize without a mode, which means banker's rounding."""
    return (price * TAX_RATE).quantize(CENT)


def line_tax(price: Decimal) -> Decimal:
    """Fixed: round half a cent away from zero, as the processor does."""
    # ROUND_HALF_UP is symmetric for negatives: a refund of -2.345 becomes
    # -2.35, the exact mirror of the original charge.
    return (price * TAX_RATE).quantize(CENT, rounding=ROUND_HALF_UP)


def invoice_tax(lines: list[InvoiceLine], tax_function: TaxFunction) -> Decimal:
    """Total tax: each line is rounded once, then the rounded lines are summed."""
    total = Decimal("0.00")
    for line in lines:
        total += tax_function(line.price)
    return total


def processor_line_tax_cents(price_cents: int) -> int:
    """The processor's reference: integer cents, half-up, no Decimal at all."""
    scaled = abs(price_cents) * TAX_RATE_NUMERATOR
    # Adding half the denominator before integer division rounds half up.
    cents = (scaled + TAX_RATE_DENOMINATOR // 2) // TAX_RATE_DENOMINATOR
    return cents if price_cents >= 0 else -cents


def processor_invoice_tax(lines: list[InvoiceLine]) -> Decimal:
    """Tax the processor charges for an invoice, as a Decimal amount."""
    total_cents = 0
    for line in lines:
        price_cents = int(line.price * CENTS_PER_UNIT)
        total_cents += processor_line_tax_cents(price_cents)
    return Decimal(total_cents) / CENTS_PER_UNIT


def random_invoice(rng: random.Random, max_lines: int, max_price_cents: int) -> list[InvoiceLine]:
    """An invoice with 1..max_lines lines priced between 1.00 and the maximum."""
    lines = []
    for _ in range(rng.randint(1, max_lines)):
        price_cents = rng.randint(CENTS_PER_UNIT, max_price_cents)
        lines.append(InvoiceLine(Decimal(price_cents) / CENTS_PER_UNIT))
    return lines


@dataclass(frozen=True)
class ReconciliationResult:
    """How many invoices disagreed with the processor, and by how much in total."""
    invoices: int
    mismatched_invoices: int
    total_difference: Decimal


def reconcile(invoices: list[list[InvoiceLine]], tax_function: TaxFunction) -> ReconciliationResult:
    """Compare our tax with the processor's for every invoice."""
    mismatched = 0
    difference = Decimal("0.00")
    for lines in invoices:
        ours = invoice_tax(lines, tax_function)
        theirs = processor_invoice_tax(lines)
        if ours != theirs:
            mismatched += 1
            difference += theirs - ours
    return ReconciliationResult(len(invoices), mismatched, difference)
