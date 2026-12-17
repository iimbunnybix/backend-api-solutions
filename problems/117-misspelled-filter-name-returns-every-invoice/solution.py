"""An invoice API that refuses filter names it does not know.

A script asked for unpaid invoices but misspelled the filter: "statsu=unpaid".
The API ignored the name it did not know and returned every invoice, so paid
customers received payment reminders. This version answers 400 for unknown
filter names and unknown status values, and suggests the name the caller
probably meant.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from difflib import get_close_matches

HTTP_OK = 200
HTTP_BAD_REQUEST = 400
KNOWN_FILTERS = ("customer_id", "status")
KNOWN_STATUSES = ("paid", "unpaid")


@dataclass(frozen=True)
class Invoice:
    number: str
    customer_id: str
    status: str


@dataclass
class Response:
    status: int
    invoices: list[Invoice] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def matches(invoice: Invoice, query: dict[str, str]) -> bool:
    """True if the invoice passes every filter we know; other names are not looked at."""
    if "customer_id" in query and invoice.customer_id != query["customer_id"]:
        return False
    if "status" in query and invoice.status != query["status"]:
        return False
    return True


def select_invoices(invoices: list[Invoice], query: dict[str, str]) -> list[Invoice]:
    """All invoices that pass the filters."""
    return [invoice for invoice in invoices if matches(invoice, query)]


def naive_list_invoices(invoices: list[Invoice], query: dict[str, str]) -> Response:
    """Original endpoint: a filter with an unknown name is silently dropped."""
    return Response(HTTP_OK, select_invoices(invoices, query))


def describe_unknown_filter(name: str) -> str:
    """Error text for one unknown filter, with a suggestion if a known name is similar."""
    message = f"unknown filter {name!r}"
    similar_names = get_close_matches(name.lower(), KNOWN_FILTERS, n=1)
    if similar_names:
        message += f", did you mean {similar_names[0]!r}?"
    return message


def find_query_errors(query: dict[str, str]) -> list[str]:
    """Every problem in the query, so the caller can fix them all at once."""
    errors = []
    for name in query:
        if name not in KNOWN_FILTERS:
            errors.append(describe_unknown_filter(name))
    # A wrong status would return an empty list, which looks like "nobody owes us money".
    if "status" in query and query["status"] not in KNOWN_STATUSES:
        errors.append(f"unknown status {query['status']!r}, use one of {', '.join(KNOWN_STATUSES)}")
    return errors


def list_invoices(invoices: list[Invoice], query: dict[str, str]) -> Response:
    """Fixed endpoint: answer only if every part of the query was understood."""
    errors = find_query_errors(query)
    if errors:
        return Response(HTTP_BAD_REQUEST, errors=errors)
    return Response(HTTP_OK, select_invoices(invoices, query))
