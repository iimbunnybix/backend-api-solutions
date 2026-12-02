"""A shared response cache that stored per-user responses and Set-Cookie headers.

The API gateway cached every successful GET for 60 seconds, keyed by path.
The /account page response carried a ``Set-Cookie: session=...`` header (the
session was refreshed on each visit) and ``Cache-Control: private``. The cache
ignored both, so the next visitor to /account got the first user's page *and*
their session cookie, and was then logged in as that stranger.

The fix decides cacheability from the response itself before storing it:
never store a response with Set-Cookie, ``private``, ``no-store`` or
``no-cache``, and never store a response to a request that sent credentials
unless the origin explicitly marked it ``public``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, Optional

CACHEABLE_STATUS = 200
# Directives that forbid a *shared* cache from reusing a response for others.
FORBIDDEN_DIRECTIVES = {"private", "no-store", "no-cache"}


@dataclass
class Request:
    path: str
    headers: Dict[str, str] = field(default_factory=dict)
    method: str = "GET"


@dataclass
class Response:
    status: int
    body: str
    headers: Dict[str, str] = field(default_factory=dict)


Origin = Callable[[Request], Response]


def header(headers: Dict[str, str], name: str) -> Optional[str]:
    """Case-insensitive header lookup (HTTP header names ignore case)."""
    for key, value in headers.items():
        if key.lower() == name.lower():
            return value
    return None


def cache_control_directives(response: Response) -> set[str]:
    """Return the lower-cased directive names, e.g. {"private", "max-age"}."""
    raw = header(response.headers, "Cache-Control") or ""
    directives = set()
    for part in raw.split(","):
        name = part.split("=")[0].strip().lower()
        if name:
            directives.add(name)
    return directives


def is_shareable(request: Request, response: Response) -> bool:
    """True only if a shared cache may serve this response to other users."""
    if request.method != "GET" or response.status != CACHEABLE_STATUS:
        return False
    # A Set-Cookie is almost always user-specific (a session, a CSRF token).
    if header(response.headers, "Set-Cookie") is not None:
        return False
    directives = cache_control_directives(response)
    if directives & FORBIDDEN_DIRECTIVES:
        return False
    # Requests with credentials get user-specific answers unless the origin
    # explicitly says the response is the same for everyone.
    sent_credentials = (header(request.headers, "Cookie") is not None
                        or header(request.headers, "Authorization") is not None)
    if sent_credentials and "public" not in directives:
        return False
    return True


class ResponseCache:
    """Path-keyed gateway cache; the store policy is pluggable."""

    def __init__(self, origin: Origin, may_store: Callable[[Request, Response], bool]) -> None:
        self._origin = origin
        self._may_store = may_store
        self._entries: Dict[str, Response] = {}
        self.origin_calls = 0

    def handle(self, request: Request) -> Response:
        """Serve from cache if possible, otherwise call the origin."""
        if request.method == "GET" and request.path in self._entries:
            return self._entries[request.path]
        self.origin_calls += 1
        response = self._origin(request)
        if self._may_store(request, response):
            self._entries[request.path] = response
        return response


def naive_may_store(request: Request, response: Response) -> bool:
    """Original policy: store every successful GET."""
    return request.method == "GET" and response.status == CACHEABLE_STATUS


def naive_gateway(origin: Origin) -> ResponseCache:
    return ResponseCache(origin, naive_may_store)


def safe_gateway(origin: Origin) -> ResponseCache:
    return ResponseCache(origin, is_shareable)
