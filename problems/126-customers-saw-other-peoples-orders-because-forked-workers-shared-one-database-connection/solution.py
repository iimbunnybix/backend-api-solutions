"""Forked web workers shared one database connection and swapped answers.

The app opened its database connection while loading, and the web server then
forked its workers from that loaded process. Every worker inherited the same
socket. The database answers in the order it receives queries, so a worker
that reads first can receive the answer to another worker's query. This
version remembers which process opened the connection and opens a new one the
first time it is used in a different process.
"""
from __future__ import annotations

import os
from collections import deque
from typing import Callable


class DatabaseSocket:
    """One TCP connection: answers come back in the order queries were sent."""

    def __init__(self, orders_by_customer: dict[str, str]) -> None:
        self._orders_by_customer = orders_by_customer
        self._answers_in_transit: deque[str] = deque()
        self.is_closed = False

    def send_query(self, customer: str) -> None:
        """Send a query; its answer joins the stream behind earlier answers."""
        self._answers_in_transit.append(self._orders_by_customer[customer])

    def read_answer(self) -> str:
        """Read the next answer, whoever asked for it."""
        return self._answers_in_transit.popleft()

    def close(self) -> None:
        """End the database session for every process that holds this socket."""
        self.is_closed = True


OpenSocket = Callable[[], DatabaseSocket]


class NaiveConnection:
    """Original: connect while the app loads and use that socket forever."""

    def __init__(self, open_socket: OpenSocket) -> None:
        self._socket = open_socket()

    def socket(self) -> DatabaseSocket:
        """Return the socket, even if it was opened by the parent process."""
        return self._socket


class ForkSafeConnection:
    """Fixed: each process gets its own socket, opened on first use."""

    def __init__(self, open_socket: OpenSocket,
                 current_process_id: Callable[[], int] = os.getpid) -> None:
        self._open_socket = open_socket
        self.current_process_id = current_process_id
        self._socket: DatabaseSocket | None = None
        self._owner_process_id: int | None = None

    def socket(self) -> DatabaseSocket:
        """Return this process's own socket, connecting if it has none yet."""
        process_id = self.current_process_id()
        if self._socket is None or self._owner_process_id != process_id:
            # An inherited socket is dropped but not closed: closing it would
            # send a goodbye message and end the parent's session as well.
            self._socket = self._open_socket()
            self._owner_process_id = process_id
        return self._socket
