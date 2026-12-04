import random
import unittest
from datetime import datetime, timedelta

from solution import (MAX_PAGES_PER_EXPORT, Event, decode_cursor, encode_cursor,
                      export_all, list_events, naive_list_events)

START = datetime(2026, 11, 2, 9, 0, 0)
PAGE_SIZE = 50
NORMAL_EVENTS = 1000
EVENTS_AFTER_IMPORT = 200
BULK_IMPORT_SIZE = 120
BULK_SPACING_MICROSECONDS = 5     # 120 rows * 5 us = 0.6 ms: one millisecond


def steady_traffic(first_id: int, start: datetime, count: int,
                   rng: random.Random) -> list[Event]:
    """Events 50 us to 3 ms apart, so neighbours often share a millisecond."""
    events = []
    timestamp = start
    for offset in range(count):
        timestamp += timedelta(microseconds=rng.randint(50, 3000))
        events.append(Event(first_id + offset, timestamp))
    return events


def bulk_import(first_id: int, start: datetime) -> list[Event]:
    """A batch job writing 120 rows inside a single millisecond."""
    events = []
    for offset in range(BULK_IMPORT_SIZE):
        moment = start + timedelta(microseconds=BULK_SPACING_MICROSECONDS * offset)
        events.append(Event(first_id + offset, moment))
    return events


def audit_log(with_bulk_import: bool, seed: int = 7) -> list[Event]:
    """Steady traffic, optionally a bulk import, then more steady traffic."""
    rng = random.Random(seed)
    events = steady_traffic(1, START, NORMAL_EVENTS, rng)
    next_start = events[-1].created_at + timedelta(seconds=1)
    if with_bulk_import:
        events += bulk_import(len(events) + 1, next_start)
        next_start = events[-1].created_at + timedelta(seconds=1)
    events += steady_traffic(len(events) + 1, next_start, EVENTS_AFTER_IMPORT, rng)
    return events


def same_millisecond_events() -> list[Event]:
    """Three rows inside the same millisecond (00:00:00.123)."""
    return [Event(10, datetime(2026, 1, 1, 0, 0, 0, 123100)),
            Event(11, datetime(2026, 1, 1, 0, 0, 0, 123400)),
            Event(12, datetime(2026, 1, 1, 0, 0, 0, 123900))]


class ReproduceProblem(unittest.TestCase):
    def test_rows_in_the_same_millisecond_are_shown_on_two_pages(self):
        first = naive_list_events(same_millisecond_events(), None, page_size=2)
        second = naive_list_events(same_millisecond_events(), first.next_cursor, page_size=2)
        # Page one was [10, 11]; page two starts over with the same rows.
        self.assertEqual([event.event_id for event in second.events], [10, 11])

    def test_steady_traffic_export_contains_duplicates(self):
        result = export_all(naive_list_events, audit_log(with_bulk_import=False), PAGE_SIZE)
        duplicates = len(result.event_ids) - len(set(result.event_ids))
        self.assertEqual(duplicates, 29)

    def test_bulk_import_makes_the_export_loop_until_the_page_limit(self):
        result = export_all(naive_list_events, audit_log(with_bulk_import=True), PAGE_SIZE)
        self.assertTrue(result.gave_up)
        self.assertEqual(result.pages_fetched, MAX_PAGES_PER_EXPORT)


class FixLosslessCursor(unittest.TestCase):
    def test_steady_traffic_export_has_every_row_exactly_once(self):
        events = audit_log(with_bulk_import=False)
        result = export_all(list_events, events, PAGE_SIZE)
        self.assertEqual(result.event_ids, [event.event_id for event in events])

    def test_bulk_import_export_finishes_with_every_row_once(self):
        events = audit_log(with_bulk_import=True)
        result = export_all(list_events, events, PAGE_SIZE)
        self.assertFalse(result.gave_up)
        self.assertEqual(sorted(result.event_ids), [event.event_id for event in events])
        self.assertEqual(len(result.event_ids), len(set(result.event_ids)))

    def test_identical_timestamps_are_split_by_id(self):
        moment = datetime(2026, 1, 1, 12, 0, 0, 500000)
        events = [Event(event_id, moment) for event_id in range(1, 6)]
        result = export_all(list_events, events, page_size=2)
        self.assertEqual(result.event_ids, [1, 2, 3, 4, 5])

    def test_cursor_round_trips_microseconds_and_id(self):
        event = Event(42, datetime(2026, 1, 1, 0, 0, 0, 123456))
        self.assertEqual(decode_cursor(encode_cursor(event)), (event.created_at, 42))

    def test_tampered_cursor_is_rejected(self):
        with self.assertRaises(ValueError):
            list_events(same_millisecond_events(), "not-a-cursor!", page_size=2)

    def test_empty_log_returns_one_empty_page(self):
        page = list_events([], None)
        self.assertEqual(page.events, [])
        self.assertIsNone(page.next_cursor)

    def test_page_exactly_filling_the_log_ends_with_an_empty_page(self):
        events = same_millisecond_events()
        result = export_all(list_events, events, page_size=3)
        self.assertEqual(result.event_ids, [10, 11, 12])
        self.assertEqual(result.pages_fetched, 2)


if __name__ == "__main__":
    unittest.main()
