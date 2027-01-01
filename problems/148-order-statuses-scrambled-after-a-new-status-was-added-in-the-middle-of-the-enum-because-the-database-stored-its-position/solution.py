"""Store enum values by a stable name, not by their position in the code.

The orders table kept the status as an integer: the index of the status in a
Python list. A developer inserted "payment_pending" between "created" and
"paid". Nothing in the database changed, but every stored number now meant
the next status down the list: paid orders read as payment_pending, shipped
ones as paid, and the warehouse re-shipped orders that had already gone out.

The fix stores a fixed string code per status, refuses unknown codes on read,
and migrates old integer rows using the list as it was when they were written.
"""
from __future__ import annotations

import sqlite3

# The order of statuses before and after the release that broke things.
STATUSES_BEFORE_RELEASE = ["created", "paid", "shipped", "delivered", "cancelled"]
STATUSES_AFTER_RELEASE = ["created", "payment_pending", "paid", "shipped", "delivered", "cancelled"]

# Stable codes written to the database. New statuses get a new code; existing
# codes are never renamed or reused, whatever order the code lists them in.
STATUS_CODES = {"created", "payment_pending", "paid", "shipped", "delivered", "cancelled"}


class UnknownStatusCode(ValueError):
    """A stored code this version does not know; never guess a status for it."""


# --- the original, buggy version ---------------------------------------------
class PositionalOrderStore:
    """Original code: writes ``statuses.index(status)`` and reads ``statuses[number]``."""

    def __init__(self, connection: sqlite3.Connection, statuses: list[str]) -> None:
        self.connection = connection
        self.statuses = statuses
        connection.execute("CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY, status INTEGER)")

    def save(self, order_id: int, status: str) -> None:
        self.connection.execute("INSERT OR REPLACE INTO orders VALUES (?, ?)",
                                (order_id, self.statuses.index(status)))

    def status_of(self, order_id: int) -> str:
        row = self.connection.execute("SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()
        # The number only means something together with the list it came from.
        return self.statuses[row[0]]


# --- the fix -------------------------------------------------------------------
class NamedOrderStore:
    """Writes and reads a stable text code; the column only accepts known codes."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        allowed = ", ".join(f"'{code}'" for code in sorted(STATUS_CODES))
        # The CHECK constraint stops a typo from being written in the first place.
        connection.execute("CREATE TABLE IF NOT EXISTS orders_v2 (id INTEGER PRIMARY KEY, "
                           f"status TEXT NOT NULL CHECK (status IN ({allowed})))")

    def save(self, order_id: int, status: str) -> None:
        if status not in STATUS_CODES:
            raise UnknownStatusCode(f"refusing to save unknown status {status!r}")
        self.connection.execute("INSERT OR REPLACE INTO orders_v2 VALUES (?, ?)", (order_id, status))

    def status_of(self, order_id: int) -> str:
        row = self.connection.execute("SELECT status FROM orders_v2 WHERE id = ?", (order_id,)).fetchone()
        return decode_status(row[0])


def decode_status(stored_code: str) -> str:
    """Return the status for a stored code, or fail loudly on one we do not know.

    An older app version reading a code added later must stop, not map it to
    some other status the way an out-of-range index would.
    """
    if stored_code not in STATUS_CODES:
        raise UnknownStatusCode(f"unknown status code {stored_code!r}")
    return stored_code


def migrate_positional_rows(connection: sqlite3.Connection, statuses_when_written: list[str]) -> int:
    """Copy integer rows into ``orders_v2``, decoding them with the list they were written with.

    Decoding with the *current* list would bake the scrambled statuses into
    the new table, so the migration names the old list explicitly.
    """
    rows = connection.execute("SELECT id, status FROM orders").fetchall()
    migrated = 0
    for order_id, position in rows:
        if not 0 <= position < len(statuses_when_written):
            raise UnknownStatusCode(f"order {order_id} has position {position} outside the old list")
        status = statuses_when_written[position]
        connection.execute("INSERT OR REPLACE INTO orders_v2 VALUES (?, ?)", (order_id, status))
        migrated += 1
    return migrated
