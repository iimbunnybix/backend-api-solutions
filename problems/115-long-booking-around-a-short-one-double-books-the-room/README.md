# 115 · Two customers turned up for the same meeting room because a full-day booking was accepted around a one-hour one

## Problem
A coworking company rents out meeting rooms through its API. The API checks for
conflicts before it saves a booking, and the check had tests. Still, every few
weeks two groups arrived for the same room, and the company refunded one of them.

The complaints had one thing in common: a short booking existed first, and a
longer one was made around it later. In the first test, a room is booked from
12:00 to 13:00. A conference then books it from 09:00 to 17:00, and the API
accepts both. Made in the opposite order, the second booking is refused, which is
why support could not reproduce the problem.

## Root cause
The check asked: "is the **start or the end of the new booking** inside an existing
booking?" For 09:00-17:00 against 12:00-13:00 both answers are no. 09:00 is before
the lunch booking and 17:00 is after it, although the lunch lies completely inside.

Of all 876 overlapping pairs that are possible in an eight-hour day, the old rule
misses 126. All of them are this case.

## Solution
`overlaps` uses one comparison for every case:

`new.start < existing.end and existing.start < new.end`

It is easiest to remember from the other side: two bookings are apart only when
one ends before the other starts. A test compares the rule with a slow
hour-by-hour check for every possible pair, so no case can be forgotten.

Bookings include their start but not their end, so 09:00-10:00 and 10:00-11:00 can
follow each other. `Booking` rejects an end that is not after the start.

In SQL, the same rule is `WHERE start_at < :new_end AND end_at > :new_start`.

## Trade-offs
- The rule does not stop two requests that check at the same moment and then both
  save. The database has to prevent that. PostgreSQL can do both jobs with an
  exclusion constraint on a time range (`EXCLUDE USING gist`); otherwise lock the
  room's row before checking.
- The calendar looks at every booking of the room. With long histories, only load
  bookings near the requested time.
- Cleaning time between bookings is not modelled. Add it to the end of each booking
  before comparing.
- Double bookings that already exist stay in the data. Run the fixed rule over
  future bookings once and call those customers.

## Run
```bash
python -m unittest -v test_solution.py
```
