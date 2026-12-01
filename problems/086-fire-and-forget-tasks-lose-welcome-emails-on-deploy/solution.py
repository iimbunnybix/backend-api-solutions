"""Supervise fire-and-forget background tasks so failures are seen and none are lost.

The signup handler started the welcome email with a bare
``asyncio.create_task(...)`` and kept no reference. Nobody ever awaited the
task, so an SMTP error vanished, and on graceful shutdown the server cancelled
whatever was still pending, so users who signed up shortly before a deploy
never got their email.
The fix routes background work through ``BackgroundTaskSupervisor``: it keeps
a strong reference to every task, records and logs failures in a done-callback,
and on shutdown drains pending tasks with a timeout, reporting what was left.
"""
from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import dataclass, field
from typing import Coroutine

logger = logging.getLogger("background_tasks")

DEFAULT_DRAIN_SECONDS = 10.0   # how long shutdown waits for pending tasks


class SmtpError(Exception):
    """The mail provider refused or failed to accept a message."""


class FakeMailer:
    """Records sent emails. Can fail for chosen addresses or wait on a gate.

    ``gate`` lets a test hold an email "in flight" (like a slow SMTP server)
    without real sleeping: the send finishes only when the gate is set.
    """

    def __init__(self, failing_addresses: set[str] | None = None) -> None:
        self.failing_addresses = failing_addresses or set()
        self.gate = asyncio.Event()
        self.gate.set()
        self.sent: list[str] = []

    async def send_welcome(self, address: str) -> None:
        """Pretend to talk to an SMTP server, then record the email as sent."""
        await self.gate.wait()
        if address in self.failing_addresses:
            raise SmtpError(f"550 mailbox unavailable: {address}")
        self.sent.append(address)


# --- original version ----------------------------------------------------
async def naive_signup_handler(address: str, mailer: FakeMailer) -> dict:
    """The bug: start the email and forget it.

    No reference is kept, nobody awaits the task, so its exception is never
    looked at, and nothing waits for it before the process exits.
    """
    asyncio.create_task(mailer.send_welcome(address))
    return {"status": 201, "user": address}


async def naive_shutdown() -> int:
    """What the server does to leftover tasks on stop: cancel them all.

    ``asyncio.run`` and most ASGI servers do the same when the app exits.
    Returns how many tasks were cancelled.
    """
    current = asyncio.current_task()
    leftovers = [task for task in asyncio.all_tasks() if task is not current]
    for task in leftovers:
        task.cancel()
    await asyncio.gather(*leftovers, return_exceptions=True)
    return len(leftovers)


# --- fixed version -------------------------------------------------------
@dataclass(frozen=True)
class TaskFailure:
    task_name: str
    error: BaseException


@dataclass
class ShutdownReport:
    finished: int = 0                                   # completed during the drain
    unfinished: list[str] = field(default_factory=list)  # cancelled after the timeout


class SupervisorClosedError(RuntimeError):
    """Raised when work is spawned after shutdown has started."""


class BackgroundTaskSupervisor:
    """Owns background tasks: keeps them alive, records failures, drains on stop."""

    def __init__(self) -> None:
        # WHY a set of strong references: the event loop only keeps weak
        # references to tasks, so an unreferenced task can be garbage
        # collected mid-execution (see the asyncio.create_task docs).
        self._tasks: set[asyncio.Task] = set()
        self._closing = False
        self.failures: list[TaskFailure] = []

    @property
    def pending_count(self) -> int:
        """How many background tasks have not finished yet."""
        return len(self._tasks)

    def spawn(self, work: Coroutine, name: str) -> asyncio.Task:
        """Start ``work`` in the background under supervision."""
        if not asyncio.iscoroutine(work):
            raise TypeError("spawn() needs a coroutine object, e.g. send(address)")
        if self._closing:
            # WHY: close the coroutine so Python does not warn "never awaited".
            work.close()
            raise SupervisorClosedError(f"shutting down, refused task {name!r}")
        task = asyncio.create_task(work, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._on_task_done)
        return task

    def _on_task_done(self, task: asyncio.Task) -> None:
        """Drop the reference and make any failure visible."""
        self._tasks.discard(task)
        if task.cancelled():
            return
        # WHY: reading task.exception() marks it as retrieved, and recording
        # it here is the only place anyone will ever see it.
        error = task.exception()
        if error is not None:
            self.failures.append(TaskFailure(task.get_name(), error))
            logger.error("background task %s failed", task.get_name(),
                         exc_info=(type(error), error, error.__traceback__))

    async def shutdown(self, timeout_seconds: float = DEFAULT_DRAIN_SECONDS) -> ShutdownReport:
        """Refuse new work, wait up to the timeout, then cancel and report the rest."""
        validate_timeout(timeout_seconds)
        self._closing = True
        report = ShutdownReport()
        if not self._tasks:
            return report
        draining = set(self._tasks)
        done, still_pending = await asyncio.wait(draining, timeout=timeout_seconds)
        report.finished = len(done)
        for task in still_pending:
            report.unfinished.append(task.get_name())
            task.cancel()
        # WHY: wait for the cancellations to complete so no task outlives us.
        await asyncio.gather(*still_pending, return_exceptions=True)
        report.unfinished.sort()
        if report.unfinished:
            logger.warning("shutdown left %d background tasks unfinished: %s",
                           len(report.unfinished), report.unfinished)
        return report


def validate_timeout(timeout_seconds: float) -> None:
    """A drain timeout must be a finite, non-negative number of seconds."""
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
        raise TypeError("timeout_seconds must be a number")
    if math.isnan(timeout_seconds) or math.isinf(timeout_seconds) or timeout_seconds < 0:
        raise ValueError("timeout_seconds must be finite and >= 0")


async def signup_handler(address: str, mailer: FakeMailer,
                         supervisor: BackgroundTaskSupervisor) -> dict:
    """Same response as before, but the email is supervised."""
    supervisor.spawn(mailer.send_welcome(address), name=f"welcome-email:{address}")
    return {"status": 201, "user": address}
