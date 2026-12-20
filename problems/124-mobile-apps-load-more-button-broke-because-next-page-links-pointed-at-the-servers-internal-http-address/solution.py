"""Pagination "next" links that point at the public API, not the app server.

The orders API returns a "next" URL for the following page. It built that URL
from the scheme and Host header of the request the app server received. Behind
a TLS-terminating load balancer that request is plain HTTP to an internal
address, so clients got links like http://10.0.0.5:8080/v1/orders?cursor=...
which the mobile app could not reach, and "load more" failed. This version
builds links from a configured public base URL and keeps every other query
parameter of the original request.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit

# The address customers use; set from configuration, never from the request.
PUBLIC_BASE_URL = "https://api.shop.example"
CURSOR_PARAM = "cursor"


@dataclass
class IncomingRequest:
    """The request as the app server sees it, after the load balancer."""

    scheme: str
    host: str
    path: str
    query: str = ""
    headers: dict[str, str] = field(default_factory=dict)


def _query_with_cursor(query: str, cursor: str) -> str:
    """Return the query string with `cursor` set, keeping all other params.

    Dropping filters such as status=shipped would make page 2 a different list.
    """
    pairs = []
    for name, value in parse_qsl(query, keep_blank_values=True):
        if name != CURSOR_PARAM:
            pairs.append((name, value))
    pairs.append((CURSOR_PARAM, cursor))
    return urlencode(pairs)


def naive_next_link(request: IncomingRequest, cursor: str) -> str:
    """Original: echo back whatever scheme and host this server was called with."""
    query = _query_with_cursor(request.query, cursor)
    # The bug: behind a proxy these are the proxy-to-app hop's values
    # ("http", "10.0.0.5:8080"), not the address the client used.
    return f"{request.scheme}://{request.host}{request.path}?{query}"


def next_link(request: IncomingRequest, cursor: str, public_base_url: str = PUBLIC_BASE_URL) -> str:
    """Fixed: the origin comes from configuration; only path and query from the request.

    Request headers (Host, X-Forwarded-Host, X-Forwarded-Proto) are ignored on
    purpose: anyone can send them, so trusting them lets a caller put an
    attacker's domain into links that other clients may cache and follow.
    """
    base = public_base_url.rstrip("/")
    query = _query_with_cursor(request.query, cursor)
    return f"{base}{request.path}?{query}"


@dataclass
class Order:
    """One order row; ids increase with creation time."""

    order_id: int


def list_orders_page(orders: list[Order], after_id: int, limit: int) -> tuple[list[Order], str | None]:
    """Keyset page: orders with id > after_id, plus the cursor for the next page.

    The cursor is None on the last page so clients know to stop.
    """
    page = []
    for order in orders:
        if order.order_id > after_id:
            page.append(order)
        if len(page) == limit:
            break
    has_more = bool(page) and page[-1].order_id < orders[-1].order_id
    cursor = str(page[-1].order_id) if has_more else None
    return page, cursor


def cursor_from_query(query: str) -> int:
    """Read the cursor (last seen order id) from a query string; 0 means start."""
    for name, value in parse_qsl(query):
        if name == CURSOR_PARAM:
            return int(value)
    return 0


def limit_from_query(query: str, default: int) -> int:
    """Read the page size from the query string."""
    for name, value in parse_qsl(query):
        if name == "limit":
            return int(value)
    return default


def origin_of(url: str) -> str:
    """scheme://host[:port] of a URL, used to check where a link points."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"
