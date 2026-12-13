"""Sliding-log rate limiter that counted its own rejections and locked clients out.

The public API allowed 100 requests per rolling 60 seconds per API key. The
limiter appended a timestamp to the key's log for EVERY request, including the
ones it rejected. A partner whose SDK retried a 429 every half second kept its
log full of rejected attempts, so it never fell back under the limit and was
locked out until someone noticed. The fix records only admitted requests, so
rejected traffic cannot extend a lockout, and tells the client when to retry.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

REQUEST_LIMIT = 100
WINDOW_SECONDS = 60.0


@dataclass
class Decision:
    """Outcome of one request: admitted or not, and when a retry can succeed."""
    allowed: bool
    retry_after_seconds: float = 0.0


def drop_expired(log: deque[float], now: float, window_seconds: float) -> None:
    """Remove timestamps that have slid out of the rolling window."""
    while log and log[0] <= now - window_seconds:
        log.popleft()


class NaiveSlidingLogLimiter:
    """Original limiter: every attempt is logged, admitted or not."""

    def __init__(self, limit: int = REQUEST_LIMIT, window_seconds: float = WINDOW_SECONDS):
        self.limit = limit
        self.window_seconds = window_seconds
        self.logs: dict[str, deque[float]] = {}

    def allow(self, api_key: str, now: float) -> Decision:
        """Log the attempt, then admit it if the window holds at most `limit` entries."""
        log = self.logs.setdefault(api_key, deque())
        drop_expired(log, now, self.window_seconds)
        # Bug: a rejected request is logged too, so retries keep the window full.
        log.append(now)
        return Decision(allowed=len(log) <= self.limit)


class SlidingLogLimiter:
    """Fixed limiter: only admitted requests take up room in the window."""

    def __init__(self, limit: int = REQUEST_LIMIT, window_seconds: float = WINDOW_SECONDS):
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("limit and window must be positive")
        self.limit = limit
        self.window_seconds = window_seconds
        self.logs: dict[str, deque[float]] = {}

    def allow(self, api_key: str, now: float) -> Decision:
        """Admit and log the request if there is room; otherwise say when there will be."""
        log = self.logs.setdefault(api_key, deque())
        drop_expired(log, now, self.window_seconds)
        if len(log) < self.limit:
            log.append(now)
            return Decision(allowed=True)
        # Room frees up when the oldest admitted request leaves the window.
        retry_after = log[0] + self.window_seconds - now
        return Decision(allowed=False, retry_after_seconds=retry_after)


@dataclass
class TrafficResult:
    """What one simulated client experienced."""
    admitted: int
    rejected: int
    first_success_after_burst: float | None


def aggressive_retry_client(limiter, burst: int, retry_interval: float,
                            duration_seconds: float) -> TrafficResult:
    """A partner SDK: one burst at t=0, then a request every `retry_interval` seconds.

    The SDK ignores Retry-After and simply retries, like many real clients do.
    """
    admitted = 0
    rejected = 0
    first_success = None
    for _ in range(burst):
        if limiter.allow("partner", 0.0).allowed:
            admitted += 1
        else:
            rejected += 1
    now = retry_interval
    while now <= duration_seconds:
        if limiter.allow("partner", now).allowed:
            admitted += 1
            if first_success is None:
                first_success = now
        else:
            rejected += 1
        now += retry_interval
    return TrafficResult(admitted, rejected, first_success)
