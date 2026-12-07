# 098 · Reports API answered 503 to every request for hours after users closed slow report tabs, until pods were restarted

## Problem
A B2B analytics product generates on-demand reports through an asyncio API
(`GET /reports/{id}`). Each report runs a heavy warehouse query, so every
pod allows at most 10 report queries at once with a concurrency limiter; a
request that cannot get a permit within 50 ms gets **503 Service
Unavailable** so clients back off instead of piling up.

During month-end close the warehouse slowed down and reports took over a
minute. Users closed the tabs or hit refresh, and the load balancer's
60-second timeout cut other requests off. Within half an hour every pod
returned 503 for 100% of report requests, even though the warehouse had
recovered and the pods' CPU was idle. The only fix was a rolling restart,
and the problem came back at the next slowdown. Finance teams could not
pull close reports for most of a day.

## Root cause
**The permit was released only on the success path.** The handler did:

```python
await limiter.acquire()
await run_query()
limiter.release()
```

When a client disconnects or a timeout such as `asyncio.wait_for` fires,
the framework cancels the request's task: `CancelledError` is raised *at
the `await run_query()` line*, and the next line never runs. A query that
raised (a warehouse error) skipped the release in the same way. Each such
request kept its permit forever.

The tests reproduce it with a limit of 10: one disconnect leaves `in_use`
at 1, and after **10 disconnects every following request gets 503**
although nothing is running. Nothing in the logs shows it, because a leaked
permit is not an error; it is a counter that never goes back down.

## Solution
`ConcurrencyLimiter.permit()` is an async context manager:

```python
async with limiter.permit():
    await run_query()
```

1. **Release in `finally`.** Cancellation, timeouts and exceptions all leave
   the `async with` block through `finally`, so the permit always comes
   back. After 100 disconnects in the tests, the next request still
   gets 200.
2. **No gap between acquire and `try`.** A cancellation can only arrive
   at an `await`. There is none between a successful acquire and the
   `try`, so a permit cannot be taken and then lost before `finally` is in
   place.
3. **Cancellation while queued is safe too.** Waiting is
   `asyncio.wait_for(semaphore.acquire(), 0.05)`. If the request is cancelled
   while it waits, or its wait times out, `asyncio.Semaphore` does not keep
   a permit for it. The tests also cover the tightest case: the permit is
   handed to a queued request in the same event-loop tick that its client
   disconnects. Afterwards exactly one permit exists again (one acquire
   succeeds, the next times out).
4. A failing query becomes a **500 for that request only**; the permit is
   already back.

The tests are deterministic: queries wait on `asyncio.Event`s the test
controls, and the only timers are 10 ms waits for the 503 paths.

## Trade-offs
- Cancelling the task stops the *Python* side, not necessarily the query on
  the warehouse. The permit comes back while the query may still run
  there; cancel it on the server too (for example a statement timeout or
  `pg_cancel_backend`) or the warehouse can still be overloaded.
- `asyncio.wait_for` had edge cases on older Pythons around cancellation
  arriving just as the inner call finished; Python 3.12 reimplemented it on
  `asyncio.timeout()`. On 3.11+ `async with asyncio.timeout(...)` around
  `semaphore.acquire()` is an equivalent choice.
- `except Exception` turns query errors into 500 but deliberately lets
  `CancelledError` (a `BaseException` since 3.8) pass through, so
  cancellation still propagates to the framework.
- The `in_use` counter and the release check help in tests and metrics.
  Exporting `in_use` as a gauge, with an alert when it stays at the limit
  while traffic is low, would have caught this incident in minutes.
- A per-pod limiter does not limit the whole fleet; a shared limit across
  pods needs a central store and must handle crashed holders (leases with
  a TTL) instead of `finally`.

## Run
```bash
python -m unittest -v test_solution.py
```
