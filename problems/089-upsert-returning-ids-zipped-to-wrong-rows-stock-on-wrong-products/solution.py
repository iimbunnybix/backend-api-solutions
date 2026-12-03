"""Bulk import that matched RETURNING ids to input rows by position.

The supplier import inserts a batch of products with
``INSERT ... ON CONFLICT (sku) DO NOTHING RETURNING id`` and then zips the
input rows with the returned ids to write each product's stock. RETURNING only
emits rows that were actually inserted, so as soon as one SKU already exists
the list of ids is shorter than the input and every later row is paired with
the wrong product; the last rows get no stock at all. (SQLite and PostgreSQL
also do not promise any order for RETURNING rows.)

The fix never relies on position: it returns the natural key with the id,
looks up the ids of SKUs that already existed, and joins by SKU.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

SCHEMA = """
CREATE TABLE products (
    id   INTEGER PRIMARY KEY,
    sku  TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL
);
CREATE TABLE stock (
    product_id INTEGER NOT NULL REFERENCES products(id),
    warehouse  TEXT NOT NULL,
    quantity   INTEGER NOT NULL,
    PRIMARY KEY (product_id, warehouse)
);
"""


@dataclass(frozen=True)
class ImportRow:
    """One line of the supplier's feed."""

    sku: str
    name: str
    warehouse: str
    quantity: int


def open_database() -> sqlite3.Connection:
    """An in-memory database with the catalog schema."""
    connection = sqlite3.connect(":memory:")
    connection.executescript(SCHEMA)
    return connection


def _insert_products_sql(row_count: int, returning: str) -> str:
    """One multi-row INSERT that skips SKUs that already exist."""
    placeholders = ", ".join(["(?, ?)"] * row_count)
    return (f"INSERT INTO products (sku, name) VALUES {placeholders} "
            f"ON CONFLICT (sku) DO NOTHING RETURNING {returning}")


def _product_parameters(rows: list[ImportRow]) -> list[str]:
    """Flatten (sku, name) pairs into the INSERT's parameter list."""
    parameters = []
    for row in rows:
        parameters.extend([row.sku, row.name])
    return parameters


def _upsert_stock(connection: sqlite3.Connection, product_id: int, row: ImportRow) -> None:
    """Set the quantity of one product in one warehouse."""
    connection.execute(
        "INSERT INTO stock (product_id, warehouse, quantity) VALUES (?, ?, ?) "
        "ON CONFLICT (product_id, warehouse) DO UPDATE SET quantity = excluded.quantity",
        (product_id, row.warehouse, row.quantity))


# --- Original import: ids matched to rows by position -------------------------

def naive_import(connection: sqlite3.Connection, rows: list[ImportRow]) -> None:
    """Insert products, then pair each input row with the n-th returned id."""
    if not rows:
        return
    with connection:
        cursor = connection.execute(_insert_products_sql(len(rows), "id"),
                                    _product_parameters(rows))
        new_ids = [result[0] for result in cursor.fetchall()]
        # BUG: new_ids only holds ids of rows that were inserted, so after the
        # first existing SKU every row is paired with someone else's id, and
        # zip() silently drops the rows left over at the end.
        for row, product_id in zip(rows, new_ids):
            _upsert_stock(connection, product_id, row)


# --- Fixed import: ids matched to rows by SKU ----------------------------------

def _reject_duplicate_skus(rows: list[ImportRow]) -> None:
    """Two lines for one SKU make 'which quantity wins' ambiguous; refuse."""
    seen: set[str] = set()
    for row in rows:
        if row.sku in seen:
            raise ValueError(f"SKU {row.sku!r} appears more than once in the batch")
        seen.add(row.sku)


def _ids_for_existing_skus(connection: sqlite3.Connection,
                           skus: list[str]) -> dict[str, int]:
    """Look up ids of SKUs the INSERT skipped because they already existed."""
    if not skus:
        return {}
    placeholders = ", ".join(["?"] * len(skus))
    cursor = connection.execute(
        f"SELECT sku, id FROM products WHERE sku IN ({placeholders})", skus)
    return dict(cursor.fetchall())


def safe_import(connection: sqlite3.Connection, rows: list[ImportRow]) -> dict[str, int]:
    """Insert new products and write stock for every row, joined by SKU.

    Returns the product id used for each SKU, so callers (and tests) can see
    exactly which product each line landed on.
    """
    if not rows:
        return {}
    _reject_duplicate_skus(rows)
    with connection:
        cursor = connection.execute(_insert_products_sql(len(rows), "sku, id"),
                                    _product_parameters(rows))
        # Returning the SKU with the id makes each result self-describing,
        # so neither missing rows nor RETURNING order can misalign them.
        id_by_sku = dict(cursor.fetchall())
        skipped = [row.sku for row in rows if row.sku not in id_by_sku]
        id_by_sku.update(_ids_for_existing_skus(connection, skipped))
        for row in rows:
            _upsert_stock(connection, id_by_sku[row.sku], row)
    return id_by_sku


def stock_by_sku(connection: sqlite3.Connection, warehouse: str) -> dict[str, int]:
    """Quantity per SKU in one warehouse, as the storefront reads it."""
    cursor = connection.execute(
        "SELECT p.sku, s.quantity FROM stock s JOIN products p ON p.id = s.product_id "
        "WHERE s.warehouse = ? ORDER BY p.sku", (warehouse,))
    return dict(cursor.fetchall())
