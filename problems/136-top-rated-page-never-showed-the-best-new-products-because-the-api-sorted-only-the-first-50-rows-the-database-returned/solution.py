"""Sort in the query, before the limit, so "top rated" means top of all rows.

The "Top rated" endpoint fetched ``LIMIT 50`` products of a category with no
ORDER BY, then sorted those 50 by rating in Python and returned the first 10.
SQL returns unordered rows in whatever order is cheapest (usually the oldest
rows first), so newer products were never among the 50 and could never be
shown, however highly rated. The fix asks the database for rows already
ordered by rating, with a unique tie-breaker, and applies the limit after that.
"""
from __future__ import annotations

from dataclasses import dataclass

TOP_RATED_PAGE_SIZE = 10
# The original code fetched this many rows "to have some to sort".
NAIVE_FETCH_LIMIT = 50


@dataclass(frozen=True)
class Product:
    product_id: int
    category: str
    rating: float


@dataclass(frozen=True)
class SortKey:
    """One ORDER BY term, e.g. SortKey("rating", descending=True)."""
    column: str
    descending: bool = False


class ProductTable:
    """In-memory stand-in for a SQL table that follows SQL's ordering rules.

    Without ORDER BY a database may return rows in any order; like a real heap
    scan, this fake returns them in insertion order (oldest first). The limit
    is always applied after the ordering, exactly as in SQL.
    """

    def __init__(self, products: list[Product]) -> None:
        self.rows = list(products)

    def select(self, category: str, order_by: list[SortKey] | None = None,
               limit: int | None = None, offset: int = 0) -> list[Product]:
        """SELECT * WHERE category = ? [ORDER BY ...] [LIMIT ? OFFSET ?]."""
        matching = [row for row in self.rows if row.category == category]
        # Apply sort keys from last to first: Python's sort is stable, so the
        # first key ends up as the primary key, like a multi-column ORDER BY.
        for key in reversed(order_by or []):
            matching.sort(key=lambda row: getattr(row, key.column), reverse=key.descending)
        if limit is None:
            return matching[offset:]
        return matching[offset:offset + limit]


def naive_top_rated(table: ProductTable, category: str) -> list[Product]:
    """Original endpoint: LIMIT first (in the DB), sort afterwards (in Python)."""
    some_rows = table.select(category, limit=NAIVE_FETCH_LIMIT)
    by_rating = sorted(some_rows, key=lambda row: row.rating, reverse=True)
    return by_rating[:TOP_RATED_PAGE_SIZE]


# Rating first; product_id breaks ties so equal ratings have one fixed order
# and page 2 never repeats or skips a product that was on page 1.
TOP_RATED_ORDER = [SortKey("rating", descending=True), SortKey("product_id")]


def top_rated(table: ProductTable, category: str, page: int = 1) -> list[Product]:
    """Fixed endpoint: ORDER BY rating DESC, product_id, then LIMIT/OFFSET."""
    if page < 1:
        raise ValueError("page starts at 1")
    offset = (page - 1) * TOP_RATED_PAGE_SIZE
    return table.select(category, order_by=TOP_RATED_ORDER,
                        limit=TOP_RATED_PAGE_SIZE, offset=offset)
