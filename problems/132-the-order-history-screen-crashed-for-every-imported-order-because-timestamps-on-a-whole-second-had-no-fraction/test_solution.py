import unittest
from datetime import datetime, timedelta, timezone

from solution import (TimestampFormatError, legacy_client_parse, naive_serialize,
                      parse_api_timestamp, render_order_history, to_api_timestamp,
                      to_legacy_compatible_timestamp)

UTC = timezone.utc
INDIA = timezone(timedelta(hours=5, minutes=30))


def app_created_order() -> datetime:
    return datetime(2026, 3, 1, 10, 15, 42, 123456, tzinfo=UTC)


def imported_order() -> datetime:
    """Orders imported from the old shop system only have whole seconds."""
    return datetime(2026, 3, 1, 10, 15, 42, tzinfo=UTC)


class ReproduceProblem(unittest.TestCase):
    def test_isoformat_drops_the_fraction_on_a_whole_second(self):
        self.assertEqual(naive_serialize(app_created_order()), "2026-03-01T10:15:42.123456+00:00")
        self.assertEqual(naive_serialize(imported_order()), "2026-03-01T10:15:42+00:00")

    def test_app_parses_orders_with_a_fraction(self):
        rows = render_order_history([app_created_order()], naive_serialize, legacy_client_parse)
        self.assertEqual(rows, ["01 Mar 2026 10:15"])

    def test_one_imported_order_breaks_the_whole_history_screen(self):
        orders = [app_created_order(), imported_order(), app_created_order()]
        with self.assertRaises(TimestampFormatError):
            render_order_history(orders, naive_serialize, legacy_client_parse)

    def test_str_uses_a_space_and_has_the_same_problem(self):
        self.assertEqual(str(imported_order()), "2026-03-01 10:15:42+00:00")


class FixFixedFormatSerializer(unittest.TestCase):
    def test_whole_second_still_has_three_fractional_digits(self):
        self.assertEqual(to_api_timestamp(imported_order()), "2026-03-01T10:15:42.000Z")

    def test_microseconds_are_cut_to_milliseconds(self):
        self.assertEqual(to_api_timestamp(app_created_order()), "2026-03-01T10:15:42.123Z")

    def test_fraction_is_truncated_not_rounded_into_the_next_second(self):
        almost_next_second = datetime(2026, 12, 31, 23, 59, 59, 999999, tzinfo=UTC)
        self.assertEqual(to_api_timestamp(almost_next_second), "2026-12-31T23:59:59.999Z")

    def test_other_timezones_are_converted_to_utc(self):
        local = datetime(2026, 3, 1, 15, 45, 42, tzinfo=INDIA)
        self.assertEqual(to_api_timestamp(local), "2026-03-01T10:15:42.000Z")

    def test_naive_datetime_is_rejected(self):
        with self.assertRaises(ValueError):
            to_api_timestamp(datetime(2026, 3, 1, 10, 15, 42))

    def test_every_order_renders_with_the_strict_parser(self):
        orders = [app_created_order(), imported_order()]
        rows = render_order_history(orders, to_api_timestamp, parse_api_timestamp)
        self.assertEqual(rows, ["01 Mar 2026 10:15", "01 Mar 2026 10:15"])

    def test_round_trip_keeps_the_moment_to_the_millisecond(self):
        parsed = parse_api_timestamp(to_api_timestamp(app_created_order()))
        self.assertEqual(parsed, datetime(2026, 3, 1, 10, 15, 42, 123000, tzinfo=UTC))

    def test_output_has_the_same_length_for_every_value(self):
        lengths = set()
        for microsecond in (0, 1, 999, 1000, 500000, 999999):
            moment = imported_order().replace(microsecond=microsecond)
            lengths.add(len(to_api_timestamp(moment)))
        self.assertEqual(lengths, {24})


class FixStrictParser(unittest.TestCase):
    def test_strict_parser_rejects_missing_fraction(self):
        with self.assertRaises(TimestampFormatError):
            parse_api_timestamp("2026-03-01T10:15:42Z")

    def test_strict_parser_rejects_an_offset_instead_of_z(self):
        with self.assertRaises(TimestampFormatError):
            parse_api_timestamp("2026-03-01T10:15:42.000+00:00")


class FixLegacyCompatibleSerializer(unittest.TestCase):
    def test_old_app_parses_whole_second_orders_too(self):
        orders = [app_created_order(), imported_order()]
        rows = render_order_history(orders, to_legacy_compatible_timestamp, legacy_client_parse)
        self.assertEqual(len(rows), 2)

    def test_whole_second_gets_six_zero_digits(self):
        self.assertEqual(to_legacy_compatible_timestamp(imported_order()),
                         "2026-03-01T10:15:42.000000+00:00")


if __name__ == "__main__":
    unittest.main()
