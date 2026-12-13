# 109 · Partner locked out of the API for hours because rejected retries counted against its rate limit

## Problem
A logistics platform's public API allows each API key 100 requests per rolling
60 seconds and answers `429 Too Many Requests` above that. After a partner
re-synced its catalogue, its integration hit the limit and then never
recovered: every call failed with 429 for the rest of the afternoon, even
though its steady traffic was well inside the published quota once the
sync burst was over. Shipments from that partner stopped being booked until an
engineer cleared its key by hand.

The partner's SDK ignored `Retry-After` and retried each failed call every
0.5 s, which is common in hand-written clients. In the simulation (a burst of
150 requests at t=0, then a request every 0.5 s for an hour) the original
limiter admits **100 requests and then 0 for the whole hour** (7,250 rejected).

## Root cause
The limiter is a sliding log: it keeps a timestamp per request and admits a
request if the log for the last 60 s has at most 100 entries. **It appended
the timestamp before deciding, for rejected requests as well.** A rejected
request therefore took up room in the window just like an admitted one. A
client retrying at 120 requests/minute kept 120 entries in every 60-second
window, so the count never dropped to 100 and the client's own rejections kept
it locked out indefinitely. A limit meant to cap admitted work had become a
limit on attempts.

## Solution
`SlidingLogLimiter` logs only requests it admits:

1. Drop timestamps older than the window.
2. If fewer than 100 remain, log `now` and admit.
3. Otherwise reject **without logging**, and return `retry_after_seconds`:
   the moment the oldest admitted request leaves the window, which is exactly
   when a retry will succeed. The API sends it as `Retry-After`.

With the same aggressive client the first retry succeeds at **60 s**, and the
client gets its full allowance every minute: **6,001 admitted** in the hour
(100 per minute plus the one at t=3,600 s). A client that retries once a
second, which never exceeded the limit after the burst, sees identical results
with both limiters.

## Trade-offs
- Not counting rejections means a misbehaving client can send unlimited
  rejected requests. Rejections are cheap, but if they still cost too much
  (TLS, auth lookups) add a separate, much higher abuse limit on attempts at
  the edge, with its own short lockout, instead of mixing the two in one log.
- A sliding log stores one timestamp per admitted request per key (100 here).
  For large limits a sliding-window counter or token bucket (problem 002) uses
  constant memory, at the cost of approximate counts.
- `Retry-After` only helps clients that honour it; publish it in the SDK and
  documentation so retries line up with the window instead of polling.

## Run
```bash
python -m unittest -v test_solution.py
```
