"""Every page of the order list ran an exact COUNT(*), saturating the database.

The order-list endpoint returned ``total`` and ``pages`` with every page, so
each request ran ``SELECT COUNT(*) ... WHERE status = ?``. For big merchants
that count reads every matching row, hundreds of thousands per request, while
the page itself needs only 50. Under normal traffic the counts alone kept the
database CPU pinned.

The fix stops counting exactly. It counts at most ``COUNT_CAP + 1`` rows and
reports "10000+" above the cap, and it finds out whether a next page exists
by fetching one extra row instead of comparing against the total.
"""
from __future__ import annotations

from dataclasses import dataclass

PAGE_SIZE = 50
# Above this many matches the UI shows "10,000+": nobody pages that far.
COUNT_CAP = 10_000


class FakeOrdersTable:
    """Orders indexed by status, counting every index entry a query reads.

    ``rows_scanned`` stands in for database work: an index scan on
    ``status`` reads one entry per matching row it visits.
    """

    def __init__(self, statuses: list[str]) -> None:
        self.ids_by_status: dict[str, list[int]] = {}
        for order_id, status in enumerate(statuses):
            self.ids_by_status.setdefault(status, []).append(order_id)
        self.rows_scanned = 0

    def count(self, status: str, max_rows: int | None = None) -> int:
        """COUNT(*) over matching rows, optionally stopping after ``max_rows``.

        With ``max_rows`` this behaves like
        ``SELECT COUNT(*) FROM (SELECT 1 ... LIMIT max_rows) AS capped``.
        """
        counted = 0
        for _ in self.ids_by_status.get(status, []):
            if max_rows is not None and counted >= max_rows:
                break
            self.rows_scanned += 1
            counted += 1
        return counted

    def fetch(self, status: str, offset: int, limit: int) -> list[int]:
        """SELECT id ... ORDER BY id LIMIT limit OFFSET offset."""
        matching = self.ids_by_status.get(status, [])
        # OFFSET still has to walk past the skipped rows.
        self.rows_scanned += min(offset + limit, len(matching))
        return matching[offset:offset + limit]


@dataclass
class OrderPage:
    """One page of results as the API returns it."""

    order_ids: list[int]
    total_label: str
    has_next: bool


def original_list_orders(table: FakeOrdersTable, status: str,
                         page: int) -> OrderPage:
    """Original endpoint: an exact count on every single page request."""
    total = table.count(status)
    offset = (page - 1) * PAGE_SIZE
    order_ids = table.fetch(status, offset, PAGE_SIZE)
    return OrderPage(order_ids=order_ids,
                     total_label=str(total),
                     has_next=offset + PAGE_SIZE < total)


def capped_total_label(table: FakeOrdersTable, status: str) -> str:
    """Count up to the cap; one row past it is enough to know "more"."""
    counted = table.count(status, max_rows=COUNT_CAP + 1)
    if counted > COUNT_CAP:
        return f"{COUNT_CAP}+"
    return str(counted)


def list_orders(table: FakeOrdersTable, status: str, page: int) -> OrderPage:
    """Fixed endpoint: capped count, and has_next from one extra row."""
    if page < 1:
        raise ValueError("page starts at 1")
    offset = (page - 1) * PAGE_SIZE
    # Ask for one more row than we show: if it exists, there is a next page.
    rows = table.fetch(status, offset, PAGE_SIZE + 1)
    has_next = len(rows) > PAGE_SIZE
    return OrderPage(order_ids=rows[:PAGE_SIZE],
                     total_label=capped_total_label(table, status),
                     has_next=has_next)
