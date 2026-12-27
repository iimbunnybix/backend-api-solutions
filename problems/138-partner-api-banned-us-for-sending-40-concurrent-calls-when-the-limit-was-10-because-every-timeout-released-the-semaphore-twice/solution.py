"""Release a concurrency permit exactly once, even when the call fails.

A shipping-rates service may call its carrier's API with at most 10 requests
in flight, enforced with ``threading.Semaphore(10)``. The error path released
the permit in an ``except`` block and then again in ``finally``. A plain
Semaphore accepts the extra release and simply adds a permit, so every failed
call raised the limit by one. After a burst of carrier timeouts the "limit of
10" allowed dozens of concurrent calls and the carrier blocked our API key.

The fix acquires and releases through ``with`` (one release per acquire, on
every path) and uses ``threading.BoundedSemaphore``, which raises ValueError
if anything ever releases more often than it acquired, so the bug cannot hide.
"""
from __future__ import annotations

import threading
from typing import Callable

CARRIER_MAX_CONCURRENT_CALLS = 10


class CarrierTimeout(Exception):
    """The carrier API did not answer in time."""


class CarrierClient:
    """Fake carrier API: a list of scripted outcomes, one per call."""

    def __init__(self, timeouts_before_success: int = 0) -> None:
        self.timeouts_left = timeouts_before_success
        self.calls = 0

    def get_rate(self, parcel_id: str) -> float:
        """Answer with a price, or time out while scripted timeouts remain."""
        self.calls += 1
        if self.timeouts_left > 0:
            self.timeouts_left -= 1
            raise CarrierTimeout(parcel_id)
        return 7.5


def naive_get_rate(limiter: threading.Semaphore, client: CarrierClient, parcel_id: str) -> float:
    """Original code: on a timeout the permit is released twice."""
    limiter.acquire()
    try:
        return client.get_rate(parcel_id)
    except CarrierTimeout:
        # Written "to free the slot quickly"; finally releases it again.
        limiter.release()
        raise
    finally:
        limiter.release()


def get_rate(limiter: threading.BoundedSemaphore, client: CarrierClient, parcel_id: str) -> float:
    """Fixed code: ``with`` releases once on success, on error, on any exception."""
    with limiter:
        return client.get_rate(parcel_id)


def new_limiter() -> threading.BoundedSemaphore:
    """A semaphore that refuses to grow beyond its starting number of permits."""
    return threading.BoundedSemaphore(CARRIER_MAX_CONCURRENT_CALLS)


def permits_available(limiter: threading.Semaphore) -> int:
    """How many calls could start right now, measured through the public API.

    Grabs permits without blocking until none are left, then gives them all
    back, so the limiter ends in the state it started in.
    """
    taken = 0
    while limiter.acquire(blocking=False):
        taken += 1
    for _ in range(taken):
        limiter.release()
    return taken


def call_ignoring_timeouts(fetch: Callable[[], float]) -> float | None:
    """Run one rate lookup the way the checkout page does: a timeout means no quote."""
    try:
        return fetch()
    except CarrierTimeout:
        return None
