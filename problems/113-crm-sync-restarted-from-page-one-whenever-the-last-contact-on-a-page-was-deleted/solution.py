"""Pagination cursors that keep working after the row they point at is deleted.

A contacts API returned the id of the last contact on each page as the cursor.
The next request looked that row up to find its position, and fell back to the
first page when it was missing. Deleting one contact at the wrong moment sent
a partner's sync back to page one. Here the cursor carries the sort position
itself (created_at, contact_id), so the next page is found by comparing values
and the row does not need to exist any more.
"""
from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Contact:
    contact_id: int
    created_at: int  # seconds since epoch


@dataclass(frozen=True)
class Page:
    contacts: list[Contact]
    next_cursor: str | None  # None means this was the last page


class InvalidCursor(Exception):
    """The cursor cannot be read; the API should answer 400, not page one."""


def sort_position(contact: Contact) -> tuple[int, int]:
    """Listing order: oldest first, with the id breaking ties."""
    return (contact.created_at, contact.contact_id)


@dataclass
class ContactTable:
    """Stand-in for the database table."""
    rows: dict[int, Contact] = field(default_factory=dict)

    def add(self, contact: Contact) -> None:
        self.rows[contact.contact_id] = contact

    def delete(self, contact_id: int) -> None:
        del self.rows[contact_id]

    def in_order(self) -> list[Contact]:
        return sorted(self.rows.values(), key=sort_position)


def naive_list_contacts(table: ContactTable, cursor: str | None, page_size: int) -> Page:
    """Original endpoint: the cursor is a row id that must still exist."""
    ordered = table.in_order()
    start = 0
    for index, contact in enumerate(ordered):
        if cursor is not None and contact.contact_id == int(cursor):
            start = index + 1
    # If the row was deleted, `start` is still 0: the caller silently gets page one.
    contacts = ordered[start:start + page_size]
    has_more = start + page_size < len(ordered)
    next_cursor = str(contacts[-1].contact_id) if has_more else None
    return Page(contacts, next_cursor)


def encode_cursor(contact: Contact) -> str:
    """Pack the sort position into an opaque, URL-safe string."""
    text = json.dumps(sort_position(contact))
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii")


def decode_cursor(cursor: str) -> tuple[int, int]:
    """Read the sort position back; anything malformed raises InvalidCursor."""
    try:
        values = json.loads(base64.urlsafe_b64decode(cursor.encode("utf-8")))
    except (binascii.Error, ValueError) as error:
        raise InvalidCursor("cursor is not readable") from error
    if not isinstance(values, list) or len(values) != 2:
        raise InvalidCursor("cursor must hold two values")
    for value in values:
        # type() instead of isinstance(), because True and False are also ints.
        if type(value) is not int:
            raise InvalidCursor("cursor values must be integers")
    return (values[0], values[1])


def contacts_after(table: ContactTable, position: tuple[int, int] | None,
                   limit: int) -> list[Contact]:
    """SQL: WHERE (created_at, contact_id) > (?, ?) ORDER BY created_at, contact_id LIMIT ?"""
    matches = []
    for contact in table.in_order():
        if position is None or sort_position(contact) > position:
            matches.append(contact)
    return matches[:limit]


def list_contacts(table: ContactTable, cursor: str | None, page_size: int) -> Page:
    """Fixed endpoint: continue after a position, whether or not a row is still there."""
    position = None if cursor is None else decode_cursor(cursor)
    # One extra row tells us whether another page exists without a second query.
    found = contacts_after(table, position, page_size + 1)
    contacts = found[:page_size]
    next_cursor = encode_cursor(contacts[-1]) if len(found) > page_size else None
    return Page(contacts, next_cursor)
