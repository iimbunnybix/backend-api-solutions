# 084 · Load balancer pulled healthy API pods out of rotation whenever customers downloaded invoices

## Problem
An order API runs on an asyncio web framework, one event loop per pod. At
month end, accountants bulk-download invoice PDFs. Each burst made the load
balancer mark pods unhealthy: its `/healthz` checks (1 s timeout) failed,
traffic shifted to the remaining pods, those failed too, and checkout
returned 502s for several minutes. CPU on the pods was low, and the health
endpoint itself does nothing but return `"ok"`.

## Root cause
The invoice handler was `async def` but called a **synchronous** PDF library
(`render_invoice_pdf`, 200 ms per invoice in the reproduction). Marking a
function `async` does not make the code inside it non-blocking. While the
library runs, the event loop's only thread is busy, so no other coroutine
(health checks, logins, checkouts) can run. Ten invoice requests that
arrive together keep the loop busy for 10 × 200 ms. In the reproduction a
health check that arrives with them answers after **~2.0 s** instead of
~1 ms, and 8 invoices take **1.6 s** because they render one after another.

## Solution
`make_invoice_handler` runs the blocking call with
`loop.run_in_executor(executor, render_invoice_pdf, order_id)`. The loop
thread only awaits a future, so it stays free for other requests:
- the health check answers in **~1 ms** during the same 10-invoice burst;
- 8 invoices finish in **~0.4 s**: two waves through a 4-thread pool.

The pool is created on purpose with `make_report_executor` and a fixed
size (`REPORT_WORKER_THREADS = 4`) instead of an unbounded number of threads,
so a burst queues in the pool rather than starting unlimited parallel
renders that could exhaust memory.

## Trade-offs
- Threads help because the PDF library releases the GIL while it sleeps or
  does I/O. A pure-Python, CPU-heavy renderer would still compete for the
  GIL; use a `ProcessPoolExecutor` or a separate worker service there.
- Requests beyond the pool size wait in the pool's queue. Add a limit (for
  example an `asyncio.Semaphore` with a timeout that returns 503) if a very
  large burst should be rejected rather than queued.
- An async-native library avoids threads entirely, if one exists.
- To find other blocking calls, run with `asyncio` debug mode
  (`PYTHONASYNCIODEBUG=1`): it logs callbacks that hold the loop longer than
  `slow_callback_duration` (100 ms by default).

## Run
```bash
python -m unittest -v test_solution.py
```
