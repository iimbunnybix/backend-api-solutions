import asyncio
import unittest

from solution import (HTTP_INTERNAL_ERROR, HTTP_OK, HTTP_SERVICE_UNAVAILABLE,
                      ConcurrencyLimiter, NoPermitAvailable, handle_report,
                      original_handle_report)

LIMIT = 10
SHORT_WAIT_SECONDS = 0.01   # requests that find no permit give up quickly
LONG_WAIT_SECONDS = 5.0     # for queued requests that a test cancels or releases first


class BlockedQuery:
    """A report query that runs until the test lets it finish."""

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.finish = asyncio.Event()

    async def __call__(self) -> None:
        self.started.set()
        await self.finish.wait()


async def instant_query() -> None:
    """A query that finishes straight away."""


async def failing_query() -> None:
    """A query that raises, like a database error."""
    raise RuntimeError("database went away")


async def start_running(handler, limiter: ConcurrencyLimiter) -> tuple[asyncio.Task, BlockedQuery]:
    """Start a request and wait until it holds a permit and runs its query."""
    query = BlockedQuery()
    task = asyncio.create_task(handler(limiter, query))
    await query.started.wait()
    return task, query


async def disconnect(task: asyncio.Task) -> None:
    """What the server does when the client goes away: cancel the task."""
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def let_tasks_run() -> None:
    """Give every ready task a few turns of the event loop (no real time passes)."""
    for _ in range(5):
        await asyncio.sleep(0)


class ReproduceProblem(unittest.IsolatedAsyncioTestCase):
    async def test_disconnect_during_query_leaks_a_permit(self):
        limiter = ConcurrencyLimiter(LIMIT, SHORT_WAIT_SECONDS)
        task, _ = await start_running(original_handle_report, limiter)
        await disconnect(task)
        self.assertEqual(1, limiter.in_use)

    async def test_ten_disconnects_make_every_later_request_get_503(self):
        limiter = ConcurrencyLimiter(LIMIT, SHORT_WAIT_SECONDS)
        for _ in range(LIMIT):
            task, _ = await start_running(original_handle_report, limiter)
            await disconnect(task)
        status = await original_handle_report(limiter, instant_query)
        self.assertEqual(HTTP_SERVICE_UNAVAILABLE, status)

    async def test_request_timeout_leaks_a_permit(self):
        limiter = ConcurrencyLimiter(LIMIT, SHORT_WAIT_SECONDS)
        with self.assertRaises(asyncio.TimeoutError):
            await asyncio.wait_for(original_handle_report(limiter, BlockedQuery()), 0.01)
        self.assertEqual(1, limiter.in_use)

    async def test_failing_query_leaks_a_permit(self):
        limiter = ConcurrencyLimiter(LIMIT, SHORT_WAIT_SECONDS)
        with self.assertRaises(RuntimeError):
            await original_handle_report(limiter, failing_query)
        self.assertEqual(1, limiter.in_use)


