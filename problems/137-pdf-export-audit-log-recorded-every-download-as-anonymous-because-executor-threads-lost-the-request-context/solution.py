"""Keep request context (who is asking) when async code hands work to a thread.

An asyncio API stored the logged-in user in a ``contextvars.ContextVar`` and the
audit logger read it from there. The slow, CPU-heavy PDF export was moved to a
thread pool with ``loop.run_in_executor``, which runs the function in the
worker thread's own context, not the request's. Inside the thread the variable
had only its default, so every export was audited as "anonymous".

The fix copies the caller's context and runs the function inside that copy
(``contextvars.copy_context().run``), which is also what ``asyncio.to_thread``
does. The copy means the thread sees the request's values, and anything the
thread sets does not leak back into the request or into other requests.
"""
from __future__ import annotations

import asyncio
import contextvars
import functools
from concurrent.futures import Executor
from dataclasses import dataclass, field
from typing import Any, Callable

ANONYMOUS_USER = "anonymous"

# Set by the authentication middleware at the start of every request.
current_user: contextvars.ContextVar[str] = contextvars.ContextVar(
    "current_user", default=ANONYMOUS_USER)


@dataclass
class AuditLog:
    """Append-only record of who downloaded which document."""
    entries: list[tuple[str, str]] = field(default_factory=list)

    def record(self, action: str) -> None:
        """Store the action together with the user of the current request."""
        self.entries.append((current_user.get(), action))


def render_invoice_pdf(audit_log: AuditLog, invoice_id: str) -> bytes:
    """CPU-heavy work that must not run on the event loop thread."""
    audit_log.record(f"export invoice {invoice_id}")
    return f"%PDF invoice {invoice_id}".encode()


async def naive_run_blocking(executor: Executor, func: Callable[..., Any], *args: Any) -> Any:
    """Original helper: the worker thread runs ``func`` in its own (empty) context."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(executor, functools.partial(func, *args))


async def run_blocking(executor: Executor, func: Callable[..., Any], *args: Any) -> Any:
    """Run ``func`` in ``executor`` inside a copy of the caller's context.

    ``copy_context()`` snapshots every ContextVar of the current request; the
    thread then calls ``context.run(func, ...)`` so ``current_user.get()``
    returns the request's user. Changes made by ``func`` stay in the copy.
    """
    loop = asyncio.get_running_loop()
    request_context = contextvars.copy_context()
    call = functools.partial(request_context.run, func, *args)
    return await loop.run_in_executor(executor, call)


async def handle_export_request(user: str, invoice_id: str, audit_log: AuditLog,
                                executor: Executor, use_fix: bool = True) -> bytes:
    """One HTTP request: authenticate, then render the PDF off the event loop."""
    # The middleware sets the user only for this request's task context.
    current_user.set(user)
    runner = run_blocking if use_fix else naive_run_blocking
    return await runner(executor, render_invoice_pdf, audit_log, invoice_id)
