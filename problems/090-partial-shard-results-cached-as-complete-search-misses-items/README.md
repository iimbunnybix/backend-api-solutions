# 090 · Search kept hiding a quarter of the results for almost a minute after a 20-second shard stall had ended

## Problem
A home-goods store's search API fans out every query to four index shards.
So that one slow shard cannot hang the page, each shard gets a short timeout
and the API returns `200 OK` with whatever arrived in time. A response cache
in front of the API keeps every `200` for 60 seconds, which absorbs most of
the traffic for popular queries like "lamp".

One afternoon a shard stalled for 20 seconds during a JVM garbage-collection
pause. Monitoring showed the shard healthy again right away, but for the
next minute shoppers searching "lamp" saw three lamps instead of four, and
the merchandising team saw a drop in clicks on items stored on that shard.
Nothing was down; the cache was serving an incomplete answer as if it were
complete.

In the simulation (one request per second for 10 minutes, shard-c stalled
from t=110 to t=130), the original cache serves an incomplete result for
**50 seconds after the shard had recovered**.

## Root cause
Degrading gracefully (returning partial results) and caching both made
sense on their own. Together they failed, because the response did not say
it was partial, so the cache treated it like any other `200` and kept it
for the full 60 seconds. The cache entry refreshed at t=120, inside the
stall, and was served until t=180, long after the shard came back at t=130.

## Solution
In `solution.py`:

1. `fan_out_search` records which shards missed the timeout, and
   `SearchResponse.partial` exposes it, so the client can show "some results
   may be missing" and the cache can tell the difference.
2. `CompletenessAwareCache.put` keeps a complete response for 60 s but a
   partial one for only 5 s. The short TTL still absorbs a burst of
   identical queries during the stall, so the healthy shards are not
   hammered, while results heal within seconds of recovery.
3. A partial response never replaces a complete entry that is still fresh;
   a slightly older complete answer is better than a newer incomplete one.
4. `cache_control_header` gives browsers and CDNs the same short
   `max-age` for partial responses.

With the fix, the simulation serves **0** incomplete responses once the shard
is healthy.

`NaiveResponseCache` keeps the original behaviour for comparison.

## Trade-offs
- During the stall itself, users still see partial results; that is the
  point of the per-shard timeout. Mark them in the UI rather than hiding it.
- A 5-second partial TTL means more fan-outs during an outage. Not caching
  partial responses at all heals instantly but sends every request during
  the stall to all shards. Pick the TTL from your traffic.
- Keeping the previous complete entry past its TTL ("serve stale on error")
  is another option, but it serves old prices and stock; it suits slowly
  changing data better than a store catalog.
- The same issue applies to any aggregated response: dashboards that drop a
  failed widget, feeds that skip a failed source. Anything cached must carry
  its completeness.

## Run
```bash
python -m unittest -v test_solution.py
```
