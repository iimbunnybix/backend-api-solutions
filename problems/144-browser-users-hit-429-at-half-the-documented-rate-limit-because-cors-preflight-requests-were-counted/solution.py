"""Stop CORS preflight requests from eating half of a browser client's rate limit.

A browser sends an OPTIONS "preflight" before every cross-origin request that
carries an Authorization header, unless it has a cached preflight result for
that exact URL. The API's rate limiter counted those preflights like real
calls, so a dashboard loading many different URLs hit 429 at half the
documented limit. The 429 also had no CORS headers, so the browser hid it and
the app only saw a generic network error.

The fix answers preflights without counting them, lets browsers cache them
(Access-Control-Max-Age), and puts CORS headers on 429 responses so the app
can read the status and Retry-After.
"""
from __future__ import annotations

from dataclasses import dataclass, field

REQUESTS_PER_WINDOW = 100
WINDOW_SECONDS = 60
ALLOWED_ORIGIN = "https://dashboard.shop.example"
# Without Access-Control-Max-Age the Fetch standard caches a preflight for
# 5 seconds; Chromium caps any larger value at 2 hours.
DEFAULT_PREFLIGHT_CACHE_SECONDS = 5
BROWSER_MAX_PREFLIGHT_CACHE_SECONDS = 7200
PREFLIGHT_MAX_AGE_SECONDS = 7200
CORS_ERROR = "cors-error"


@dataclass
class FakeClock:
    now: float = 0.0


@dataclass
class Request:
    method: str
    path: str
    client_ip: str
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class Response:
    status: int
    headers: dict[str, str] = field(default_factory=dict)


class FixedWindowLimiter:
    """At most ``limit`` requests per key in each ``window_seconds`` window."""

    def __init__(self, clock: FakeClock, limit: int, window_seconds: int) -> None:
        self.clock, self.limit, self.window_seconds = clock, limit, window_seconds
        self.counts: dict[tuple[str, int], int] = {}

    def allow(self, key: str) -> bool:
        """Count one request for ``key``; False once the window is full."""
        window = int(self.clock.now // self.window_seconds)
        used = self.counts.get((key, window), 0)
        if used >= self.limit:
            return False
        self.counts[(key, window)] = used + 1
        return True

    def retry_after(self) -> int:
        """Whole seconds until the current window ends."""
        return int(self.window_seconds - self.clock.now % self.window_seconds) or 1


def is_preflight(request: Request) -> bool:
    """A CORS preflight is OPTIONS with Origin and Access-Control-Request-Method."""
    return (request.method == "OPTIONS" and "Origin" in request.headers
            and "Access-Control-Request-Method" in request.headers)


def cors_headers() -> dict[str, str]:
    """Headers that let the dashboard's origin read our responses."""
    return {"Access-Control-Allow-Origin": ALLOWED_ORIGIN, "Vary": "Origin"}


class Api:
    """The API's front door: rate limiting, CORS and the real handler."""

    def __init__(self, clock: FakeClock, count_preflights: bool,
                 preflight_max_age: int | None, cors_on_429: bool) -> None:
        self.limiter = FixedWindowLimiter(clock, REQUESTS_PER_WINDOW, WINDOW_SECONDS)
        self.count_preflights = count_preflights
        self.preflight_max_age = preflight_max_age
        self.cors_on_429 = cors_on_429
        self.handled_calls = 0

    def handle(self, request: Request) -> Response:
        """Answer one request."""
        preflight = is_preflight(request)
        # Preflights carry no credentials, so the limiter can only key by IP.
        if (self.count_preflights or not preflight) and not self.limiter.allow(request.client_ip):
            return self._too_many_requests()
        if preflight:
            return self._preflight_response()
        self.handled_calls += 1
        return Response(200, cors_headers())

    def _preflight_response(self) -> Response:
        """Allow the dashboard's methods and headers, cacheable if configured."""
        headers = cors_headers()
        headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH"
        headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
        if self.preflight_max_age is not None:
            headers["Access-Control-Max-Age"] = str(self.preflight_max_age)
        return Response(204, headers)

    def _too_many_requests(self) -> Response:
        """429 with Retry-After; with CORS headers the browser lets the app see it."""
        headers = {"Retry-After": str(self.limiter.retry_after())}
        if self.cors_on_429:
            headers.update(cors_headers())
            headers["Access-Control-Expose-Headers"] = "Retry-After"
        return Response(429, headers)


def naive_api(clock: FakeClock) -> Api:
    """Original setup: preflights counted, never cached, 429 without CORS."""
    return Api(clock, count_preflights=True, preflight_max_age=None, cors_on_429=False)


def fixed_api(clock: FakeClock) -> Api:
    """Fixed setup: preflights free and cacheable, 429 readable by the app."""
    return Api(clock, count_preflights=False, preflight_max_age=PREFLIGHT_MAX_AGE_SECONDS,
               cors_on_429=True)


class FakeBrowser:
    """Sends preflights and caches their results the way the Fetch standard says."""

    def __init__(self, clock: FakeClock, api: Api, client_ip: str = "203.0.113.7") -> None:
        self.clock, self.api, self.client_ip = clock, api, client_ip
        self.preflight_cache: dict[tuple[str, str], float] = {}  # (method, path) -> expiry
        self.preflights_sent = 0

    def fetch(self, method: str, path: str) -> int | str:
        """An authenticated cross-origin call; the status, or CORS_ERROR if hidden."""
        if not self._preflight_ok(method, path):
            return CORS_ERROR
        headers = {"Origin": ALLOWED_ORIGIN, "Authorization": "Bearer test"}
        response = self.api.handle(Request(method, path, self.client_ip, headers))
        if "Access-Control-Allow-Origin" not in response.headers:
            return CORS_ERROR  # the browser hides the real status from the app
        return response.status

    def _preflight_ok(self, method: str, path: str) -> bool:
        """Use a cached preflight result, or send a new preflight."""
        if self.preflight_cache.get((method, path), -1.0) > self.clock.now:
            return True
        headers = {"Origin": ALLOWED_ORIGIN, "Access-Control-Request-Method": method,
                   "Access-Control-Request-Headers": "authorization"}
        response = self.api.handle(Request("OPTIONS", path, self.client_ip, headers))
        self.preflights_sent += 1
        if response.status >= 300 or "Access-Control-Allow-Origin" not in response.headers:
            return False
        max_age = int(response.headers.get("Access-Control-Max-Age", DEFAULT_PREFLIGHT_CACHE_SECONDS))
        self.preflight_cache[(method, path)] = self.clock.now + min(max_age, BROWSER_MAX_PREFLIGHT_CACHE_SECONDS)
        return True
