"""Request coalescing ("single-flight") that never leaves waiters hanging.

A product API coalesces concurrent cache misses: the first request for a key
(the leader) calls the product service, and the others wait for its answer.
The original version only woke waiters when the load succeeded. When the
product service raised an error once, the waiters were never woken, and the
in-flight entry was never removed, so every later request for that product
also waited for the full 30-second timeout. This version hands the leader's
result OR error to every waiter and always removes the in-flight entry.
"""
from __future__ import annotations

import threading
from typing import Any, Callable

# How long a waiting request blocks before giving up (the incident's value).
DEFAULT_WAIT_TIMEOUT_SECONDS = 30.0

Loader = Callable[[], Any]


class WaitTimeout(Exception):
    """A waiting request gave up before the leader finished."""


class _InFlightCall:
    """One load in progress: the waiters' wake-up signal plus its outcome."""

    def __init__(self) -> None:
        self.done = threading.Event()
        self.result: Any = None
        self.error: BaseException | None = None
        self.waiters = 0


class NaiveSingleFlight:
    """Original coalescer: waiters are only woken when the load succeeds."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._calls: dict[str, _InFlightCall] = {}

    def waiting_count(self, key: str) -> int:
        """Number of requests currently waiting on `key` (for monitoring)."""
        with self._lock:
            call = self._calls.get(key)
            return call.waiters if call else 0

    def get(self, key: str, loader: Loader,
            timeout: float = DEFAULT_WAIT_TIMEOUT_SECONDS) -> Any:
        """Return loader() for `key`, sharing one call among concurrent requests."""
        with self._lock:
            call = self._calls.get(key)
            is_leader = call is None
            if is_leader:
                call = _InFlightCall()
                self._calls[key] = call
            else:
                call.waiters += 1
        if not is_leader:
            if not call.done.wait(timeout):
                raise WaitTimeout(f"gave up waiting for {key!r} after {timeout}s")
            return call.result
        # The bug: if loader() raises, the next three lines never run. The
        # event is never set and the stale entry stays in self._calls forever.
        call.result = loader()
        call.done.set()
        with self._lock:
            del self._calls[key]
        return call.result


class SingleFlight(NaiveSingleFlight):
    """Fixed coalescer: every outcome, success or failure, reaches the waiters."""

    def get(self, key: str, loader: Loader,
            timeout: float = DEFAULT_WAIT_TIMEOUT_SECONDS) -> Any:
        """Return loader() for `key`, or raise the leader's error immediately."""
        call, is_leader = self._join_or_lead(key)
        if is_leader:
            return self._lead(key, call, loader)
        return self._wait_for(key, call, timeout)

    def _join_or_lead(self, key: str) -> tuple[_InFlightCall, bool]:
        """Join the in-flight call for `key`, or register a new one as leader."""
        with self._lock:
            call = self._calls.get(key)
            if call is not None:
                call.waiters += 1
                return call, False
            call = _InFlightCall()
            self._calls[key] = call
            return call, True

    def _lead(self, key: str, call: _InFlightCall, loader: Loader) -> Any:
        """Run the loader and publish its outcome, whatever happens."""
        try:
            call.result = loader()
            return call.result
        except BaseException as error:
            # Record the error so waiters fail fast with the same cause.
            call.error = error
            raise
        finally:
            # Remove the entry BEFORE waking waiters, so a request arriving
            # after the failure starts a fresh load instead of reusing it.
            with self._lock:
                del self._calls[key]
            call.done.set()

    def _wait_for(self, key: str, call: _InFlightCall, timeout: float) -> Any:
        """Block until the leader finishes, then return its result or raise its error."""
        if not call.done.wait(timeout):
            raise WaitTimeout(f"gave up waiting for {key!r} after {timeout}s")
        if call.error is not None:
            raise call.error
        return call.result
