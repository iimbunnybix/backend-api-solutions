"""Ticket filters that compare a nullable column with ``= ?``.

The helpdesk API turned ``?assignee=none`` into ``None`` and ran
``WHERE assignee = ?``. In SQL, ``assignee = NULL`` is never true (it is
UNKNOWN), so the "Unassigned" queue always came back empty. The opposite
filter, ``?assignee_not=priya``, used ``assignee != ?`` and silently left out
every unassigned ticket for the same reason.

The fix builds the condition explicitly: ``IS NULL`` / ``IS NOT NULL`` when
the requested value is "none", and ``(assignee != ? OR assignee IS NULL)``
for "not this person", so NULL rows land where a person expects them.
"""
from __future__ import annotations

import sqlite3

# The query-string value clients send to mean "no assignee".
NO_ASSIGNEE = "none"

SCHEMA = """
CREATE TABLE tickets (
    id INTEGER PRIMARY KEY,
    subject TEXT NOT NULL,
    assignee TEXT  -- NULL while the ticket waits in the unassigned queue
)
"""

Condition = tuple[str, list[str]]


def create_database(tickets: list[tuple[str, str | None]]) -> sqlite3.Connection:
    """In-memory database holding (subject, assignee) rows."""
    connection = sqlite3.connect(":memory:")
    connection.execute(SCHEMA)
    connection.executemany("INSERT INTO tickets (subject, assignee) VALUES (?, ?)", tickets)
    return connection


def parse_assignee(raw_value: str) -> str | None:
    """``"none"`` (any case) means unassigned; anything else is a username."""
    if raw_value.strip().lower() == NO_ASSIGNEE:
        return None
    return raw_value.strip()


def run_filter(connection: sqlite3.Connection, condition: Condition) -> list[int]:
    """Ticket ids matching a WHERE clause, in id order."""
    where_sql, parameters = condition
    rows = connection.execute(
        f"SELECT id FROM tickets WHERE {where_sql} ORDER BY id", parameters)
    return [row[0] for row in rows]


def naive_assignee_condition(raw_value: str) -> Condition:
    """Original ``?assignee=`` filter: binds None into ``= ?``."""
    return "assignee = ?", [parse_assignee(raw_value)]


def naive_not_assignee_condition(raw_value: str) -> Condition:
    """Original ``?assignee_not=`` filter: ``!=`` drops NULL rows."""
    return "assignee != ?", [parse_assignee(raw_value)]


def assignee_condition(raw_value: str) -> Condition:
    """Fixed ``?assignee=`` filter that treats "none" as IS NULL."""
    assignee = parse_assignee(raw_value)
    if assignee is None:
        # "= NULL" is UNKNOWN for every row; only IS NULL matches NULLs.
        return "assignee IS NULL", []
    return "assignee = ?", [assignee]


def not_assignee_condition(raw_value: str) -> Condition:
    """Fixed ``?assignee_not=`` filter that keeps unassigned tickets.

    "Not assigned to Priya" must include tickets assigned to nobody, but
    ``NULL != 'priya'`` is UNKNOWN, so the NULL case is added explicitly.
    """
    assignee = parse_assignee(raw_value)
    if assignee is None:
        return "assignee IS NOT NULL", []
    return "(assignee != ? OR assignee IS NULL)", [assignee]
