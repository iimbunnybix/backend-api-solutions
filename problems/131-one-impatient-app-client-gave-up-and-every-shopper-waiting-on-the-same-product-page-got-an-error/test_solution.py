import asyncio
import unittest

from solution import NaiveCoalescer, SingleFlight

SHOPPERS = 50


class SlowCatalog:
    """Fake catalog service: each fetch waits until the test releases it."""

    def __init__(self) -> None:
        self.calls = 0
        self.release = asyncio.Event()
        self.error: Exception | None = None

    async def fetch(self, key: str) -> str:
        self.calls += 1
        await self.release.wait()
        if self.error is not None:
            raise self.error
        return f"details of {key}"


async def let_tasks_run() -> None:
    """Give every started task a chance to reach its first await."""
    for _ in range(5):
        await asyncio.sleep(0)


async def start_shoppers(coalescer, count: int) -> list[asyncio.Task]:
    tasks = [asyncio.create_task(coalescer.get("phone-42")) for _ in range(count)]
    await let_tasks_run()
    return tasks


async def outcomes(tasks: list[asyncio.Task]) -> list:
    return await asyncio.gather(*tasks, return_exceptions=True)


def count_failures(results: list) -> int:
    failures = 0
    for result in results:
        if isinstance(result, BaseException):
            failures += 1
    return failures


class ReproduceProblem(unittest.IsolatedAsyncioTestCase):
    async def test_first_client_giving_up_fails_every_other_shopper(self):
        catalog = SlowCatalog()
        tasks = await start_shoppers(NaiveCoalescer(catalog.fetch), SHOPPERS)
        tasks[0].cancel()
        await let_tasks_run()
        catalog.release.set()
        self.assertEqual(count_failures(await outcomes(tasks)), SHOPPERS)

    async def test_a_waiting_client_giving_up_also_fails_everyone_else(self):
        catalog = SlowCatalog()
        tasks = await start_shoppers(NaiveCoalescer(catalog.fetch), SHOPPERS)
        tasks[10].cancel()
        await let_tasks_run()
        catalog.release.set()
        self.assertEqual(count_failures(await outcomes(tasks)), SHOPPERS)

    async def test_requests_are_coalesced_into_one_catalog_call(self):
        catalog = SlowCatalog()
        tasks = await start_shoppers(NaiveCoalescer(catalog.fetch), SHOPPERS)
        catalog.release.set()
        await outcomes(tasks)
        self.assertEqual(catalog.calls, 1)


class FixOneCallerLeavingDoesNotAffectOthers(unittest.IsolatedAsyncioTestCase):
    async def test_first_client_giving_up_fails_only_that_client(self):
        catalog = SlowCatalog()
        tasks = await start_shoppers(SingleFlight(catalog.fetch), SHOPPERS)
        tasks[0].cancel()
        await let_tasks_run()
        catalog.release.set()
        results = await outcomes(tasks)
        self.assertIsInstance(results[0], asyncio.CancelledError)
        self.assertEqual(results[1:], ["details of phone-42"] * (SHOPPERS - 1))

    async def test_a_waiting_client_giving_up_fails_only_that_client(self):
        catalog = SlowCatalog()
        tasks = await start_shoppers(SingleFlight(catalog.fetch), SHOPPERS)
        tasks[10].cancel()
        await let_tasks_run()
        catalog.release.set()
        self.assertEqual(count_failures(await outcomes(tasks)), 1)

    async def test_still_one_catalog_call_for_all_shoppers(self):
        catalog = SlowCatalog()
        tasks = await start_shoppers(SingleFlight(catalog.fetch), SHOPPERS)
        catalog.release.set()
        await outcomes(tasks)
        self.assertEqual(catalog.calls, 1)

    async def test_fetch_keeps_running_when_every_caller_left(self):
        catalog = SlowCatalog()
        flight = SingleFlight(catalog.fetch)
        for task in await start_shoppers(flight, 3):
            task.cancel()
        await let_tasks_run()
        self.assertTrue(flight.callers_can_join("phone-42"))
        late_shopper = asyncio.create_task(flight.get("phone-42"))
        await let_tasks_run()
        catalog.release.set()
        self.assertEqual(await late_shopper, "details of phone-42")
        self.assertEqual(catalog.calls, 1)


class FixFailuresAreSharedButNotCached(unittest.IsolatedAsyncioTestCase):
    async def test_catalog_error_reaches_every_waiter(self):
        catalog = SlowCatalog()
        catalog.error = ConnectionError("catalog down")
        tasks = await start_shoppers(SingleFlight(catalog.fetch), 5)
        catalog.release.set()
        results = await outcomes(tasks)
        for result in results:
            self.assertIsInstance(result, ConnectionError)

    async def test_next_call_after_an_error_tries_the_catalog_again(self):
        catalog = SlowCatalog()
        catalog.error = ConnectionError("catalog down")
        flight = SingleFlight(catalog.fetch)
        catalog.release.set()
        with self.assertRaises(ConnectionError):
            await flight.get("phone-42")
        catalog.error = None
        self.assertEqual(await flight.get("phone-42"), "details of phone-42")
        self.assertEqual(catalog.calls, 2)

    async def test_different_keys_are_fetched_separately(self):
        catalog = SlowCatalog()
        catalog.release.set()
        flight = SingleFlight(catalog.fetch)
        results = await asyncio.gather(flight.get("phone-42"), flight.get("case-7"))
        self.assertEqual(results, ["details of phone-42", "details of case-7"])
        self.assertEqual(catalog.calls, 2)

    async def test_key_is_cleared_after_a_successful_fetch(self):
        catalog = SlowCatalog()
        catalog.release.set()
        flight = SingleFlight(catalog.fetch)
        await flight.get("phone-42")
        self.assertFalse(flight.callers_can_join("phone-42"))


if __name__ == "__main__":
    unittest.main()
