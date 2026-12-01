# 086 · New users who signed up around a deploy never got their welcome email, and no error was ever logged

## Problem
An async signup API sends a welcome email (with the account confirmation
link) and fires partner webhooks after each signup. To keep the signup
response fast, the handler started both with `asyncio.create_task(...)` and
returned `201` immediately. Support kept getting "I never received the
confirmation email" tickets, clustered right after each deploy, and a
smaller trickle on quiet days. The error tracker showed nothing, the
handler always returned `201`, and the mail provider's dashboard simply had
no record of those messages.

## Root cause
The tasks were fire-and-forget: no reference was kept and nobody awaited
them (`naive_signup_handler`). That causes three separate failures:
- **Lost on shutdown.** During a rolling deploy the server stops the app,
  and `asyncio.run` / the ASGI server cancels every task that is still
  pending (`naive_shutdown`). Emails started in the last moments before the
  stop are cancelled before they reach SMTP. In the reproduction, 3 signups
  just before shutdown give **3 cancelled tasks and 0 emails sent**.
- **Exceptions swallowed.** An exception in a task is stored on the task
  object. Since nobody awaits it, the handler never sees it and still
  returns `201`. The only trace is asyncio's generic
  `Task exception was never retrieved` message, emitted whenever the task
  object happens to be garbage collected, without the user or request it
  belonged to, and easy to miss among other logs.
- **Tasks can disappear.** The event loop keeps only weak references to
  tasks; the `asyncio.create_task` documentation warns that a task whose
  result is not saved can be garbage collected mid-execution.

## Solution
`BackgroundTaskSupervisor` owns all background work started by handlers:
- `spawn(coro, name)` creates the task and stores it in a set, a strong
  reference that keeps it alive. A done-callback removes it again, so
  finished tasks do not pile up;
- the same callback reads `task.exception()` and, on failure, appends a
  `TaskFailure` and logs it at ERROR with the task name
  (`welcome-email:<address>`) and the traceback, so alerting sees it;
- `shutdown(timeout_seconds)` stops accepting new work, waits for pending
  tasks with `asyncio.wait(..., timeout=...)`, then cancels what is left
  and returns a `ShutdownReport` listing the unfinished task names (also
  logged as a WARNING), so nothing is lost silently;
- input is checked: `spawn` requires a coroutine object, and the timeout
  must be a finite, non-negative number.

In the reproduction the same 3 signups followed by `shutdown()` send
**all 3** emails. With a hanging SMTP server and a 10 ms drain timeout, the
report names the one unfinished email instead of dropping it silently.

Wire `shutdown()` into the server's shutdown hook (for example an ASGI
lifespan shutdown handler) and set the drain timeout below the
orchestrator's grace period (Kubernetes sends SIGKILL 30 s after SIGTERM
by default).

## Trade-offs
- Draining only helps for work that finishes within the grace period. A
  crash, OOM kill or SIGKILL still loses in-memory tasks. For emails that
  must arrive, write a row to an outbox table or a durable queue in the
  signup transaction and let a worker send it with retries.
- The supervisor reports failures; it does not retry them. Add retries with
  backoff inside the task, or rely on the durable queue above.
- Unfinished task names are reported but their work is gone. Logging the
  arguments (here the address) lets someone resend by hand.
- Python 3.11+ `asyncio.TaskGroup` also keeps references and surfaces
  errors, but it is meant for tasks awaited within one scope and cancels
  all siblings when one fails, which is wrong for independent emails.

## Run
```bash
python -m unittest -v test_solution.py
```
