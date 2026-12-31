"""Never reuse a keep-alive connection after a request on it timed out.

The account service fetched orders from the order API over pooled HTTP/1.1
keep-alive connections. When a read timed out, the client gave the connection
back to the pool, but the server was still working and later wrote the
response onto that connection. The next request that borrowed it read that
late response as its own, so a customer was shown another customer's order.

The fix closes (discards) a connection whenever a request on it fails, so a
late response can never be read by anyone. As a second guard the client
checks that the response echoes the request id it sent.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

DEFAULT_LATENCY_SECONDS = 0.05
READ_TIMEOUT_SECONDS = 1.0


class ReadTimeout(Exception):
    """No response arrived before the client's read deadline."""


class ResponseMismatch(Exception):
    """The response on the wire belongs to a different request."""


@dataclass
class FakeClock:
    now: float = 0.0


@dataclass(frozen=True)
class Response:
    request_id: str
    body: str


@dataclass
class FakeOrderApi:
    """Answers GET /orders/<customer> after a per-path delay."""

    slow_paths: dict[str, float] = field(default_factory=dict)

    def latency_for(self, path: str) -> float:
        return self.slow_paths.get(path, DEFAULT_LATENCY_SECONDS)

    def handle(self, request_id: str, path: str) -> Response:
        customer = path.rsplit("/", 1)[1]
        return Response(request_id, f"orders of {customer}")


class FakeConnection:
    """One keep-alive connection: responses arrive in the order requests were sent."""

    def __init__(self, clock: FakeClock, api: FakeOrderApi, connection_id: int) -> None:
        self.clock = clock
        self.api = api
        self.connection_id = connection_id
        self.closed = False
        # (time the bytes arrive, response) for every request still in flight.
        self.in_flight: deque[tuple[float, Response]] = deque()

    def send(self, request_id: str, path: str) -> None:
        ready_at = self.clock.now + self.api.latency_for(path)
        self.in_flight.append((ready_at, self.api.handle(request_id, path)))

    def read(self, timeout: float) -> Response:
        """Return the next response on the wire, or raise ReadTimeout."""
        deadline = self.clock.now + timeout
        ready_at, response = self.in_flight[0]
        if ready_at > deadline:
            self.clock.now = deadline
            # The server keeps working: the response stays queued on the socket.
            raise ReadTimeout(f"no response within {timeout}s")
        self.clock.now = max(self.clock.now, ready_at)
        self.in_flight.popleft()
        return response

    def close(self) -> None:
        self.closed = True
        self.in_flight.clear()


class ConnectionPool:
    """Keeps idle connections for reuse and counts how many were ever opened."""

    def __init__(self, clock: FakeClock, api: FakeOrderApi) -> None:
        self.clock = clock
        self.api = api
        self.idle: list[FakeConnection] = []
        self.opened = 0

    def acquire(self) -> FakeConnection:
        if self.idle:
            return self.idle.pop()
        self.opened += 1
        return FakeConnection(self.clock, self.api, self.opened)

    def release(self, connection: FakeConnection) -> None:
        if not connection.closed:
            self.idle.append(connection)


def naive_fetch(pool: ConnectionPool, request_id: str, path: str,
                timeout: float = READ_TIMEOUT_SECONDS) -> str:
    """Original client: the connection always goes back to the pool."""
    connection = pool.acquire()
    try:
        connection.send(request_id, path)
        return connection.read(timeout).body
    finally:
        # Bug: after a timeout this connection still has a response coming.
        pool.release(connection)


def fixed_fetch(pool: ConnectionPool, request_id: str, path: str,
                timeout: float = READ_TIMEOUT_SECONDS) -> str:
    """Fixed client: a connection that saw any error is closed, never reused."""
    connection = pool.acquire()
    try:
        connection.send(request_id, path)
        response = connection.read(timeout)
        check_response_matches(response, request_id)
    except Exception:
        # We no longer know what is left on this socket, so nobody may read it.
        connection.close()
        raise
    pool.release(connection)
    return response.body


def check_response_matches(response: Response, request_id: str) -> None:
    """Defence in depth: refuse a response that answers a different request."""
    if response.request_id != request_id:
        raise ResponseMismatch(
            f"sent {request_id!r} but received the answer to {response.request_id!r}")
