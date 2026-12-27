import asyncio
import unittest
from concurrent.futures import ThreadPoolExecutor

from solution import (ANONYMOUS_USER, AuditLog, current_user, handle_export_request,
                      run_blocking)


def warmed_up_pool() -> ThreadPoolExecutor:
    """A single worker thread that already exists before any request arrives,
    like a long-running server's pool."""
    pool = ThreadPoolExecutor(max_workers=1)
    pool.submit(lambda: None).result()
    return pool


async def serve_exports(requests: list[tuple[str, str]], use_fix: bool) -> AuditLog:
    """Handle several export requests concurrently, each in its own task."""
    audit_log = AuditLog()
    with warmed_up_pool() as pool:
        tasks = []
        for user, invoice_id in requests:
            tasks.append(handle_export_request(user, invoice_id, audit_log, pool, use_fix))
        await asyncio.gather(*tasks)
    return audit_log


REQUESTS = [("alice", "INV-1"), ("bob", "INV-2"), ("carol", "INV-3")]


class ReproduceProblem(unittest.TestCase):
    def test_every_export_is_audited_as_anonymous(self):
        audit_log = asyncio.run(serve_exports(REQUESTS, use_fix=False))
        users = [user for user, _ in audit_log.entries]
        self.assertEqual(users, [ANONYMOUS_USER] * 3)


class FixCopiesRequestContext(unittest.TestCase):
    def test_each_export_is_audited_with_its_own_user(self):
        audit_log = asyncio.run(serve_exports(REQUESTS, use_fix=True))
        self.assertEqual(sorted(audit_log.entries), [
            ("alice", "export invoice INV-1"),
            ("bob", "export invoice INV-2"),
            ("carol", "export invoice INV-3"),
        ])

    def test_pdf_is_still_returned(self):
        async def one_request() -> bytes:
            with warmed_up_pool() as pool:
                return await handle_export_request("alice", "INV-9", AuditLog(), pool)
        self.assertEqual(asyncio.run(one_request()), b"%PDF invoice INV-9")

    def test_value_set_inside_the_thread_does_not_leak_into_the_request(self):
        def switch_user() -> None:
            current_user.set("mallory")

        async def request() -> str:
            current_user.set("alice")
            with warmed_up_pool() as pool:
                await run_blocking(pool, switch_user)
            return current_user.get()
        self.assertEqual(asyncio.run(request()), "alice")

    def test_reused_worker_thread_does_not_keep_the_previous_users_value(self):
        async def two_requests_on_one_thread() -> list[str]:
            with warmed_up_pool() as pool:
                # gather() runs each coroutine as its own task, i.e. its own request.
                return await asyncio.gather(_as_user("alice", pool), _as_user("bob", pool))
        self.assertEqual(asyncio.run(two_requests_on_one_thread()), ["alice", "bob"])

    def test_without_a_logged_in_user_the_default_is_used(self):
        async def background_job() -> str:
            with warmed_up_pool() as pool:
                return await run_blocking(pool, current_user.get)
        self.assertEqual(asyncio.run(background_job()), ANONYMOUS_USER)


async def _as_user(user: str, pool: ThreadPoolExecutor) -> str:
    """Set the user for this task, then read it back from the worker thread."""
    current_user.set(user)
    return await run_blocking(pool, current_user.get)


if __name__ == "__main__":
    unittest.main()
