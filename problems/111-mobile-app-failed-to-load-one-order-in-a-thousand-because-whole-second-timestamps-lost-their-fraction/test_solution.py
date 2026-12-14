import unittest
from datetime import datetime, timedelta, timezone

from solution import (FIXED_TIMESTAMP_LENGTH, NaiveDatetimeError, client_can_parse,
                      count_unparseable, format_api_timestamp, naive_format_timestamp,
                      random_order_timestamps)

ORDER_COUNT = 100_000
SEED = 42
INDIA = timezone(timedelta(hours=5, minutes=30))


def utc_time(microsecond: int) -> datetime:
    """An order time on 14 Dec 2026, 09:30:15 UTC, with the given microsecond."""
    return datetime(2026, 12, 14, 9, 30, 15, microsecond, tzinfo=timezone.utc)


class ReproduceProblem(unittest.TestCase):
    def test_whole_second_timestamp_loses_its_fraction(self):
        self.assertEqual(naive_format_timestamp(utc_time(0)), "2026-12-14T09:30:15+00:00")

    def test_client_rejects_a_whole_second_timestamp(self):
        self.assertFalse(client_can_parse(naive_format_timestamp(utc_time(0))))

    def test_client_accepts_the_same_shape_when_the_fraction_is_non_zero(self):
        self.assertTrue(client_can_parse(naive_format_timestamp(utc_time(412_000))))

    def test_naive_datetime_is_written_without_an_offset(self):
        naive = datetime(2026, 12, 14, 9, 30, 15, 412_000)
        self.assertFalse(client_can_parse(naive_format_timestamp(naive)))

    def test_about_one_order_in_a_thousand_fails_to_load(self):
        timestamps = random_order_timestamps(ORDER_COUNT, SEED)
        self.assertEqual(count_unparseable(timestamps, naive_format_timestamp), 108)


class FixTimestampFormat(unittest.TestCase):
    def test_whole_second_keeps_six_zero_digits(self):
        self.assertEqual(format_api_timestamp(utc_time(0)), "2026-12-14T09:30:15.000000+00:00")

    def test_every_order_timestamp_parses_on_the_client(self):
        timestamps = random_order_timestamps(ORDER_COUNT, SEED)
        self.assertEqual(count_unparseable(timestamps, format_api_timestamp), 0)

    def test_output_always_has_the_same_length(self):
        for microsecond in (0, 1, 999_999):
            with self.subTest(microsecond=microsecond):
                self.assertEqual(len(format_api_timestamp(utc_time(microsecond))), FIXED_TIMESTAMP_LENGTH)

    def test_other_zones_are_converted_to_utc(self):
        india_time = datetime(2026, 12, 14, 15, 0, 15, tzinfo=INDIA)
        self.assertEqual(format_api_timestamp(india_time), "2026-12-14T09:30:15.000000+00:00")

    def test_naive_datetime_is_rejected(self):
        with self.assertRaises(NaiveDatetimeError):
            format_api_timestamp(datetime(2026, 12, 14, 9, 30, 15))

    def test_round_trip_keeps_the_exact_instant(self):
        original = utc_time(1)
        parsed = datetime.strptime(format_api_timestamp(original), "%Y-%m-%dT%H:%M:%S.%f%z")
        self.assertEqual(parsed, original)


if __name__ == "__main__":
    unittest.main()
