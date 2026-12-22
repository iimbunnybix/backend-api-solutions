"""Cache and count query results that are lists, not single-use generators.

The product repository was changed to yield rows one at a time to save memory.
The category endpoint cached what the repository returned and counted it for
the "total" field before serialising it. A generator can be iterated only
once: the count used up the rows, so the first visitor saw "total: 3" and an
empty list, and every later visitor got the exhausted generator from the cache
and saw nothing at all. This module turns query results into a tuple once,
at the boundary, and the cache refuses to store a one-shot iterator.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable, Iterator

Row = dict[str, Any]
Loader = Callable[[str], Iterable[Row]]


class ProductDatabase:
    """Fake database that streams rows and counts how often it is queried."""

    def __init__(self, products: list[Row]) -> None:
        self.products = products
        self.query_count = 0

    def stream_products(self, category: str) -> Iterator[Row]:
        """Yield matching rows one by one, like a server-side cursor."""
        self.query_count += 1
        for product in self.products:
            if product["category"] == category:
                yield product


def serialize(row: Row) -> Row:
    return {"sku": row["sku"], "name": row["name"]}


def count_rows(rows: Iterable[Row]) -> int:
    """Counting by iteration: on a generator this consumes the rows."""
    total = 0
    for _ in rows:
        total += 1
    return total


class NaiveCache:
    """Original cache: stores whatever object the loader returned."""

    def __init__(self, loader: Loader) -> None:
        self.loader = loader
        self.entries: dict[str, Iterable[Row]] = {}

    def get(self, category: str) -> Iterable[Row]:
        if category not in self.entries:
            self.entries[category] = self.loader(category)
        return self.entries[category]


def naive_list_products(cache: NaiveCache, category: str) -> Row:
    """Original handler: count first, then serialise the same iterable."""
    rows = cache.get(category)
    total = count_rows(rows)
    items = [serialize(row) for row in rows]
    return {"total": total, "items": items}


def is_one_shot_iterator(value: Iterable[Row]) -> bool:
    """An iterator returns itself from iter(); lists and tuples return a new one."""
    return iter(value) is value


def materialize(rows: Iterable[Row]) -> tuple[Row, ...]:
    """Read every row once into a tuple that can be iterated any number of times.

    A tuple (not a list) also stops one request from appending to or
    reordering the cached rows that other requests will read.
    """
    return tuple(rows)


class ResultCache:
    """Fixed cache: only reusable, immutable sequences are stored."""

    def __init__(self, loader: Loader) -> None:
        self.loader = loader
        self.entries: dict[str, tuple[Row, ...]] = {}

    def put(self, category: str, rows: Iterable[Row]) -> None:
        """Store rows; a generator here is a bug at the call site, so fail loudly."""
        if is_one_shot_iterator(rows):
            raise TypeError("cache needs a reusable sequence; call materialize() first")
        self.entries[category] = tuple(rows)

    def get(self, category: str) -> tuple[Row, ...]:
        if category not in self.entries:
            self.put(category, materialize(self.loader(category)))
        return self.entries[category]


def list_products(cache: ResultCache, category: str) -> Row:
    """Fixed handler: rows are a tuple, so len() and iteration both see them all."""
    rows = cache.get(category)
    items = [serialize(row) for row in rows]
    return {"total": len(rows), "items": items}
