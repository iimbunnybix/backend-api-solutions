# 105 · Prices changed, but the API served the old prices for days after a reboot

## Problem
A retail pricing API runs on a few dozen VMs. Each process keeps a local
cache of computed prices with a 5-minute TTL, and on shutdown it writes the
cache to a local snapshot file so the next process starts warm instead of
sending thousands of queries to the pricing database at once. After a kernel
patch rebooted the fleet, merchandisers changed prices for a weekend sale, but
customers kept seeing the old prices on product pages, and some orders were
charged the old price. A second, smaller symptom: when a VM was replaced and
its snapshot copied to a host that had been up for longer, the warm start did
nothing and the database got the full cold-start load.

In the tests, a host that has been up for 10 days caches a price and reboots
(60 s). With the original snapshot format the restored 5-minute entry has
**about 10 days** of life left, and it is still served 9 days later.

## Root cause
Each entry stored its expiry as a `time.monotonic()` reading, and the snapshot
wrote those readings to disk unchanged. A monotonic clock is only meaningful
inside one boot of one machine: on Linux it counts seconds since boot. Before
the reboot the reading was about 864,000 (10 days of uptime); after the
reboot the new process's clock started near 0, so "expires at 864,300" was
10 days in the future. On a host with more uptime the same reading was
already in the past, so every entry looked expired.

Using monotonic time for TTL checks was right (it never jumps when NTP
corrects the wall clock). Persisting it was the bug.

## Solution
`solution.py`:
1. `LocalCache` still uses the monotonic clock for expiry inside a running
   process.
2. `save_snapshot` writes each entry's expiry as **wall-clock** time
   (`wall_now + remaining`), which means the same thing on any host and after
   any reboot. Expired entries are skipped.
3. `load_snapshot` converts back: `remaining = expires_at_wall - wall_now`,
   then adds that to the new process's monotonic clock.
4. `remaining_lifetime` **clamps** the result to `[0, TTL]`, so a wall clock
   that was wrong at save or load time can never keep an entry alive for more
   than one TTL. Snapshots in the old format have no wall expiry and are
   dropped instead of trusted.

In the tests, an entry with 300 s TTL, 100 s used and a 60 s reboot has
exactly 140 s left after restore, and expires on time.

## Trade-offs
- Wall clocks can be wrong right after boot (before NTP sync). The clamp
  bounds the damage to one TTL; it can still expire entries early, which only
  costs extra database reads.
- Restored entries were computed before the restart; any invalidation events
  published while the process was down were missed. If invalidation matters
  more than warm starts, record the last event offset in the snapshot and
  replay from there, or skip the snapshot and warm from a shared cache.
- Include a format version in the snapshot so future changes are detected
  instead of misread.

## Run
```bash
python -m unittest -v test_solution.py
```
