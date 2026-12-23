# 130 · A few API customers were rate limited forever because a worker died between INCR and EXPIRE

## Problem
A public API limits each API key to 100 requests per 60-second window, with the
counter kept in Redis. Every few weeks a partner opened a ticket: all their calls had
returned `429 Too Many Requests` for days, even at night when they sent almost nothing.
On-call "fixed" each one by deleting the partner's Redis key, and the ticket was closed
as a mystery. Every case lined up with a deploy or an out-of-memory kill of an API worker.

## Root cause
The limiter used two separate commands:

```text
count = INCR ratelimit:<key>
if count == 1: EXPIRE ratelimit:<key> 60
```

The expiry is set only by the request that creates the counter. If that one request's
worker is killed, or its connection drops, after `INCR` and before `EXPIRE`, the counter
exists with **no TTL**. Nothing ever sets one later, because every later request sees
`count > 1`. The counter keeps growing, and once it passes 100 the key is blocked until a
human deletes it. The tests reproduce this: a month after the crash the key is still
refused.

## Solution
- **One atomic operation**: `incr_with_ttl` increments and sets the TTL if the key has
  none, as one step. In Redis that is a small Lua script (or `MULTI`/`EXEC`), so no crash
  can land between the two halves.
- It checks "has no TTL" instead of "count is 1", so a counter stranded by the old code
  heals on its next request.
- It never extends an existing TTL, so steady traffic cannot keep one window open forever.
- `repair_keys_without_ttl` is a one-off cleanup for keys stranded before the deploy.

## Trade-offs
- A Lua script runs on the Redis server and blocks it briefly; keep it to these two
  commands.
- `SET key 0 EX 60 NX` followed by `INCR` is a common alternative, but it is still two
  commands: if the window expires between them, `INCR` creates a key without TTL again.
- A fixed window still lets up to twice the limit through around a window boundary; a
  sliding window or token bucket fixes that, but needs the same atomicity.
- An alert on rate-limit keys without a TTL catches any other code path with the same bug.

## Run
```bash
python -m unittest -v test_solution.py
```
