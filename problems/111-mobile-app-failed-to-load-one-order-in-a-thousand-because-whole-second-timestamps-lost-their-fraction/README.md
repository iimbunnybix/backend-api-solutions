# 111 · Mobile app failed to load about one order in a thousand, because whole-second timestamps lost their fraction

## Problem
A food-delivery company's orders API returns `created_at` and
`delivered_at` for every order. The API documentation promises RFC 3339
timestamps with microseconds, for example
`2026-12-14T09:30:15.412000+00:00`, and the iOS and Android apps parse them
with exactly that fixed format (`yyyy-MM-dd'T'HH:mm:ss.SSSSSSXXX`).

After launch, a trickle of crash reports said *"Couldn't load order"* on the
order-history screen. They could not be reproduced on test accounts, and
retrying never helped: the same orders failed every time. Support refunded
customers who could not see their receipts, and the history screen hid every
order after the failing one, so heavy users lost access to months of
history.

The orders database stores times with millisecond precision. In the
simulation (100,000 orders over one day, seed 42) **108 timestamps** (about
1 in 926) are rejected by the app's parser.

## Root cause
The API serialized with `datetime.isoformat()`, whose output **changes shape
depending on the value**:

- when `microsecond == 0` it leaves the fraction out entirely:
  `2026-12-14T09:30:15+00:00`;
- for a naive datetime (no `tzinfo`) it leaves the offset out.

With millisecond-precision data, one order in a thousand lands on a whole
second, so its timestamp has no fraction and the strict client parser
rejects it. Tests passed because test fixtures used `datetime.now()`, which
almost never has a zero microsecond.

## Solution
`format_api_timestamp` writes every timestamp in one fixed shape:

- `isoformat(timespec="microseconds")` always writes six fraction digits,
  so a whole second becomes `.000000`;
- the value is converted to UTC first, so every response uses the same
  `+00:00` offset;
- a naive datetime raises `NaiveDatetimeError` instead of being written
  without an offset (guessing a zone would silently shift the time).

The output is always 32 characters, and all 100,000 simulated timestamps
parse on the client.

## Trade-offs
- Clients should also parse leniently (accept an optional fraction and `Z`);
  the server fix protects the clients already in users' hands, which cannot
  be updated quickly.
- Always writing six digits wastes a few bytes when the database only has
  milliseconds; `timespec="milliseconds"` is shorter but must then be what
  the docs promise, because changing the shape later is itself a breaking
  change.
- Rejecting naive datetimes can turn a silent bug into a 500 in code paths
  that were "working"; find them in tests first (for example with a linter
  rule against `datetime.now()` without a zone).
- Epoch numbers avoid formatting entirely but are unreadable in logs and
  ambiguous about seconds versus milliseconds.

## Run
```bash
python -m unittest -v test_solution.py
```
