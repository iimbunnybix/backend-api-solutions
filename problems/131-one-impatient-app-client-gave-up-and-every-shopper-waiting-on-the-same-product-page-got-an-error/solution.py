"""One client giving up made every shopper waiting on the same product fail.

The product API coalesces identical requests ("single flight"): when 50 shoppers
open the same product page at once, only the first request calls the slow
catalog service and the others wait for its answer. In the original code the
first caller ran the fetch inside its own request. When that caller's client
gave up (app timeout, closed tab) its request was cancelled, the fetch was
cancelled with it, and every other waiter got an error. A waiter that left
could do the same, because awaiting a shared Future directly cancels it.

The fix runs the shared fetch in its own task that belongs to no request, and
every caller waits on it through ``asyncio.shield``: a caller that leaves only
stops its own wait, while the fetch keeps going for everyone else.
"""
from __future__ import annotations

import asyncio
from typing import Awaitable, Callable

Fetch = Callable[[str], Awaitable[str]]


class NaiveCoalescer:
    """Original version: the first caller runs the fetch inside its own request."""

    def __init__(self, fetch: Fetch) -> None:
        self.fetch = fetch
        self.in_flight: dict[str, asyncio.Future[str]] = {}

    async def get(self, key: str) -> str:
        existing = self.in_flight.get(key)
        if existing is not None:
            # Bug 2: awaiting the shared future directly means a cancelled
            # waiter cancels the future for everybody.
            return await existing
        shared: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        self.in_flight[key] = shared
        try:
            value = await self.fetch(key)
            shared.set_result(value)
            return value
        except asyncio.CancelledError:
            # Bug 1: this caller's cancellation is passed on to every waiter.
            shared.cancel()
            raise
        except Exception as error:
            shared.set_exception(error)
            raise
        finally:
            del self.in_flight[key]


class SingleFlight:
    """Coalesces identical requests; one caller leaving never affects the others."""

    def __init__(self, fetch: Fetch) -> None:
        self.fetch = fetch
        self.in_flight: dict[str, asyncio.Task[str]] = {}

    async def get(self, key: str) -> str:
        """Return the value for key, sharing one fetch between concurrent callers."""
        task = self.in_flight.get(key)
        if task is None:
            task = self._start_fetch(key)
        # shield: cancelling this caller stops its wait, not the shared task.
        return await asyncio.shield(task)

    def callers_can_join(self, key: str) -> bool:
        """True while a fetch for key is running and new callers will share it."""
        return key in self.in_flight

    def _start_fetch(self, key: str) -> asyncio.Task[str]:
        """Start the fetch as a task owned by the coalescer, not by any request."""
        task = asyncio.create_task(self._run_fetch(key))
        self.in_flight[key] = task
        task.add_done_callback(_mark_exception_seen)
        return task

    async def _run_fetch(self, key: str) -> str:
        try:
            return await self.fetch(key)
        finally:
            # Clear the key on success and on failure, so an error is not
            # cached: the next caller starts a fresh fetch.
            self.in_flight.pop(key, None)


def _mark_exception_seen(task: asyncio.Task[str]) -> None:
    """Read a failed task's exception so asyncio does not log it as unhandled.

    If every caller already left, nobody awaits the task, and asyncio would
    print "Task exception was never retrieved". The error was still delivered
    to every caller that was waiting.
    """
    if not task.cancelled():
        task.exception()
