"""Check stock for a whole order, not line by line, so repeated products cannot oversell.

The checkout API received an order as a list of lines (sku, quantity). It checked
each line against the current stock and only then reserved everything. When the
same SKU appeared on two lines (a "buy again" button and a bundle both adding it),
each line passed the check on its own, and the order reserved more units than
existed, driving stock negative. The fix adds up quantities per SKU first, checks
the totals, and reserves all-or-nothing.
"""
from __future__ import annotations

from dataclasses import dataclass

MAX_QUANTITY_PER_LINE = 1000   # sanity limit for a single cart line


@dataclass(frozen=True)
class OrderLine:
    sku: str
    quantity: int


class OutOfStock(Exception):
    """Maps to HTTP 409: the order asks for more units than are available."""


class InvalidOrder(ValueError):
    """Maps to HTTP 400: the order itself is malformed."""


class Inventory:
    """In-memory stand-in for the stock table: sku -> units on hand."""

    def __init__(self, stock: dict[str, int]) -> None:
        self.stock = dict(stock)

    def available(self, sku: str) -> int:
        return self.stock.get(sku, 0)

    def take(self, sku: str, quantity: int) -> None:
        self.stock[sku] = self.available(sku) - quantity


def naive_reserve(inventory: Inventory, lines: list[OrderLine]) -> None:
    """Original code: every line is checked against the untouched stock level."""
    for line in lines:
        # The bug: a second line for the same SKU sees the same stock as the
        # first line, because nothing has been taken yet.
        if line.quantity > inventory.available(line.sku):
            raise OutOfStock(line.sku)
    for line in lines:
        inventory.take(line.sku, line.quantity)


def validate_line(line: OrderLine) -> None:
    """Reject zero, negative and absurd quantities before they reach the stock math."""
    if line.quantity < 1:
        raise InvalidOrder(f"quantity for {line.sku!r} must be at least 1")
    if line.quantity > MAX_QUANTITY_PER_LINE:
        raise InvalidOrder(f"quantity for {line.sku!r} is above {MAX_QUANTITY_PER_LINE}")


def total_quantity_per_sku(lines: list[OrderLine]) -> dict[str, int]:
    """Add up every line for the same SKU: that total is what the order really needs."""
    totals: dict[str, int] = {}
    for line in lines:
        validate_line(line)
        totals[line.sku] = totals.get(line.sku, 0) + line.quantity
    return totals


def find_shortages(inventory: Inventory, totals: dict[str, int]) -> dict[str, int]:
    """Return sku -> missing units for every SKU the order cannot be filled for."""
    shortages: dict[str, int] = {}
    for sku, wanted in totals.items():
        missing = wanted - inventory.available(sku)
        if missing > 0:
            shortages[sku] = missing
    return shortages


def reserve(inventory: Inventory, lines: list[OrderLine]) -> dict[str, int]:
    """Reserve the whole order or nothing; return the units taken per SKU.

    In a real database this runs in one transaction, ideally as
    UPDATE stock SET units = units - :total WHERE sku = :sku AND units >= :total,
    so a concurrent order cannot slip in between the check and the update.
    """
    if not lines:
        raise InvalidOrder("order has no lines")
    totals = total_quantity_per_sku(lines)
    shortages = find_shortages(inventory, totals)
    if shortages:
        # Report every short SKU at once so the client can fix the cart in one go.
        raise OutOfStock(", ".join(f"{sku} short by {n}" for sku, n in sorted(shortages.items())))
    for sku, quantity in totals.items():
        inventory.take(sku, quantity)
    return totals