class FixReleasesPermitInFinally(unittest.IsolatedAsyncioTestCase):
    async def test_disconnect_during_query_returns_the_permit(self):
        limiter = ConcurrencyLimiter(LIMIT, SHORT_WAIT_SECONDS)
        task, _ = await start_running(handle_report, limiter)
        await disconnect(task)
        self.assertEqual(0, limiter.in_use)

    async def test_api_still_serves_after_a_hundred_disconnects(self):
        limiter = ConcurrencyLimiter(LIMIT, SHORT_WAIT_SECONDS)
        for _ in range(100):
            task, _ = await start_running(handle_report, limiter)
            await disconnect(task)
        self.assertEqual(HTTP_OK, await handle_report(limiter, instant_query))

    async def test_request_timeout_returns_the_permit(self):
        limiter = ConcurrencyLimiter(LIMIT, SHORT_WAIT_SECONDS)
        with self.assertRaises(asyncio.TimeoutError):
            await asyncio.wait_for(handle_report(limiter, BlockedQuery()), 0.01)
        self.assertEqual(0, limiter.in_use)

    async def test_failing_query_is_a_500_and_returns_the_permit(self):
        limiter = ConcurrencyLimiter(LIMIT, SHORT_WAIT_SECONDS)
        self.assertEqual(HTTP_INTERNAL_ERROR, await handle_report(limiter, failing_query))
        self.assertEqual(0, limiter.in_use)

    async def test_request_over_the_limit_gets_503_while_all_permits_are_busy(self):
        limiter = ConcurrencyLimiter(LIMIT, SHORT_WAIT_SECONDS)
        running = []
        for _ in range(LIMIT):
            running.append(await start_running(handle_report, limiter))
        self.assertEqual(HTTP_SERVICE_UNAVAILABLE, await handle_report(limiter, instant_query))
        for task, query in running:
            query.finish.set()
            self.assertEqual(HTTP_OK, await task)
        self.assertEqual(0, limiter.in_use)

    async def test_concurrent_requests_never_exceed_the_limit(self):
        limiter = ConcurrencyLimiter(LIMIT, LONG_WAIT_SECONDS)
        running_now = 0
        most_at_once = 0

        async def counting_query() -> None:
            nonlocal running_now, most_at_once
            running_now += 1
            most_at_once = max(most_at_once, running_now)
            await let_tasks_run()
            running_now -= 1

        statuses = await asyncio.gather(*[handle_report(limiter, counting_query) for _ in range(30)])
        self.assertEqual([HTTP_OK] * 30, statuses)
        self.assertEqual(LIMIT, most_at_once)


class FixHandlesCancellationWhileWaiting(unittest.IsolatedAsyncioTestCase):
    async def test_queued_request_runs_when_a_permit_frees_up(self):
        limiter = ConcurrencyLimiter(1, LONG_WAIT_SECONDS)
        holder, holder_query = await start_running(handle_report, limiter)
        queued = asyncio.create_task(handle_report(limiter, instant_query))
        await let_tasks_run()
        holder_query.finish.set()
        self.assertEqual([HTTP_OK, HTTP_OK], list(await asyncio.gather(holder, queued)))
        self.assertEqual(0, limiter.in_use)

    async def test_request_cancelled_while_queued_does_not_take_a_permit(self):
        limiter = ConcurrencyLimiter(1, LONG_WAIT_SECONDS)
        holder, holder_query = await start_running(handle_report, limiter)
        queued = asyncio.create_task(handle_report(limiter, instant_query))
        await let_tasks_run()
        await disconnect(queued)
        holder_query.finish.set()
        await holder
        self.assertEqual(0, limiter.in_use)
        self.assertEqual(HTTP_OK, await handle_report(limiter, instant_query))

    async def test_cancel_in_the_same_tick_as_release_keeps_the_limit_exact(self):
        limiter = ConcurrencyLimiter(1, LONG_WAIT_SECONDS)
        await limiter.acquire()
        queued = asyncio.create_task(handle_report(limiter, BlockedQuery()))
        await let_tasks_run()
        # The permit is handed to the queued request at the very moment its
        # client disconnects: no await between these two lines.
        limiter.release()
        queued.cancel()
        await asyncio.gather(queued, return_exceptions=True)
        self.assertEqual(0, limiter.in_use)
        # Exactly one permit exists again: one acquire works, a second times out.
        limiter.wait_seconds = SHORT_WAIT_SECONDS
        await limiter.acquire()
        with self.assertRaises(NoPermitAvailable):
            await limiter.acquire()


class LimiterBasics(unittest.TestCase):
    def test_limit_below_one_is_rejected(self):
        with self.assertRaises(ValueError):
            ConcurrencyLimiter(0)

    def test_release_without_a_permit_is_an_error(self):
        with self.assertRaises(RuntimeError):
            ConcurrencyLimiter(1).release()


if __name__ == "__main__":
    unittest.main()
