"""Number invoices without gaps, even when saving an invoice fails.

An invoicing API took its numbers from a database sequence. A sequence never
gives a number back, so every checkout that failed after taking one left a
hole in the series, and the tax auditor asked where the missing invoices were.
Here the last number is kept in an ordinary table row that is updated in the
same transaction as the invoice. If the transaction rolls back, so does the
number.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Callable, Iterator

LOCK_WAIT_SECONDS = 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS invoice_counters (
    series TEXT PRIMARY KEY,
    last_number INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS invoices (
    series TEXT NOT NULL,
    number INTEGER NOT NULL,
    customer TEXT NOT NULL,
    PRIMARY KEY (series, number)
);
"""

# Work that belongs to the invoice and may fail, such as saving its lines.
SaveLines = Callable[[], None]


class Sequence:
    """Behaves like a PostgreSQL sequence: fast, but numbers are never returned."""

    def __init__(self) -> None:
        self.last_value = 0

    def next_value(self) -> int:
        self.last_value += 1
        return self.last_value


def connect(path: str) -> sqlite3.Connection:
    """Open the database. isolation_level=None lets us control transactions ourselves."""
    connection = sqlite3.connect(path, timeout=LOCK_WAIT_SECONDS, isolation_level=None)
    connection.executescript(SCHEMA)
    return connection


@contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[None]:
    """Commit if the block succeeds, undo everything if it raises."""
    # IMMEDIATE takes the write lock now, so two requests cannot both read the
    # same last number. Other databases lock just the counter row in the UPDATE.
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    connection.execute("COMMIT")


def insert_invoice(connection: sqlite3.Connection, series: str, number: int,
                   customer: str) -> None:
    connection.execute("INSERT INTO invoices (series, number, customer) VALUES (?, ?, ?)",
                       (series, number, customer))


def naive_create_invoice(connection: sqlite3.Connection, sequence: Sequence, series: str,
                         customer: str, save_lines: SaveLines) -> int:
    """Original: the sequence does not take part in the transaction."""
    with transaction(connection):
        number = sequence.next_value()
        insert_invoice(connection, series, number, customer)
        save_lines()
    return number


def take_next_number(connection: sqlite3.Connection, series: str) -> int:
    """Raise the counter of one series by one. Must run inside a transaction."""
    connection.execute("INSERT OR IGNORE INTO invoice_counters VALUES (?, 0)", (series,))
    connection.execute("UPDATE invoice_counters SET last_number = last_number + 1 "
                       "WHERE series = ?", (series,))
    row = connection.execute("SELECT last_number FROM invoice_counters WHERE series = ?",
                             (series,)).fetchone()
    return row[0]


def create_invoice(connection: sqlite3.Connection, series: str, customer: str,
                   save_lines: SaveLines) -> int:
    """Fixed: the number and the invoice are saved together or not at all."""
    with transaction(connection):
        # Do the work that can fail or take time first: the counter stays
        # locked from the moment we take a number until the commit.
        save_lines()
        number = take_next_number(connection, series)
        insert_invoice(connection, series, number, customer)
    return number


def missing_numbers(connection: sqlite3.Connection, series: str) -> list[int]:
    """What the auditor looks for: numbers between 1 and the highest that do not exist."""
    rows = connection.execute("SELECT number FROM invoices WHERE series = ?", (series,))
    used = {row[0] for row in rows}
    missing = []
    for number in range(1, max(used, default=0) + 1):
        if number not in used:
            missing.append(number)
    return missing
