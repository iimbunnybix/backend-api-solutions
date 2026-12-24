# 132 · The order history screen crashed for every imported order because timestamps on a whole second had no fraction

## Problem
A retailer moved customers from its old shop system to a new platform and imported
their past orders. Right after the migration, the mobile app's "My orders" screen
crashed for every migrated customer. Customers who only had new orders were fine.
Support also had a trickle of the same crash from customers with no imported orders
at all, which nobody could reproduce.

The orders API returned `created_at` like this:

```text
2026-03-01T10:15:42.123456+00:00   # order placed in the new app
2026-03-01T10:15:42+00:00          # order imported from the old system
```

The app's date parser had been written from sample responses that all had six
fractional digits, so the second line threw and took the whole list screen with it.

## Root cause
The API turned datetimes into text with `datetime.isoformat()`. That method **leaves
out the fractional part when `microsecond == 0`**, so the output format depends on the
value. The old system stored whole seconds, so every imported order hit the short
format. New orders hit it whenever the clock landed exactly on a whole second: one of
the 1,000,000 possible microsecond values, which explains the rare crash nobody could
reproduce. `str(datetime)` has the same behaviour and also uses a space instead of `T`.

## Solution
- **One serializer with a fixed format** (`to_api_timestamp`): convert to UTC, write
  exactly three fractional digits with `isoformat(timespec="milliseconds")`, and use the
  `Z` suffix: `2026-03-01T10:15:42.000Z`. Every value produces a 24-character string.
  `timespec` truncates, so `23:59:59.999999` becomes `.999`, never the next second.
- **Naive datetimes are rejected**, because the serializer cannot know which timezone
  they were meant in; guessing would silently shift orders by hours.
- **A strict client parser** (`parse_api_timestamp`) documents and checks the contract
  in the tests.
- **A drop-in variant** (`to_legacy_compatible_timestamp`) always writes six digits in
  the old `+00:00` form, so apps already in the store keep working while the new
  contract rolls out.

## Trade-offs
- Changing the format is a breaking change for existing clients. Ship the six-digit
  variant first, then move to the millisecond `Z` format in a new API version.
- Milliseconds drop the last three digits. If clients use timestamps as cursors or for
  ordering, two events in the same millisecond tie; use an ID as a tie-breaker, or keep
  microseconds.
- Clients should parse leniently (any number of fractional digits, `Z` or an offset);
  servers should emit strictly. Doing only one of the two leaves the next bug waiting.
- Epoch milliseconds as integers avoid string formats entirely, but are unreadable in
  logs and easy to confuse with seconds.

## Run
```bash
python -m unittest -v test_solution.py
```
