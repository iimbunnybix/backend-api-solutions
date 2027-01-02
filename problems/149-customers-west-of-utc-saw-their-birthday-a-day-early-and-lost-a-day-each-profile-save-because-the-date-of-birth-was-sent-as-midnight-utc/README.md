# 149 · Customers west of UTC saw their birthday a day early and lost another day every time they saved their profile

## Problem
A cosmetics retailer's customer API stores each member's date of birth for
the loyalty programme: a birthday discount email goes out on the day, and the
app's profile screen shows the date. The backend kept the field as a
timezone-aware datetime at midnight UTC and returned it as
`"1990-03-15T00:00:00Z"`.

After the shop launched in North America, support got a steady stream of
tickets: "my birthday coupon came a day early and expired before my
birthday", "my profile shows the wrong date of birth", and, worst, "every
time I change my address my birthday moves back a day". Customers who had
edited their profile several times had dates of birth days off, and some
failed the age check for age-restricted products.

In the tests, five phones read the same value. New York (UTC-5) converts the
instant to **19:00 on 14 March** and Los Angeles (UTC-8) to **16:00 on 14
March**, so **2 of 5** clients show the wrong date; London, Mumbai and Tokyo
are fine. Three profile saves from New York turn `1990-03-15` into
`1990-03-12`. The greeting job, running at 09:00 New York time, sends the
greeting on **14 March** and not on the 15th.

## Root cause
A date of birth is a calendar date, not a moment in time. Encoding it as
"midnight UTC" turns it into an instant, and every correct tool that handles
instants (JavaScript `Date`, mobile date libraries, `astimezone`) then
converts it to local time. West of UTC, midnight UTC is still the previous
evening, so the local date is one day earlier.

The app then sent the date it showed back in the format it had received
(`"1990-03-14T00:00:00Z"`), and the server accepted it as the new value. Each
round trip through a western phone shifted the stored date one more day.
The greeting job made the same mistake on the server side by converting the
stored instant to the customer's zone before comparing month and day.

## Solution
- The date of birth is a `datetime.date`. `serialise_date_of_birth` writes
  `"YYYY-MM-DD"` with no time and no offset, so there is nothing for a client
  to convert. It refuses a `datetime` (a subclass of `date`, which would
  otherwise pass silently).
- `parse_date_of_birth` accepts only `YYYY-MM-DD`. A string with a time or an
  offset (`"1990-03-15T00:00:00Z"`, `"1990-03-15+05:30"`), a compact date and
  an impossible date all raise `DateFieldError`, so an old app build cannot
  write a shifted instant back. The API should answer these with `422`.
- `greeting_due` converts only *now* to the customer's zone to find their
  local "today", and compares that with the stored date unchanged. A 29
  February birthday is greeted on 28 February in non-leap years.
- The `original_...` functions keep the buggy behaviour for comparison.

## Trade-offs
- Rejecting datetime strings breaks old app versions that still send
  `T00:00:00Z`; ship the app change first, or accept that one exact form for a
  transition period and log who sends it.
- Already-corrupted rows cannot be repaired from the data alone: the server
  cannot tell a real 12 March birthday from a 15 March one that lost three
  days. Use an audit log of edits, or ask affected customers to confirm.
- Keep the column a SQL `DATE`, not `TIMESTAMP WITH TIME ZONE`; ORMs and
  drivers otherwise reintroduce the midnight instant on the way in or out.
- The same rule applies to any date-only value: due dates, holidays, a hotel
  check-in date. Use an instant plus a timezone only for things that happen
  at a moment.

## Run
```bash
python -m unittest -v test_solution.py
```
