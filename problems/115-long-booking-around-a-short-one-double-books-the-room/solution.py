"""Detect every overlap between a new booking and the existing ones.

A room-booking API refused a new booking only when its start or its end fell
inside an existing booking. A long booking that begins before and ends after a
short one has neither end inside it, so it was accepted and the room was sold
twice. The fix uses one rule that covers every case: two bookings overlap when
each of them starts before the other one ends.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable


class InvalidBooking(ValueError):
    """The booking does not end after it starts."""


class RoomTaken(Exception):
    """The room already has a booking during the requested time."""


@dataclass(frozen=True)
class Booking:
    """The room is used from `start` up to, but not including, `end`."""
    customer: str
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        # An empty or backwards booking would slip through any overlap rule.
        if self.end <= self.start:
            raise InvalidBooking("a booking must end after it starts")


def naive_overlaps(new: Booking, existing: Booking) -> bool:
    """Original rule: is one of the new booking's two ends inside the existing one?"""
    starts_inside = existing.start <= new.start < existing.end
    ends_inside = existing.start < new.end <= existing.end
    return starts_inside or ends_inside


def overlaps(new: Booking, existing: Booking) -> bool:
    """Fixed rule: each booking starts before the other one ends.

    It is easiest to see from the opposite side. Two bookings do NOT overlap
    in only two cases: the new one ends before (or exactly when) the existing
    one starts, or it starts after (or exactly when) the existing one ends.
    """
    return new.start < existing.end and existing.start < new.end


OverlapRule = Callable[[Booking, Booking], bool]


@dataclass
class RoomCalendar:
    """All bookings of one room. `overlap_rule` lets the tests compare both rules."""
    overlap_rule: OverlapRule = overlaps
    bookings: list[Booking] = field(default_factory=list)

    def conflicts_with(self, new: Booking) -> list[Booking]:
        """Existing bookings that would share the room with `new`."""
        conflicts = []
        for existing in self.bookings:
            if self.overlap_rule(new, existing):
                conflicts.append(existing)
        return conflicts

    def book(self, new: Booking) -> None:
        """Add the booking, or raise RoomTaken and change nothing."""
        conflicts = self.conflicts_with(new)
        if conflicts:
            first = conflicts[0]
            raise RoomTaken(f"already booked from {first.start} to {first.end}")
        self.bookings.append(new)
