# 131 · One impatient app client gave up and every shopper waiting on the same product page got an error

## Problem
A shop's product API sits in front of a slow catalog service. To protect the catalog
during flash sales it coalesces identical requests ("single flight"): when dozens of
shoppers open the same product at once, only the first request calls the catalog and the
rest wait for that answer.

During a sale, product pages started failing in bursts: for one product, every shopper
who had opened it in the same second got a 500 at the same moment, although the catalog
was healthy and its logs showed no error. The bursts lined up with mobile clients that
gave up after their own short timeout, or users who closed the page. In the tests, 50
shoppers wait on one product: when the first shopper's request is cancelled, **all 50**
fail, and the same happens when any one of the waiting shoppers leaves.

## Root cause
The coalescer ran the catalog call **inside the first caller's request** and handed the
others a shared `Future`:

- When the first caller's request was cancelled (client disconnected, timeout), the
  `CancelledError` interrupted the catalog call and the code cancelled the shared future,
  so every waiter received the cancellation as well.
- The waiters did `await shared_future`. In asyncio, cancelling a task that is awaiting a
  future **cancels the future itself**, so any single waiter leaving also failed everyone.

One request's lifetime was tied to work that belonged to all of them.

## Solution
`SingleFlight` gives the shared work its own owner:

1. The first caller starts the catalog call with `asyncio.create_task`, so it belongs to
   the coalescer, not to any request.
2. Every caller, the first included, waits with `await asyncio.shield(task)`. Cancelling
   a caller ends only its own wait; the task keeps running for the others.
3. The task removes its key when it finishes, on success **and** on failure, so an error
   is delivered to everyone waiting but is not cached: the next request tries again.
4. A done-callback reads the exception of a task nobody is awaiting any more, so a fetch
   that fails after all callers left does not log "Task exception was never retrieved".

With the fix, one cancelled shopper fails alone, the other 49 get the product, and the
catalog is still called once.

## Trade-offs
- If every caller leaves, the fetch still runs to the end. That is usually what you want
  (the next caller joins it, or a cache gets filled), but for very expensive work you can
  count waiters and cancel the task when the count drops to zero.
- A slow or hung catalog call now holds up every caller for that key until it finishes;
  give the shared fetch its own timeout so it cannot wait forever.
- This coalesces only within one process. Across many API servers each still calls the
  catalog once; a shared cache with a lock or request collapsing at a proxy goes further.
- Threaded code has the same trap: a shared `concurrent.futures.Future` should be
  completed by the worker doing the fetch, never cancelled by one of its readers.

## Run
```bash
python -m unittest -v test_solution.py
```
