"""Keep the tenant condition outside every user filter when building SQL.

The helpdesk search endpoint built its WHERE clause by appending strings:
``tenant_id = ? AND status = ? OR status = ?``. SQL binds AND tighter than
OR, so that reads ``(tenant_id = ? AND status = ?) OR status = ?`` and the
second status matched tickets of every company. Bind parameters prevented
injection, but not this.

The fix builds the WHERE clause from a list of complete conditions, wraps
each one in parentheses and joins them with AND, so the tenant condition
always applies to the whole query. Multi-value filters use IN (...). As a
last line of defence, rows from another tenant are refused before they leave
the repository.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

ALLOWED_STATUSES = frozenset({"open", "pending", "solved", "closed"})


class CrossTenantRowError(Exception):
    """A query returned a row that belongs to a different tenant."""


@dataclass
class TicketSearch:
    """What the user picked in the search form."""

    statuses: list[str] = field(default_factory=list)
    text: str | None = None


def create_database() -> sqlite3.Connection:
    """In-memory helpdesk database with one table shared by all tenants."""
    connection = sqlite3.connect(":memory:")
    connection.execute(
        "CREATE TABLE tickets (id INTEGER PRIMARY KEY, tenant_id TEXT, status TEXT, subject TEXT)")
    return connection


def add_ticket(connection: sqlite3.Connection, tenant_id: str, status: str, subject: str) -> None:
    connection.execute("INSERT INTO tickets (tenant_id, status, subject) VALUES (?, ?, ?)",
                       (tenant_id, status, subject))


def naive_build_query(tenant_id: str, search: TicketSearch) -> tuple[str, list[str]]:
    """Original builder: appends filter fragments to one string."""
    sql = "SELECT id, tenant_id, status, subject FROM tickets WHERE tenant_id = ?"
    params = [tenant_id]
    if search.statuses:
        # Bug: "A AND x OR y" is "(A AND x) OR y" - the OR escapes the tenant check.
        sql += " AND " + " OR ".join("status = ?" for _ in search.statuses)
        params.extend(search.statuses)
    if search.text:
        sql += " AND subject LIKE ?"
        params.append(f"%{search.text}%")
    return sql, params


def status_condition(statuses: list[str]) -> tuple[str, list[str]]:
    """One condition for all chosen statuses, using IN instead of a chain of ORs."""
    for status in statuses:
        if status not in ALLOWED_STATUSES:
            raise ValueError(f"unknown status {status!r}")
    placeholders = ", ".join("?" for _ in statuses)
    return f"status IN ({placeholders})", list(statuses)


def fixed_build_query(tenant_id: str, search: TicketSearch) -> tuple[str, list[str]]:
    """Fixed builder: a list of whole conditions, each parenthesised, joined by AND."""
    conditions = [("tenant_id = ?", [tenant_id])]
    if search.statuses:
        conditions.append(status_condition(search.statuses))
    if search.text:
        conditions.append(("subject LIKE ?", [f"%{search.text}%"]))
    where_parts = []
    params: list[str] = []
    for condition_sql, condition_params in conditions:
        # Parentheses make each condition self-contained whatever it contains.
        where_parts.append(f"({condition_sql})")
        params.extend(condition_params)
    sql = "SELECT id, tenant_id, status, subject FROM tickets WHERE " + " AND ".join(where_parts)
    return sql, params


def run_search(connection: sqlite3.Connection, tenant_id: str, search: TicketSearch,
               build_query=fixed_build_query) -> list[tuple]:
    """Run the search and refuse to return another tenant's rows."""
    sql, params = build_query(tenant_id, search)
    rows = connection.execute(sql + " ORDER BY id", params).fetchall()
    check_rows_belong_to_tenant(rows, tenant_id)
    return rows


def naive_search(connection: sqlite3.Connection, tenant_id: str,
                 search: TicketSearch) -> list[tuple]:
    """Original endpoint: whatever the query returns goes to the browser."""
    sql, params = naive_build_query(tenant_id, search)
    return connection.execute(sql + " ORDER BY id", params).fetchall()


def check_rows_belong_to_tenant(rows: list[tuple], tenant_id: str) -> None:
    """Defence in depth: a query bug must fail loudly, not leak data."""
    for row in rows:
        if row[1] != tenant_id:
            raise CrossTenantRowError(f"ticket {row[0]} belongs to another tenant")
