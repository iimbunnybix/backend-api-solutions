"""Keep an asyncio API responsive while a slow, blocking library call runs.

An async web service renders invoice PDFs with a synchronous library. The
handler called it directly, so while one PDF rendered (200 ms here) the single
event-loop thread could not run anything else: health checks, logins and
every other request waited. Under a burst of report downloads the load
balancer's health checks timed out and healthy pods were pulled from rotation.
The fix runs the blocking call in a small, bounded thread pool with
``loop.run_in_executor`` so the event loop keeps serving other requests.
"""
from __future__ import annotations

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Awaitable, Callable

RENDER_SECONDS = 0.2           # how long the PDF library blocks per invoice
REPORT_WORKER_THREADS = 4      # PDFs rendered at the same time, at most

ReportHandler = Callable[[int], Awaitable[bytes]]


def render_invoice_pdf(order_id: int) -> bytes:
    """Stand-in for a synchronous PDF library: it blocks the calling thread."""
    time.sleep(RENDER_SECONDS)
    return f"%PDF invoice {order_id}".encode()


async def health_check() -> str:
    """What the load balancer calls every few seconds. It should be instant."""
    return "ok"


# --- original version ----------------------------------------------------
async def naive_invoice_handler(order_id: int) -> bytes:
    """The bug: a blocking call inside ``async def`` freezes the event loop.

    ``async`` does not make the call non-blocking. Until it returns, no other
    coroutine on this loop can run.
    """
    return render_invoice_pdf(order_id)


# --- fixed version -------------------------------------------------------
def make_invoice_handler(executor: ThreadPoolExecutor) -> ReportHandler:
    """Build a handler that renders PDFs on ``executor`` instead of the loop thread."""

    async def invoice_handler(order_id: int) -> bytes:
        loop = asyncio.get_running_loop()
        # WHY: the loop thread only waits on a future here, so it is free to
        # run health checks and other requests while a worker thread renders.
        return await loop.run_in_executor(executor, render_invoice_pdf, order_id)

    return invoice_handler


def make_report_executor(max_threads: int = REPORT_WORKER_THREADS) -> ThreadPoolExecutor:
    """A pool sized on purpose, not the default.

    WHY: a bounded pool caps how many PDFs render at once (memory and CPU),
    and extra requests queue instead of starting unlimited threads.
    """
    if max_threads < 1:
        raise ValueError("max_threads must be at least 1")
    return ThreadPoolExecutor(max_workers=max_threads, thread_name_prefix="pdf")


# --- measuring the effect ------------------------------------------------
async def health_latency_during_reports(handler: ReportHandler,
                                        concurrent_reports: int) -> float:
    """Start a burst of invoice downloads, then time one health check (seconds)."""
    report_tasks = []
    for order_id in range(concurrent_reports):
        report_tasks.append(asyncio.create_task(handler(order_id)))
    # The health check arrives at the same moment as the reports.
    loop = asyncio.get_running_loop()
    started = loop.time()
    # WHY: yielding lets the loop run whatever is ready, i.e. the report
    # tasks. With a blocking handler, control only comes back after they
    # have all rendered, which is exactly the delay a health check sees.
    await asyncio.sleep(0)
    await health_check()
    latency = loop.time() - started
    await asyncio.gather(*report_tasks)
    return latency


async def total_time_for_reports(handler: ReportHandler, concurrent_reports: int) -> float:
    """Wall time to finish a burst of invoice downloads (seconds)."""
    loop = asyncio.get_running_loop()
    started = loop.time()
    tasks = [asyncio.create_task(handler(order_id)) for order_id in range(concurrent_reports)]
    await asyncio.gather(*tasks)
    return loop.time() - started
