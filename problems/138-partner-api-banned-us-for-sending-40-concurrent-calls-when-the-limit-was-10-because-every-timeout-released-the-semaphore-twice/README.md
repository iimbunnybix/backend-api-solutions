# 138 · Partner API banned us for sending 40 concurrent calls when the limit was 10, because every timeout released the semaphore twice

## Problem
A shipping-rates service asks a parcel carrier's API for prices during checkout. The
contract allows 10 requests in flight per API key, and the service enforces it with a
`threading.Semaphore(10)` shared by its worker threads. One evening the carrier had a
slow spell and 30 lookups timed out. Minutes later the carrier's abuse system blocked
our key for sending far more than 10 concurrent requests; checkout showed "shipping
unavailable" until a human at the carrier lifted the block the next morning. Our own
dashboards insisted the limiter was configured to 10.

## Root cause
The lookup released the permit in its `except CarrierTimeout` block, "to free the slot
quickly", and then again in `finally`. `threading.Semaphore` does not know how many
permits it started with: `release()` always adds one. So every failed call returned two
permits for the one it took, and the limit grew by one per timeout. After the burst of 30
timeouts, 40 calls could start at once (measured in the test by grabbing permits until
none are left). The bug was invisible on the happy path, which is all the original tests
covered.

## Solution
- **Pair acquire and release with `with limiter:`**. The context manager releases
  exactly once, whether the call returns, times out or raises anything else, so there is
  no error path to get wrong.
- **Use `threading.BoundedSemaphore`**. It raises `ValueError` when released more times
  than it was acquired. The original code run against a bounded semaphore fails on the
  first timeout, so a double release becomes a loud bug in tests instead of a silent
  rise of the limit in production.
- Tests check that the limit is still exactly 10 after 30 timeouts, that an unexpected
  exception also frees its permit, and that an eleventh concurrent call cannot start.

## Trade-offs
- `BoundedSemaphore` only catches releasing *above the starting value*. Releasing early
  on one path and forgetting to release on another can cancel out; `with` is the real
  fix, the bound is a safety net.
- A per-process semaphore limits one process. With several replicas the carrier sees
  replicas x 10; the limit must be divided between them or enforced in a shared store
  (or by an egress proxy that holds the key).
- `asyncio.Semaphore` has the same trap and `asyncio.BoundedSemaphore` the same remedy.
- Monitor what actually happens, not the configuration: a gauge of calls in flight,
  counted where the request is sent, would have shown values above 10 long before the
  carrier noticed.

## Run
```bash
python -m unittest -v test_solution.py
```
