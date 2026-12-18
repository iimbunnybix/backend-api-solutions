"""Keyset pagination that keeps rows whose sort column is NULL.

The catalog API sorted products by price with keyset pagination: the next page
asks for rows "after" the last row's (price, id). Products without a price yet
have price NULL, and in SQL `price > NULL` is never true, so once the cursor
reached or passed those rows they were never returned again. This version puts
NULL prices in a fixed place (last) and gives the cursor an explicit "in the
NULL block" state, so every product is listed exactly once.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

DEFAULT_PAGE_SIZE = 3


@dataclass(frozen=True)
class Cursor:
    """Position after the last row of a page: its price (None = no price) and id."""
    price: int | None
    product_id: int


@dataclass
class Page:
    product_ids: list[int]
    next_cursor: Cursor | None


def create_catalog(prices: dict[int, int | None]) -> sqlite3.Connection:
    """In-memory products table; `prices` maps product id to price in cents or None."""
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE products (id INTEGER PRIMARY KEY, price INTEGER)")
    connection.executemany("INSERT INTO products (id, price) VALUES (?, ?)", prices.items())
    return connection


# NULL prices sort last; "price IS NULL" is 0 for priced rows and 1 for the rest.
ORDER_BY = "ORDER BY price IS NULL, price, id"


def build_page(rows: list[tuple[int, int | None]], page_size: int) -> Page:
    """Turn fetched rows into a Page; a full page gets a cursor for the next one."""
    product_ids = [row[0] for row in rows]
    if len(rows) < page_size:
        return Page(product_ids, None)
    last_id, last_price = rows[-1]
    return Page(product_ids, Cursor(last_price, last_id))


def naive_list_products(connection: sqlite3.Connection, cursor: Cursor | None,
                        page_size: int = DEFAULT_PAGE_SIZE) -> Page:
    """Original query: compares with the cursor price even when either side is NULL."""
    if cursor is None:
        rows = connection.execute(
            f"SELECT id, price FROM products {ORDER_BY} LIMIT ?", (page_size,)).fetchall()
    else:
        rows = connection.execute(
            "SELECT id, price FROM products "
            "WHERE price > ? OR (price = ? AND id > ?) "
            f"{ORDER_BY} LIMIT ?",
            (cursor.price, cursor.price, cursor.product_id, page_size)).fetchall()
    return build_page(rows, page_size)


def rows_after_priced_cursor(connection: sqlite3.Connection, cursor: Cursor,
                             page_size: int) -> list[tuple[int, int | None]]:
    """Rows after a priced row: bigger prices, same price with bigger id, then every NULL."""
    return connection.execute(
        "SELECT id, price FROM products "
        "WHERE (price IS NOT NULL AND (price > ? OR (price = ? AND id > ?))) "
        "   OR price IS NULL "
        f"{ORDER_BY} LIMIT ?",
        (cursor.price, cursor.price, cursor.product_id, page_size)).fetchall()


def rows_after_null_cursor(connection: sqlite3.Connection, cursor: Cursor,
                           page_size: int) -> list[tuple[int, int | None]]:
    """Rows after a NULL-priced row: only NULL rows remain, ordered by id."""
    return connection.execute(
        "SELECT id, price FROM products WHERE price IS NULL AND id > ? "
        f"{ORDER_BY} LIMIT ?",
        (cursor.product_id, page_size)).fetchall()


def list_products(connection: sqlite3.Connection, cursor: Cursor | None,
                  page_size: int = DEFAULT_PAGE_SIZE) -> Page:
    """Fixed query: the cursor knows whether it is before or inside the NULL block."""
    if cursor is None:
        rows = connection.execute(
            f"SELECT id, price FROM products {ORDER_BY} LIMIT ?", (page_size,)).fetchall()
    elif cursor.price is None:
        rows = rows_after_null_cursor(connection, cursor, page_size)
    else:
        rows = rows_after_priced_cursor(connection, cursor, page_size)
    return build_page(rows, page_size)


def collect_all_pages(list_function, connection: sqlite3.Connection,
                      page_size: int = DEFAULT_PAGE_SIZE, max_pages: int = 100) -> list[int]:
    """Follow next cursors the way a client would and return every id it saw."""
    seen_ids: list[int] = []
    cursor: Cursor | None = None
    for _ in range(max_pages):
        page = list_function(connection, cursor, page_size)
        seen_ids.extend(page.product_ids)
        if page.next_cursor is None:
            break
        cursor = page.next_cursor
    return seen_ids
