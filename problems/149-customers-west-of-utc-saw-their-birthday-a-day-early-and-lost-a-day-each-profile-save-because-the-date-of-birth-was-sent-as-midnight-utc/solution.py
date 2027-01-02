"""Send a date of birth as a plain calendar date, never as midnight UTC.

The profile API stored each customer's date of birth as a datetime at
midnight UTC and returned it as "1990-03-15T00:00:00Z". Apps west of UTC
converted that instant to local time (the evening of March 14), so they showed
the wrong birthday, the greeting job congratulated people a day early, and the
app sent the shown date back in the same format, losing one more day per save.

The fix models the value as ``datetime.date``, serialises it as "YYYY-MM-DD",
refuses datetime strings for the field, and never runs it through a timezone.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone, tzinfo

# The only wire format accepted for a date-only field.
DATE_ONLY_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Someone born on 29 February is greeted on 28 February in other years.
LEAP_DAY = (2, 29)
LEAP_DAY_FALLBACK = (2, 28)


class DateFieldError(ValueError):
    """A date-only field received something that is not a plain calendar date."""


# --- the original, buggy version ---------------------------------------------
def original_serialise_date_of_birth(stored: datetime) -> str:
    """Original API: the date of birth is a UTC datetime at midnight."""
    return stored.strftime("%Y-%m-%dT%H:%M:%SZ")


def original_parse_date_of_birth(text: str) -> datetime:
    """Original API: accepts any ISO datetime and keeps it at midnight UTC of its UTC date."""
    instant = datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
    return instant.replace(hour=0, minute=0, second=0, microsecond=0)


def original_client_displayed_date(payload: str, client_zone: tzinfo) -> date:
    """What the app showed: the instant converted to the phone's timezone, then its date."""
    instant = datetime.fromisoformat(payload.replace("Z", "+00:00"))
    # Converting an instant is right for timestamps, wrong for a birthday.
    return instant.astimezone(client_zone).date()


def original_client_resave_payload(displayed: date) -> str:
    """The app sent the date it showed back in the format it had received."""
    return displayed.strftime("%Y-%m-%dT00:00:00Z")


def original_greeting_due(stored: datetime, customer_zone: tzinfo, now: datetime) -> bool:
    """Original greeting job: compares month and day after converting both to local time."""
    birthday = stored.astimezone(customer_zone).date()
    today = now.astimezone(customer_zone).date()
    return (birthday.month, birthday.day) == (today.month, today.day)


# --- the fix -------------------------------------------------------------------
def serialise_date_of_birth(date_of_birth: date) -> str:
    """Return the date as "YYYY-MM-DD", with no time and no offset to convert."""
    # datetime is a subclass of date, so a datetime would slip through silently.
    if isinstance(date_of_birth, datetime):
        raise DateFieldError("date of birth must be a date, not a datetime")
    return date_of_birth.isoformat()


def parse_date_of_birth(text: str) -> date:
    """Parse a "YYYY-MM-DD" string; refuse datetimes and other formats."""
    # A time or offset means the sender treated the value as an instant.
    if not DATE_ONLY_PATTERN.match(text):
        raise DateFieldError(f"date of birth must be YYYY-MM-DD, got {text!r}")
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise DateFieldError(f"date of birth is not a real date: {text!r}") from error


def client_displayed_date(payload: str, client_zone: tzinfo) -> date:
    """What a fixed app shows: the calendar date as sent, whatever the phone's timezone."""
    # The zone is deliberately unused: a birthday is the same date everywhere.
    return parse_date_of_birth(payload)


def client_resave_payload(displayed: date) -> str:
    """A fixed app sends the date back exactly as it shows it."""
    return serialise_date_of_birth(displayed)


def is_birthday_on(date_of_birth: date, local_today: date) -> bool:
    """True when ``local_today`` (already in the customer's zone) is their birthday."""
    birthday = (date_of_birth.month, date_of_birth.day)
    today = (local_today.month, local_today.day)
    if birthday == LEAP_DAY and not _is_leap_year(local_today.year):
        return today == LEAP_DAY_FALLBACK
    return birthday == today


def greeting_due(date_of_birth: date, customer_zone: tzinfo, now: datetime) -> bool:
    """Convert only *now* to the customer's zone; the birthday itself is never converted."""
    return is_birthday_on(date_of_birth, now.astimezone(customer_zone).date())


def _is_leap_year(year: int) -> bool:
    """Gregorian leap year rule."""
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
