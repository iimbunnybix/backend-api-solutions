import unittest
from datetime import date, datetime, timedelta, timezone

from solution import (DateFieldError, client_displayed_date, client_resave_payload, greeting_due,
                      is_birthday_on, original_client_displayed_date, original_client_resave_payload,
                      original_greeting_due, original_parse_date_of_birth,
                      original_serialise_date_of_birth, parse_date_of_birth, serialise_date_of_birth)

# Fixed UTC offsets stand in for phones in each city (no daylight saving needed here).
NEW_YORK = timezone(timedelta(hours=-5))
LOS_ANGELES = timezone(timedelta(hours=-8))
LONDON = timezone.utc
MUMBAI = timezone(timedelta(hours=5, minutes=30))
TOKYO = timezone(timedelta(hours=9))
CLIENT_ZONES = {"New York": NEW_YORK, "Los Angeles": LOS_ANGELES, "London": LONDON,
                "Mumbai": MUMBAI, "Tokyo": TOKYO}

DATE_OF_BIRTH = date(1990, 3, 15)
STORED_AS_MIDNIGHT_UTC = datetime(1990, 3, 15, tzinfo=timezone.utc)
# 09:00 in New York on 14 March and on 15 March 2027: when the greeting job runs.
NEW_YORK_MORNING_MARCH_14 = datetime(2027, 3, 14, 14, 0, tzinfo=timezone.utc)
NEW_YORK_MORNING_MARCH_15 = datetime(2027, 3, 15, 14, 0, tzinfo=timezone.utc)


class ReproduceProblem(unittest.TestCase):
    def setUp(self):
        self.payload = original_serialise_date_of_birth(STORED_AS_MIDNIGHT_UTC)

    def test_date_of_birth_is_sent_as_midnight_utc(self):
        self.assertEqual(self.payload, "1990-03-15T00:00:00Z")

    def test_new_york_app_shows_the_day_before(self):
        self.assertEqual(original_client_displayed_date(self.payload, NEW_YORK), date(1990, 3, 14))

    def test_every_client_west_of_utc_shows_the_wrong_date(self):
        wrong = [city for city, zone in CLIENT_ZONES.items()
                 if original_client_displayed_date(self.payload, zone) != DATE_OF_BIRTH]
        self.assertEqual(wrong, ["New York", "Los Angeles"])

    def test_each_save_from_new_york_loses_another_day(self):
        payload = self.payload
        for _ in range(3):
            shown = original_client_displayed_date(payload, NEW_YORK)
            stored = original_parse_date_of_birth(original_client_resave_payload(shown))
            payload = original_serialise_date_of_birth(stored)
        self.assertEqual(payload, "1990-03-12T00:00:00Z")

    def test_birthday_greeting_goes_out_a_day_early(self):
        self.assertTrue(original_greeting_due(STORED_AS_MIDNIGHT_UTC, NEW_YORK, NEW_YORK_MORNING_MARCH_14))

    def test_no_greeting_on_the_real_birthday(self):
        self.assertFalse(original_greeting_due(STORED_AS_MIDNIGHT_UTC, NEW_YORK, NEW_YORK_MORNING_MARCH_15))


class FixSendsPlainDates(unittest.TestCase):
    def test_date_of_birth_is_sent_without_time_or_offset(self):
        self.assertEqual(serialise_date_of_birth(DATE_OF_BIRTH), "1990-03-15")

    def test_every_client_shows_the_same_date(self):
        payload = serialise_date_of_birth(DATE_OF_BIRTH)
        for zone in CLIENT_ZONES.values():
            self.assertEqual(client_displayed_date(payload, zone), DATE_OF_BIRTH)

    def test_repeated_saves_from_los_angeles_keep_the_date(self):
        payload = serialise_date_of_birth(DATE_OF_BIRTH)
        for _ in range(3):
            payload = client_resave_payload(client_displayed_date(payload, LOS_ANGELES))
        self.assertEqual(parse_date_of_birth(payload), DATE_OF_BIRTH)

    def test_serialising_a_datetime_is_refused(self):
        with self.assertRaises(DateFieldError):
            serialise_date_of_birth(STORED_AS_MIDNIGHT_UTC)


class FixRejectsDatetimeInput(unittest.TestCase):
    def test_midnight_utc_string_is_rejected(self):
        with self.assertRaises(DateFieldError):
            parse_date_of_birth("1990-03-15T00:00:00Z")

    def test_string_with_offset_is_rejected(self):
        with self.assertRaises(DateFieldError):
            parse_date_of_birth("1990-03-15+05:30")

    def test_compact_date_is_rejected(self):
        with self.assertRaises(DateFieldError):
            parse_date_of_birth("19900315")

    def test_impossible_date_is_rejected(self):
        with self.assertRaises(DateFieldError):
            parse_date_of_birth("1990-02-30")


class FixGreetsOnTheRightDay(unittest.TestCase):
    def test_greeting_is_due_on_the_birthday_in_new_york(self):
        self.assertTrue(greeting_due(DATE_OF_BIRTH, NEW_YORK, NEW_YORK_MORNING_MARCH_15))

    def test_greeting_is_not_due_the_day_before(self):
        self.assertFalse(greeting_due(DATE_OF_BIRTH, NEW_YORK, NEW_YORK_MORNING_MARCH_14))

    def test_leap_day_birthday_is_greeted_on_28_february_in_other_years(self):
        self.assertTrue(is_birthday_on(date(1992, 2, 29), date(2027, 2, 28)))

    def test_leap_day_birthday_is_not_greeted_on_28_february_in_leap_years(self):
        self.assertFalse(is_birthday_on(date(1992, 2, 29), date(2028, 2, 28)))


if __name__ == "__main__":
    unittest.main()
