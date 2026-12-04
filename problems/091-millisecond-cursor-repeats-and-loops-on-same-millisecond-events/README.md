# 091 · Audit-log export showed the same events twice, then looped forever on one page after a bulk import

## Problem
A B2B SaaS product exposes `GET /audit-events?cursor=...` so customers can
pull their audit log into a SIEM. Events are ordered by `created_at`, a
PostgreSQL `timestamptz` with microsecond precision, and a busy tenant writes
several events per millisecond.

Customers reported two symptoms. First, their nightly exports contained
duplicate events, which their SIEM flagged as replayed activity. Then one
customer's export job ran all night: after an admin bulk-imported users,
the API kept returning the same page with the same `next_cursor`, and the
job only stopped when its page limit ran out.

In the simulation (`test_solution.py`: 1,200 events 50 µs to 3 ms apart,
pages of 50), the original endpoint returns **29 duplicates** in 25 pages.
Adding a bulk import of 120 events inside one millisecond makes the client
fetch **1,000 pages** (its safety limit) without ever finishing.

## Root cause
The cursor was the last row's timestamp written with
`isoformat(timespec="milliseconds")`, the default precision of the JSON
serialiser in use, and the next page asked for `created_at > cursor`.

- The cursor is rounded **down**, so rows later in the same millisecond as
  the last row are "after" the cursor and come back on the next page.
- When a whole page falls inside one millisecond, the cursor is the same
  value as the one the client sent, so the next request returns the same page
  forever.
- Even at full precision, a timestamp alone is not unique: rows written in
  the same microsecond would be skipped by `>` or repeated by `>=`.

Rounding to the nearest millisecond instead (as `Math.round` in a JavaScript
client would) does not help; it moves the cursor past rows that have not been
returned yet, so they are skipped instead of repeated.

## Solution
In `solution.py`:

1. `list_events` orders by `(created_at, id)`, a unique and total order.
2. `encode_cursor` stores the last row's **full-precision** timestamp and its
   id, as base64url JSON. Clients treat it as opaque, so nobody re-formats
   it, and the format can change later.
3. The next page resumes at `(created_at, id) > (cursor_time, cursor_id)`,
   which is SQL row-value comparison and can use an index on
   `(created_at, id)`.
4. `decode_cursor` rejects a malformed cursor with `ValueError` (HTTP 400)
   instead of silently starting from the first page.

With the fix, both simulations return every event exactly once (1,200 events
in 25 pages, 1,320 events in 27 pages).

`naive_list_events` keeps the original millisecond cursor for comparison.

## Trade-offs
- The cursor is longer than a timestamp and is not human-readable. Sign it
  (HMAC) if clients must not be able to craft positions.
- Every layer the timestamp passes through must keep microseconds; JavaScript
  `Date` only holds milliseconds, which is one more reason to keep the value
  inside an opaque cursor.
- If rows can be inserted with a `created_at` in the past (clock skew,
  backdated imports), any time-ordered cursor can miss them. Paging by a
  monotonic sequence id (or a commit log position) avoids that.
- Keyset pagination cannot jump to page N; offset pagination can, but it
  shifts when rows are inserted.

## Run
```bash
python -m unittest -v test_solution.py
```
