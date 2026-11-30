"""Sync stock levels through a batch API without losing the items it rejects.

The warehouse service pushes stock updates to the storefront in batches of up
to 100 SKUs. The storefront answers 207 Multi-Status: the HTTP status only says
"the batch was read", and each item carries its own status. The original client
treated any 2xx as "every item saved" and cleared its outbox, so rejected and
temporarily locked items were silently dropped. This module checks every item's
own result, matches results by SKU (not by position), retries the retryable
ones, reports the permanent failures, and treats a missing result as a failure.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

# Per-item statuses the storefront can return inside a 207 response.
ITEM_OK = 200
ITEM_LOCKED = 409          # the SKU is being edited; try again later
ITEM_INVALID = 422         # the update itself is bad; retrying will not help
ITEM_SERVER_ERROR = 503    # temporary failure on the storefront side

RETRYABLE_ITEM_STATUSES = (ITEM_LOCKED, ITEM_SERVER_ERROR)
MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class StockUpdate:
    """One SKU's new on-hand quantity."""

    sku: str
    quantity: int


@dataclass(frozen=True)
class ItemResult:
    """The storefront's verdict for one item of a batch."""

    sku: str
    status: int
    error: str = ""


@dataclass
class BatchResponse:
    """What the batch endpoint returns: one HTTP status and per-item results."""

    http_status: int
    results: list[ItemResult]


@dataclass
class SyncReport:
    """Where every submitted update ended up after a sync."""

    saved: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)   # sku -> reason
    still_pending: list[StockUpdate] = field(default_factory=list)


class BatchApi(Protocol):
    """Anything with the storefront's batch endpoint."""

    def post_batch(self, updates: list[StockUpdate]) -> BatchResponse: ...


# --- original version ----------------------------------------------------
def naive_sync(api: BatchApi, pending: list[StockUpdate]) -> list[str]:
    """The bug: a 2xx batch status is taken to mean every item was saved.

    Returns the SKUs the client believes are saved (and removes from its outbox).
    """
    response = api.post_batch(pending)
    if 200 <= response.http_status < 300:
        return [update.sku for update in pending]
    return []


# --- fixed version -------------------------------------------------------
def results_by_sku(response: BatchResponse) -> dict[str, ItemResult]:
    """Index results by SKU.

    WHY: the storefront does not promise to return results in request order,
    so pairing item N with result N could mark the wrong SKU as saved.
    """
    indexed: dict[str, ItemResult] = {}
    for result in response.results:
        indexed[result.sku] = result
    return indexed


def classify_batch(pending: list[StockUpdate], response: BatchResponse,
                   report: SyncReport) -> list[StockUpdate]:
    """Record saved and permanently failed items; return the ones to retry."""
    if not 200 <= response.http_status < 300:
        # WHY: the whole batch was refused (e.g. 503), nothing was saved.
        return list(pending)
    results = results_by_sku(response)
    retry: list[StockUpdate] = []
    for update in pending:
        result = results.get(update.sku)
        if result is None:
            # WHY: no result means we cannot know it was saved, so it is
            # not saved. Sending a stock level twice is harmless.
            retry.append(update)
        elif result.status == ITEM_OK:
            report.saved.append(update.sku)
        elif result.status in RETRYABLE_ITEM_STATUSES:
            retry.append(update)
        else:
            report.failed[update.sku] = f"{result.status} {result.error}".strip()
    return retry


def sync(api: BatchApi, pending: list[StockUpdate], max_attempts: int = MAX_ATTEMPTS) -> SyncReport:
    """Push updates, retrying only the items that failed for temporary reasons."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    report = SyncReport()
    to_send = list(pending)
    for _attempt in range(max_attempts):
        if not to_send:
            break
        response = api.post_batch(to_send)
        to_send = classify_batch(to_send, response, report)
    # WHY: whatever is left stays in the outbox for the next sync run
    # instead of being dropped.
    report.still_pending = to_send
    return report
