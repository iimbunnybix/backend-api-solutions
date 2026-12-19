"""Rate-limit each signed-in user, not each IP address.

The API limited every client IP to 60 requests per minute. Mobile carriers put
thousands of phones behind a few public IPv4 addresses (carrier-grade NAT), so
all of those users shared one 60-request budget and most of them got 429s,
while one abusive script on its own IP got the full budget. This version keys
the limit on the authenticated user, and only falls back to the IP (with a
larger budget) for anonymous requests. The original IP-keyed limiter is kept
for comparison.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

WINDOW_SECONDS = 60
REQUESTS_PER_USER_PER_WINDOW = 60
# Anonymous traffic can only be told apart by IP, and one IP may be a whole
# carrier, so it gets a bigger shared budget than one person would need.
ANONYMOUS_REQUESTS_PER_IP_PER_WINDOW = 600


@dataclass(frozen=True)
class Request:
    """The parts of an HTTP request the limiter looks at."""
    client_ip: str
    user_id: str | None = None


class FixedWindowLimiter:
    """Counts requests per key in fixed windows of WINDOW_SECONDS."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self.clock = clock
        self.counts: dict[tuple[str, int], int] = {}

    def allow(self, key: str, limit: int) -> bool:
        """Count one request for `key`; False once it is over `limit` this window."""
        window = int(self.clock() // WINDOW_SECONDS)
        count = self.counts.get((key, window), 0) + 1
        self.counts[(key, window)] = count
        return count <= limit


def original_allow(limiter: FixedWindowLimiter, request: Request) -> bool:
    """Original rule: one budget per client IP, whoever is behind it."""
    return limiter.allow(f"ip:{request.client_ip}", REQUESTS_PER_USER_PER_WINDOW)


def limit_key_and_budget(request: Request) -> tuple[str, int]:
    """Pick what to count against: the user if known, otherwise the IP.

    The user id must come from a verified session or token, never from a
    header the client can set, or an attacker could pick a fresh id per call.
    """
    if request.user_id is not None:
        return f"user:{request.user_id}", REQUESTS_PER_USER_PER_WINDOW
    return f"ip:{request.client_ip}", ANONYMOUS_REQUESTS_PER_IP_PER_WINDOW


def allow(limiter: FixedWindowLimiter, request: Request) -> bool:
    """Fixed rule: signed-in users each get their own budget."""
    key, budget = limit_key_and_budget(request)
    return limiter.allow(key, budget)


@dataclass
class TrafficResult:
    """How many requests were allowed and rejected, and how many users saw a 429."""
    allowed: int = 0
    rejected: int = 0
    users_throttled: int = 0


def replay_minute(decide: Callable[[FixedWindowLimiter, Request], bool],
                  limiter: FixedWindowLimiter, requests: list[Request]) -> TrafficResult:
    """Send `requests` through a decision function and tally the outcome."""
    result = TrafficResult()
    throttled_users: set[str | None] = set()
    for request in requests:
        if decide(limiter, request):
            result.allowed += 1
        else:
            result.rejected += 1
            throttled_users.add(request.user_id)
    result.users_throttled = len(throttled_users)
    return result


def carrier_nat_traffic(user_count: int, requests_per_user: int, shared_ip: str) -> list[Request]:
    """Signed-in phones behind one carrier IP, their requests interleaved."""
    requests = []
    for _ in range(requests_per_user):
        for user_number in range(user_count):
            requests.append(Request(shared_ip, f"phone-user-{user_number}"))
    return requests
