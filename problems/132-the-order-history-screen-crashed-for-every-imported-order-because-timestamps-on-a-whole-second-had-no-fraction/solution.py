"""Timestamps on a whole second broke the mobile app's date parser.

The orders API turned datetimes into text with ``datetime.isoformat()``. That
method silently drops the fractional part when ``microsecond == 0``, so the API
sent two formats: ``2026-03-01T10:15:42.123456+00:00`` for most orders and
``2026-03-01T10:15:42+00:00`` for orders created on a whole second, which is
every order imported from a system that stores whole seconds. The app's parser
expected the fraction and crashed on those rows.

The fix routes every timestamp through one serializer with a fixed format:
UTC, exactly three fractional digits, ``Z`` suffix. Naive datetimes are
rejected instead of being guessed. A drop-in variant keeps the old six-digit
format for clients that cannot change yet.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

# The format the mobile team built their parser from, using sample responses.
LEGACY_CLIENT_PATTERN = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}[+-]\d{2}:\d{2}")
# The documented contract of the fixed API: always milliseconds, always UTC.
API_TIMESTAMP_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z")
API_STRPTIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%f%z"


class TimestampFormatError(ValueError):
    """Raised by a client parser for text that does not match its format."""


def naive_serialize(moment: datetime) -> str:
    """Original serializer: output length depends on the value."""
    return moment.isoformat()


def legacy_client_parse(text: str) -> datetime:
    """The app's parser, written against samples that all had six digits."""
    if not LEGACY_CLIENT_PATTERN.fullmatch(text):
        raise TimestampFormatError(f"unexpected timestamp: {text!r}")
    return datetime.fromisoformat(text)


def require_timezone(moment: datetime) -> None:
    """Refuse naive datetimes: we cannot know which zone they were meant in."""
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("naive datetime: attach a timezone before serializing")


def to_api_timestamp(moment: datetime) -> str:
    """Serialize as UTC with exactly three fractional digits and a 'Z' suffix.

    timespec="milliseconds" always writes the fraction, even when it is zero,
    and truncates rather than rounds, so 10:15:42.9999 never becomes 10:15:43.
    """
    require_timezone(moment)
    in_utc = moment.astimezone(timezone.utc)
    text = in_utc.isoformat(timespec="milliseconds")
    # isoformat writes UTC as "+00:00"; the contract uses the shorter "Z".
    return text.replace("+00:00", "Z")


def to_legacy_compatible_timestamp(moment: datetime) -> str:
    """Drop-in fix for existing clients: always six digits, UTC offset form."""
    require_timezone(moment)
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def parse_api_timestamp(text: str) -> datetime:
    """Strict client-side parser for the fixed format."""
    if not API_TIMESTAMP_PATTERN.fullmatch(text):
        raise TimestampFormatError(f"unexpected timestamp: {text!r}")
    return datetime.strptime(text, API_STRPTIME_FORMAT)


def render_order_history(created_at_values: list[datetime], serialize, parse) -> list[str]:
    """Simulate the API serializing orders and the app parsing them.

    Returns the rows the app could show; raises on the first row it cannot
    parse, like the app's list screen did.
    """
    rows = []
    for created_at in created_at_values:
        parsed = parse(serialize(created_at))
        rows.append(parsed.strftime("%d %b %Y %H:%M"))
    return rows
