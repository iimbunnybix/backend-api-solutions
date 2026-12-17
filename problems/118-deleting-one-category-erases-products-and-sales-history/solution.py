"""Deleting a shop category must not delete the sales history behind it.

Every foreign key in the shop database was declared ON DELETE CASCADE. When an
employee deleted an old category, the database also deleted its products, and
with them every sold line of those products, so last year's revenue shrank.
This version declares the keys ON DELETE RESTRICT: the database refuses to
delete something that is still in use, and the code tells the user why and
offers to move the products to another category first.
"""
from __future__ import annotations

import sqlite3

SCHEMA_TEMPLATE = """
CREATE TABLE categories (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE {on_delete},
    name TEXT NOT NULL
);
CREATE TABLE sold_lines (
    id INTEGER PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE {on_delete},
    amount_cents INTEGER NOT NULL
);
"""
NAIVE_ON_DELETE = "CASCADE"
SAFE_ON_DELETE = "RESTRICT"


class CategoryInUse(Exception):
    """The category still has products, so it was not deleted."""


class UnknownCategory(Exception):
    """There is no category with this id."""


def open_shop_database(on_delete: str) -> sqlite3.Connection:
    """Create an empty in-memory shop database with the given foreign key rule."""
    connection = sqlite3.connect(":memory:")
    # SQLite ignores foreign keys unless each connection switches them on.
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA_TEMPLATE.format(on_delete=on_delete))
    return connection


def count_products(connection: sqlite3.Connection, category_id: int) -> int:
    """How many products are in this category."""
    row = connection.execute("SELECT COUNT(*) FROM products WHERE category_id = ?", (category_id,)).fetchone()
    return row[0]


def revenue_cents(connection: sqlite3.Connection) -> int:
    """Total of all lines ever sold, as the finance report calculates it."""
    return connection.execute("SELECT COALESCE(SUM(amount_cents), 0) FROM sold_lines").fetchone()[0]


def naive_delete_category(connection: sqlite3.Connection, category_id: int) -> int:
    """Original code: with CASCADE this one line also empties two other tables.

    It returns the number of deleted rows, but the database counts only the
    category itself, so the answer is a harmless-looking 1.
    """
    with connection:
        return connection.execute("DELETE FROM categories WHERE id = ?", (category_id,)).rowcount


def delete_category(connection: sqlite3.Connection, category_id: int) -> None:
    """Delete an empty category; refuse if it still has products.

    We let the database decide instead of counting first. A product added
    between our count and our delete would otherwise slip through.
    """
    try:
        with connection:
            deleted = connection.execute("DELETE FROM categories WHERE id = ?", (category_id,)).rowcount
    except sqlite3.IntegrityError as error:
        product_count = count_products(connection, category_id)
        raise CategoryInUse(f"category {category_id} still has {product_count} products") from error
    if deleted == 0:
        raise UnknownCategory(f"no category {category_id}")


def move_products_and_delete(connection: sqlite3.Connection, category_id: int, new_category_id: int) -> None:
    """Move all products to another category, then delete the empty one.

    Both steps share one transaction: if either fails, nothing has changed.
    """
    if category_id == new_category_id:
        raise ValueError("the new category must be a different one")
    with connection:
        connection.execute("UPDATE products SET category_id = ? WHERE category_id = ?",
                           (new_category_id, category_id))
        deleted = connection.execute("DELETE FROM categories WHERE id = ?", (category_id,)).rowcount
        if deleted == 0:
            raise UnknownCategory(f"no category {category_id}")
