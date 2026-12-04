"""Cursor pagination that loses precision in the cursor and repeats or loops.

An audit-log API pages through events ordered by ``created_at``, which the
database stores with microsecond precision. The cursor sent to clients was
the last row's timestamp written with ``isoformat(timespec="milliseconds")``,
and the next page asked for ``created_at > cursor``. Rows later in the same
millisecond were shown again, and when a whole page fell inside one
millisecond (a bulk import) the cursor never moved, so clients looped forever.

The fix makes the cursor lossless: it carries the full-precision timestamp
plus the row id as a tie-breaker, encoded as an opaque token, and the next
page compares the ``(created_at, id)`` pair, which is unique and totally
ordered.
"""
from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass
from datetime import datetime

DEFAULT_PAGE_SIZE = 50
# Safety net for the naive client: stop after this many pages instead of
# looping forever when the cursor stops moving.
MAX_PAGES_PER_EXPORT = 1_000


@dataclass(frozen=True)
class Event:
    """One audit-log row; ids are unique, timestamps are not."""

    event_id: int
    created_at: datetime


@dataclass(frozen=True)
class Page:
    """One page of results and the cursor for the next one (None at the end)."""

    events: list[Event]
    next_cursor: str | None


def sort_key(event: Event) -> tuple[datetime, int]:
    """The ORDER BY of both versions: time first, id breaks ties."""
    return (event.created_at, event.event_id)


# --- Original endpoint: millisecond cursor -----------------------------------

def naive_list_events(events: list[Event], cursor: str | None,
                      page_size: int = DEFAULT_PAGE_SIZE) -> Page:
    """Original code: cursor is the last timestamp rounded down to milliseconds."""
    ordered = sorted(events, key=sort_key)
    if cursor is not None:
        after = datetime.fromisoformat(cursor)
        # Rows at 10:00:00.123400 are "after" a cursor of 10:00:00.123,
        # even if they were already on the previous page.
        ordered = [event for event in ordered if event.created_at > after]
    page = ordered[:page_size]
    if len(page) < page_size:
        return Page(page, None)
    last = page[-1]
    return Page(page, last.created_at.isoformat(timespec="milliseconds"))


# --- Fixed endpoint: lossless, opaque cursor ---------------------------------

def encode_cursor(event: Event) -> str:
    """Opaque token holding the full timestamp and the id of the last row."""
    payload = {"t": event.created_at.isoformat(timespec="microseconds"),
               "id": event.event_id}
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_cursor(cursor: str) -> tuple[datetime, int]:
    """Turn a token back into the (created_at, id) position; reject junk."""
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii"))
        payload = json.loads(raw)
        return datetime.fromisoformat(payload["t"]), int(payload["id"])
    except (binascii.Error, UnicodeError, ValueError, KeyError, TypeError) as error:
        # A tampered or truncated cursor is a client error (HTTP 400),
        # not a reason to silently restart from the first page.
        raise ValueError("invalid cursor") from error


def list_events(events: list[Event], cursor: str | None,
                page_size: int = DEFAULT_PAGE_SIZE) -> Page:
    """Fixed code: resume strictly after the exact (created_at, id) position."""
    ordered = sorted(events, key=sort_key)
    if cursor is not None:
        position = decode_cursor(cursor)
        # Tuple comparison is what SQL row-value syntax does:
        # WHERE (created_at, id) > (:t, :id)
        ordered = [event for event in ordered if sort_key(event) > position]
    page = ordered[:page_size]
    if len(page) < page_size:
        return Page(page, None)
    return Page(page, encode_cursor(page[-1]))


# --- Client used by the export job and the tests -----------------------------

@dataclass
class ExportResult:
    """What a client got by following cursors until the end."""

    event_ids: list[int]
    pages_fetched: int
    gave_up: bool


def export_all(list_page, events: list[Event],
               page_size: int = DEFAULT_PAGE_SIZE) -> ExportResult:
    """Follow next_cursor until it is None, like the customer's export script."""
    collected: list[int] = []
    cursor: str | None = None
    for pages_fetched in range(1, MAX_PAGES_PER_EXPORT + 1):
        page = list_page(events, cursor, page_size)
        for event in page.events:
            collected.append(event.event_id)
        if page.next_cursor is None:
            return ExportResult(collected, pages_fetched, gave_up=False)
        cursor = page.next_cursor
    return ExportResult(collected, MAX_PAGES_PER_EXPORT, gave_up=True)
