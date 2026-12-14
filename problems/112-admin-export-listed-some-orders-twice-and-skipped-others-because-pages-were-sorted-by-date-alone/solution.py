"""Page through orders with a unique sort order so no order is skipped or repeated.

The admin orders list used `ORDER BY order_date DESC LIMIT 50 OFFSET n`.
Hundreds of orders share each date, and SQL does not define the order of
rows with equal sort keys: each query may return ties in a different order
(here, because concurrent sequential scans start mid-table). So page 2 could
repeat rows from page 1 and some rows appeared on no page at all. The fix adds
the unique id as a tie-breaker, which makes the order total and every page
deterministic.
"""
from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

PAGE_SIZE = 50
ORDERS_PER_DAY = 300
DAYS = 10
FIRST_DAY = date(2026, 12, 1)

SortKey = Callable[["Order"], tuple]


@dataclass(frozen=True)
class Order:
    order_id: int
    order_date: date


def build_orders(days: int = DAYS, orders_per_day: int = ORDERS_PER_DAY) -> list[Order]:
    """Orders in insertion (physical) order; ids grow over time."""
    orders = []
    for day_index in range(days):
        for _ in range(orders_per_day):
            orders.append(Order(len(orders) + 1, FIRST_DAY + timedelta(days=day_index)))
    return orders


class OrdersTable:
    """A heap table whose sequential scans may start anywhere in the table.

    PostgreSQL's synchronize_seqscans lets a new scan join one already in
    progress and wrap around, so two identical queries can read rows in a
    different physical order. A stable sort then keeps that order for ties.
    """

    def __init__(self, orders: list[Order], seed: int):
        self.orders = orders
        self.scan_starts = random.Random(seed)

    def scan(self) -> list[Order]:
        """Read every row once, starting at a position this query cannot control."""
        if not self.orders:
            return []
        start = self.scan_starts.randrange(len(self.orders))
        return self.orders[start:] + self.orders[:start]

    def select_page(self, sort_key: SortKey, limit: int, offset: int) -> list[Order]:
        """ORDER BY <sort_key> LIMIT limit OFFSET offset."""
        rows = sorted(self.scan(), key=sort_key)
        return rows[offset:offset + limit]


def naive_sort_key(order: Order) -> tuple:
    """Original ORDER BY order_date DESC: many rows tie on the same date."""
    return (-order.order_date.toordinal(),)


def fixed_sort_key(order: Order) -> tuple:
    """ORDER BY order_date DESC, order_id DESC: the unique id breaks every tie."""
    return (-order.order_date.toordinal(), -order.order_id)


def fetch_all_pages(table: OrdersTable, sort_key: SortKey, page_size: int = PAGE_SIZE) -> list[int]:
    """Walk the list page by page like the admin export does; return ids in order seen."""
    seen_ids: list[int] = []
    offset = 0
    while True:
        page = table.select_page(sort_key, page_size, offset)
        if not page:
            return seen_ids
        for order in page:
            seen_ids.append(order.order_id)
        offset += page_size


@dataclass
class ExportReport:
    rows_exported: int
    duplicated_orders: int
    missing_orders: int


def compare_export(seen_ids: list[int], orders: list[Order]) -> ExportReport:
    """Count orders exported more than once and orders never exported."""
    counts: dict[int, int] = {}
    for order_id in seen_ids:
        counts[order_id] = counts.get(order_id, 0) + 1
    duplicated = 0
    for count in counts.values():
        if count > 1:
            duplicated += 1
    missing = 0
    for order in orders:
        if order.order_id not in counts:
            missing += 1
    return ExportReport(len(seen_ids), duplicated, missing)


def run_export(sort_key: SortKey, seed: int = 7) -> ExportReport:
    """Export the whole orders table once and report what went wrong."""
    orders = build_orders()
    table = OrdersTable(orders, seed)
    return compare_export(fetch_all_pages(table, sort_key), orders)
