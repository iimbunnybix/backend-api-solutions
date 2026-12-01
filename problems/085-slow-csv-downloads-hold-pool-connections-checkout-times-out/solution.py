"""Stream a large CSV export without tying a pooled DB connection to the client.

The orders export streamed rows straight from an open database cursor: the
generator checked out a pooled connection, then yielded row after row to the
HTTP response. The connection stayed checked out until the *client* finished
downloading, so a handful of slow mobile downloads held most of the pool and
checkout requests timed out waiting for a connection.
The fix reads the table in bounded keyset-paged chunks ("orders with id > the
last id I sent, 500 at a time"). A connection is checked out only while one
chunk is fetched and is released *before* any row is handed to the client.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Callable, Iterator, Optional

EXPORT_CHUNK_ROWS = 500        # rows fetched per connection checkout
CSV_HEADER = ("order_id", "customer", "total_cents")


class PoolExhaustedError(Exception):
    """Raised when every connection in the pool is checked out.

    A real pool would wait up to its checkout timeout first; the fake fails
    at once so the tests stay instant.
    """


@dataclass(frozen=True)
class OrderRow:
    order_id: int
    customer: str
    total_cents: int


class FakeOrdersTable:
    """In-memory stand-in for the orders table, keyed by a unique order_id."""

    def __init__(self) -> None:
        self._rows: dict[int, OrderRow] = {}

    def insert(self, row: OrderRow) -> None:
        """Add a row; order_id is the primary key, so duplicates are refused."""
        if row.order_id in self._rows:
            raise ValueError(f"duplicate order_id {row.order_id}")
        self._rows[row.order_id] = row

    def delete(self, order_id: int) -> None:
        """Remove a row (used to show keyset paging does not skip rows)."""
        del self._rows[order_id]

    def rows_in_order(self) -> list[OrderRow]:
        """All rows sorted by order_id, like ORDER BY order_id."""
        return [self._rows[order_id] for order_id in sorted(self._rows)]


class FakeConnection:
    """One pooled connection that can run the two queries the export needs."""

    def __init__(self, table: FakeOrdersTable) -> None:
        self._table = table

    def stream_all_orders(self) -> Iterator[OrderRow]:
        """SELECT ... ORDER BY order_id, read lazily through a server-side cursor."""
        for row in self._table.rows_in_order():
            yield row

    def fetch_orders_after(self, last_order_id: Optional[int], limit: int) -> list[OrderRow]:
        """SELECT ... WHERE order_id > :last ORDER BY order_id LIMIT :limit."""
        page: list[OrderRow] = []
        for row in self._table.rows_in_order():
            if last_order_id is not None and row.order_id <= last_order_id:
                continue
            page.append(row)
            if len(page) == limit:
                break
        return page


class FakeConnectionPool:
    """A fixed-size pool that counts how many connections are checked out."""

    def __init__(self, table: FakeOrdersTable, size: int) -> None:
        if size < 1:
            raise ValueError("pool size must be at least 1")
        self._idle = [FakeConnection(table) for _ in range(size)]
        self.in_use = 0

    def checkout(self) -> FakeConnection:
        """Take an idle connection or fail if none is left."""
        if not self._idle:
            raise PoolExhaustedError("no idle connection in the pool")
        self.in_use += 1
        return self._idle.pop()

    def release(self, connection: FakeConnection) -> None:
        """Give a connection back so another request can use it."""
        if self.in_use == 0:
            raise ValueError("release without a matching checkout")
        self.in_use -= 1
        self._idle.append(connection)


def format_csv_line(values: tuple) -> str:
    """One CSV line with proper quoting (customer names can contain commas)."""
    buffer = io.StringIO()
    csv.writer(buffer).writerow(values)
    return buffer.getvalue()


def format_order(row: OrderRow) -> str:
    """The CSV line for one order."""
    return format_csv_line((row.order_id, row.customer, row.total_cents))


# --- original version ----------------------------------------------------
def naive_export_orders_csv(pool: FakeConnectionPool) -> Iterator[str]:
    """The bug: yields rows from an open cursor while holding the connection.

    Each ``yield`` waits until the client has taken the line. A phone on a
    slow network may need minutes for a large export, and the connection
    stays checked out the whole time.
    """
    connection = pool.checkout()
    try:
        yield format_csv_line(CSV_HEADER)
        for row in connection.stream_all_orders():
            yield format_order(row)
    finally:
        pool.release(connection)


# --- fixed version -------------------------------------------------------
def fetch_chunk(pool: FakeConnectionPool, last_order_id: Optional[int],
                chunk_size: int) -> list[OrderRow]:
    """Fetch one page and return the connection before the caller sees any row."""
    connection = pool.checkout()
    try:
        return connection.fetch_orders_after(last_order_id, chunk_size)
    finally:
        # WHY: release even if the query fails, or a broken export leaks.
        pool.release(connection)


def export_orders_csv(pool: FakeConnectionPool,
                      chunk_size: int = EXPORT_CHUNK_ROWS) -> Iterator[str]:
    """Stream the export, holding a connection only while a chunk is fetched.

    Validation runs here, eagerly, rather than inside the generator, so a bad
    chunk size fails when the export is created and not on the first read.
    """
    if isinstance(chunk_size, bool) or not isinstance(chunk_size, int):
        raise TypeError("chunk_size must be an int")
    if chunk_size < 1:
        raise ValueError("chunk_size must be at least 1")
    return _stream_chunks(pool, chunk_size)


def _stream_chunks(pool: FakeConnectionPool, chunk_size: int) -> Iterator[str]:
    """Yield the header, then each keyset page; no connection is held while yielding."""
    yield format_csv_line(CSV_HEADER)
    last_order_id: Optional[int] = None
    while True:
        chunk = fetch_chunk(pool, last_order_id, chunk_size)
        for row in chunk:
            yield format_order(row)
        # WHY: a short page means the table has no more rows after it.
        if len(chunk) < chunk_size:
            return
        # WHY keyset, not OFFSET: "id > last sent id" neither skips nor
        # repeats rows when other rows are inserted or deleted meanwhile.
        last_order_id = chunk[-1].order_id


# --- simulating slow clients ---------------------------------------------
ExportFactory = Callable[[FakeConnectionPool], Iterator[str]]


@dataclass
class SimulationResult:
    failed_checkouts: int          # other requests that found the pool empty
    peak_held_while_clients_wait: int  # connections held between client reads


def simulate_slow_downloads(make_export: ExportFactory, pool: FakeConnectionPool,
                            slow_clients: int, ticks: int) -> SimulationResult:
    """Step-driven fake clock: each tick every slow client reads one line.

    Between ticks the clients are "on the network". That is when a checkout
    request arrives and when we count the connections the exports still hold.
    """
    downloads = [make_export(pool) for _ in range(slow_clients)]
    result = SimulationResult(failed_checkouts=0, peak_held_while_clients_wait=0)
    for _tick in range(ticks):
        for download in downloads:
            next(download, None)
        result.peak_held_while_clients_wait = max(result.peak_held_while_clients_wait,
                                                  pool.in_use)
        try:
            pool.release(pool.checkout())
        except PoolExhaustedError:
            result.failed_checkouts += 1
    # The clients disconnect; closing runs each export's cleanup.
    for download in downloads:
        download.close()
    return result
