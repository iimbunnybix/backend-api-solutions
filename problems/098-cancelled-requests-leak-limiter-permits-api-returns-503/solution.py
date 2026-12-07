"""Concurrency-limiter permits leaked by cancelled requests.

The API lets at most N requests run the expensive report query at once. The
original handler took a permit, awaited the query, and released the permit
on the next line. When a client disconnects or a timeout fires, asyncio
cancels the task *inside* the await, so the release line never runs. Every
disconnect leaks one permit; after N of them the limiter is empty forever
and every request gets 503 until the process restarts.

The fix releases the permit in ``finally`` (wrapped in an async context
manager), so cancellation, timeouts and exceptions all give the permit back.
Waiting for a permit is bounded by ``asyncio.wait_for``, which never hands
a permit to a waiter that was cancelled.
"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

MAX_CONCURRENT_REPORTS = 10
PERMIT_WAIT_SECONDS = 0.05     # how long a request may queue for a permit

HTTP_OK = 200
HTTP_INTERNAL_ERROR = 500
HTTP_SERVICE_UNAVAILABLE = 503

Handler = Callable[[], Awaitable[None]]


class NoPermitAvailable(Exception):
    """Every permit stayed busy for the whole wait; the caller answers 503."""


class ConcurrencyLimiter:
    """At most ``limit`` holders at a time, with a count we can inspect."""

    def __init__(self, limit: int, wait_seconds: float = PERMIT_WAIT_SECONDS) -> None:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        self.limit = limit
        self.wait_seconds = wait_seconds
        self.in_use = 0
        self._semaphore = asyncio.Semaphore(limit)

    async def acquire(self) -> None:
        """Wait up to ``wait_seconds`` for a permit; raise NoPermitAvailable if none.

        ``asyncio.wait_for`` cancels the inner ``acquire()`` on timeout or
        when this task itself is cancelled, and Semaphore guarantees a
        cancelled acquire does not keep a permit.
        """
        try:
            await asyncio.wait_for(self._semaphore.acquire(), self.wait_seconds)
        except asyncio.TimeoutError:  # same as TimeoutError on 3.11+
            raise NoPermitAvailable() from None
        self.in_use += 1

    def release(self) -> None:
        """Give one permit back."""
        if self.in_use == 0:
            raise RuntimeError("release() called without a permit held")
        self.in_use -= 1
        self._semaphore.release()

    @asynccontextmanager
    async def permit(self) -> AsyncIterator[None]:
        """``async with limiter.permit():`` holds a permit for the block.

        There is no ``await`` between a successful acquire and ``try``, so a
        cancellation cannot arrive in that gap; from then on ``finally``
        returns the permit whatever happens inside the block.
        """
        await self.acquire()
        try:
            yield
        finally:
            self.release()


async def original_handle_report(limiter: ConcurrencyLimiter, run_query: Handler) -> int:
    """Original handler: releases only if ``run_query`` returns normally."""
    try:
        await limiter.acquire()
    except NoPermitAvailable:
        return HTTP_SERVICE_UNAVAILABLE
    await run_query()
    # Never reached when the task is cancelled or run_query raises.
    limiter.release()
    return HTTP_OK


async def handle_report(limiter: ConcurrencyLimiter, run_query: Handler) -> int:
    """Fixed handler: the permit is returned on every way out of the block."""
    try:
        async with limiter.permit():
            await run_query()
    except NoPermitAvailable:
        return HTTP_SERVICE_UNAVAILABLE
    except Exception:
        # A failing query is a 500 for this request only; the permit is
        # already back, so it cannot hurt the next one.
        return HTTP_INTERNAL_ERROR
    return HTTP_OK
