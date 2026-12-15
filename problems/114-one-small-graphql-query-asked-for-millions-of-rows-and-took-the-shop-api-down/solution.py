"""Estimate how many rows a nested API query can load, and refuse huge ones.

A shop's GraphQL API limited requests per minute and items per list. Neither
limit stopped a short query that nested lists inside lists: every level
multiplies the one above it, so a few lines of text asked for hundreds of
thousands of rows. This module calculates the worst-case row count from the
query alone, before anything is loaded, and rejects queries above a budget.
"""
from __future__ import annotations

from dataclasses import dataclass

MAX_ITEMS_PER_LIST = 50
# Used when the query does not say how many items it wants.
DEFAULT_ITEMS_PER_LIST = 20
MAX_QUERY_ROWS = 10_000
MAX_QUERY_DEPTH = 10


@dataclass(frozen=True)
class ListField:
    """One list in a parsed query, for example orders(first: 20) { ... }."""
    name: str
    first: int | None = None
    children: tuple[ListField, ...] = ()


class QueryRejected(Exception):
    """The query breaks a limit; the API answers 400 without loading anything."""


class ShopDatabase:
    """Stand-in for the database: every list is full, and loaded rows are counted."""

    def __init__(self) -> None:
        self.rows_loaded = 0

    def load_list(self, item_count: int) -> range:
        self.rows_loaded += item_count
        return range(item_count)


def items_requested(field: ListField) -> int:
    """The list size, after checking that it is allowed."""
    if field.first is None:
        return DEFAULT_ITEMS_PER_LIST
    if field.first < 0 or field.first > MAX_ITEMS_PER_LIST:
        raise QueryRejected(f"{field.name}: first must be between 0 and {MAX_ITEMS_PER_LIST}")
    return field.first


def load_fields(fields: tuple[ListField, ...], database: ShopDatabase) -> None:
    """Resolve each list, then resolve the nested lists once for every item in it."""
    for field in fields:
        for _ in database.load_list(items_requested(field)):
            load_fields(field.children, database)


def naive_run_query(fields: tuple[ListField, ...], database: ShopDatabase) -> None:
    """Original endpoint: each list is limited, but the product of the lists is not."""
    load_fields(fields, database)


def worst_case_rows(fields: tuple[ListField, ...], parent_count: int = 1, depth: int = 1) -> int:
    """Rows the query loads if every list is full.

    A nested list is loaded once per parent, so its size is multiplied by the
    number of parents. Lists next to each other are added together.
    """
    if fields and depth > MAX_QUERY_DEPTH:
        raise QueryRejected(f"query is nested deeper than {MAX_QUERY_DEPTH} levels")
    total = 0
    for field in fields:
        row_count = parent_count * items_requested(field)
        total += row_count
        total += worst_case_rows(field.children, row_count, depth + 1)
    return total


def run_query(fields: tuple[ListField, ...], database: ShopDatabase) -> int:
    """Fixed endpoint: check the price first, then load. Returns the price in rows.

    The price can also be charged to the client's rate limit, so that one
    expensive query counts for more than one cheap query.
    """
    rows = worst_case_rows(fields)
    if rows > MAX_QUERY_ROWS:
        raise QueryRejected(f"query may load {rows} rows, the limit is {MAX_QUERY_ROWS}")
    load_fields(fields, database)
    return rows
