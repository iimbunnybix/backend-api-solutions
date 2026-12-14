"""Serialize API timestamps in one fixed format so strict clients can always parse them.

The orders API wrote `created_at.isoformat()`. Python leaves the fractional
seconds out entirely when the microsecond is 0 ("...T09:30:15+00:00" instead
of "...T09:30:15.000000+00:00"), and leaves the offset out for a naive
datetime. The mobile app parsed timestamps with the fixed format the API docs
promised, so every order created on a whole second failed to load. The fix
always writes microseconds and a UTC offset, and refuses naive datetimes.
"""
from __future__ import annotations

import random
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

# The format the API documentation promises and the mobile app parses with.
# A strict parser (Swift DateFormatter, Java DateTimeFormatter) behaves like
# strptime here: the fraction is mandatory, not optional.
CLIENT_TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%S.%f%z"
# "2026-12-14T09:30:15.123000+00:00" is always this many characters long.
FIXED_TIMESTAMP_LENGTH = 32
# The orders database stores timestamps with millisecond precision.
MICROSECONDS_PER_MILLISECOND = 1000
MILLISECONDS_PER_SECOND = 1000
SECONDS_PER_DAY = 86_400


class NaiveDatetimeError(ValueError):
    """Raised when a datetime without a timezone reaches the API boundary."""


def naive_format_timestamp(moment: datetime) -> str:
    """Original serializer: output shape depends on the value being written."""
    return moment.isoformat()


def format_api_timestamp(moment: datetime) -> str:
    """Write a timestamp in the single documented shape, in UTC.

    timespec="microseconds" forces the fraction even when it is zero, so the
    output never changes shape depending on the value.
    """
    if moment.tzinfo is None or moment.utcoffset() is None:
        # Guessing a zone here would silently shift the time; fail loudly instead.
        raise NaiveDatetimeError(f"timestamp {moment!r} has no timezone")
    in_utc = moment.astimezone(timezone.utc)
    return in_utc.isoformat(timespec="microseconds")


def client_can_parse(text: str) -> bool:
    """True if the mobile app's strict parser accepts this timestamp."""
    try:
        datetime.strptime(text, CLIENT_TIMESTAMP_FORMAT)
    except ValueError:
        return False
    return True


def random_order_timestamps(count: int, seed: int) -> list[datetime]:
    """Order creation times over one day, at the database's millisecond precision."""
    generator = random.Random(seed)
    day_start = datetime(2026, 11, 27, tzinfo=timezone.utc)
    milliseconds_in_day = SECONDS_PER_DAY * MILLISECONDS_PER_SECOND
    timestamps = []
    for _ in range(count):
        offset_ms = generator.randrange(milliseconds_in_day)
        timestamps.append(day_start + timedelta(microseconds=offset_ms * MICROSECONDS_PER_MILLISECOND))
    return timestamps


def count_unparseable(timestamps: list[datetime], serializer: Callable[[datetime], str]) -> int:
    """How many serialized timestamps the mobile app rejects."""
    failures = 0
    for moment in timestamps:
        if not client_can_parse(serializer(moment)):
            failures += 1
    return failures
