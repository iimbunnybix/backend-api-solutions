# 137 · PDF export audit log recorded every download as "anonymous", because executor threads lost the request context

## Problem
A B2B billing API built on asyncio lets customers download invoices as PDFs. Rendering
a PDF takes hundreds of milliseconds of CPU, so to keep the event loop responsive a
developer moved it into a thread pool with `loop.run_in_executor`. A quarterly SOC 2
review then found that, since that change, every invoice export in the audit log was
attributed to the user `anonymous`. The company could no longer show auditors who had
downloaded which customer's invoices, and the security team could not investigate a
suspected data leak because the trail had no names in it.

## Root cause
The authentication middleware stores the user in a `contextvars.ContextVar`, and the audit
logger reads it from there. Each asyncio task runs in its own context, so the value is
correct everywhere on the event loop. But `run_in_executor` simply calls the function in
a worker thread, and a thread does not run in the request task's context: it runs in its
own, where `current_user` has never been set and returns its default. (`threading.local`
would have failed the same way.) In the reproduction, three concurrent exports by
`alice`, `bob` and `carol` are all recorded as `anonymous`.

## Solution
`run_blocking` takes a snapshot of the caller's context with
`contextvars.copy_context()` and submits `context.run(func, *args)` to the executor, so
the function runs inside the request's values on whatever thread picks it up. This is
exactly what `asyncio.to_thread` does internally; use it when the default executor is
fine, and the helper when you need a dedicated pool (here, a pool sized for CPU-heavy
rendering). Because the thread works on a copy:
- a value set inside the thread does not leak back into the request;
- a reused worker thread does not keep the previous request's user (tested with two
  requests on a one-thread pool);
- code that runs with no request, such as a background job, still sees the default.

## Trade-offs
- Every call site must use the helper or `asyncio.to_thread`; a bare `run_in_executor`
  or `executor.submit` silently loses context again. A lint rule banning them outside
  the helper keeps it from coming back.
- Mutable objects stored in a context variable (a dict, a list) are shared by the copy,
  not copied; only the variable bindings are snapshotted. Store immutable values.
- Passing the user explicitly as an argument (`render_invoice_pdf(audit_log, invoice_id,
  user)`) is clearer and cannot be lost, at the cost of threading it through every call.
  Context variables suit cross-cutting values such as user, tenant and request id.
- For CPU-heavy work a `ProcessPoolExecutor` avoids the GIL, but contexts cannot be sent
  to another process: pass the values as arguments there.
- Python 3.14 adds `sys.flags.thread_inherit_context` (on by default only in the
  free-threaded build), which makes new threads start with a copy of their creator's
  context. A pool's threads are created once, by whichever request came first, so it
  does not fix pooled threads; copying the context per call does.

## Run
```bash
python -m unittest -v test_solution.py
```
