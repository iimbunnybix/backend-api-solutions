import unittest
from datetime import datetime

from solution import Booking, InvalidBooking, RoomCalendar, RoomTaken, naive_overlaps, overlaps

SLOTS_PER_DAY = 8


def booking(start_hour: int, end_hour: int, customer: str = "new") -> Booking:
    """A booking on one fixed day, given in whole hours."""
    return Booking(customer, datetime(2026, 12, 18, start_hour), datetime(2026, 12, 18, end_hour))


def every_booking() -> list[Booking]:
    """Every possible booking in an 8-hour day."""
    bookings = []
    for start_hour in range(SLOTS_PER_DAY):
        for end_hour in range(start_hour + 1, SLOTS_PER_DAY + 1):
            bookings.append(booking(start_hour, end_hour))
    return bookings


def share_an_hour(first: Booking, second: Booking) -> bool:
    """Slow but obviously correct check: compare the bookings hour by hour."""
    first_hours = set(range(first.start.hour, first.end.hour))
    second_hours = set(range(second.start.hour, second.end.hour))
    return bool(first_hours & second_hours)


class ReproduceProblem(unittest.TestCase):
    def test_all_day_booking_is_accepted_around_a_lunch_booking(self):
        calendar = RoomCalendar(naive_overlaps)
        calendar.book(booking(12, 13, "lunch"))
        calendar.book(booking(9, 17, "conference"))
        self.assertEqual(len(calendar.bookings), 2)

    def test_same_two_bookings_in_the_other_order_are_refused(self):
        calendar = RoomCalendar(naive_overlaps)
        calendar.book(booking(9, 17, "conference"))
        with self.assertRaises(RoomTaken):
            calendar.book(booking(12, 13, "lunch"))

    def test_naive_rule_misses_126_of_876_overlapping_pairs(self):
        overlapping, missed = 0, 0
        for new in every_booking():
            for existing in every_booking():
                if share_an_hour(new, existing):
                    overlapping += 1
                    if not naive_overlaps(new, existing):
                        missed += 1
        self.assertEqual((missed, overlapping), (126, 876))


class FixOverlapRule(unittest.TestCase):
    def test_rule_agrees_with_the_hour_by_hour_check_for_every_pair(self):
        for new in every_booking():
            for existing in every_booking():
                self.assertEqual(overlaps(new, existing), share_an_hour(new, existing),
                                 (new, existing))

    def test_bookings_that_only_touch_do_not_overlap(self):
        self.assertFalse(overlaps(booking(9, 10), booking(10, 11)))
        self.assertFalse(overlaps(booking(10, 11), booking(9, 10)))


class FixRoomCalendar(unittest.TestCase):
    def test_long_booking_around_a_short_one_is_refused(self):
        calendar = RoomCalendar()
        calendar.book(booking(12, 13, "lunch"))
        with self.assertRaises(RoomTaken):
            calendar.book(booking(9, 17, "conference"))
        self.assertEqual(len(calendar.bookings), 1)

    def test_back_to_back_bookings_are_accepted(self):
        calendar = RoomCalendar()
        for hour in range(9, 12):
            calendar.book(booking(hour, hour + 1))
        self.assertEqual(len(calendar.bookings), 3)

    def test_all_conflicts_are_listed(self):
        calendar = RoomCalendar()
        calendar.book(booking(10, 11, "first"))
        calendar.book(booking(14, 15, "second"))
        conflicts = calendar.conflicts_with(booking(9, 17))
        self.assertEqual([conflict.customer for conflict in conflicts], ["first", "second"])

    def test_empty_and_backwards_bookings_are_rejected(self):
        with self.assertRaises(InvalidBooking):
            booking(10, 10)
        with self.assertRaises(InvalidBooking):
            booking(11, 10)


if __name__ == "__main__":
    unittest.main()
