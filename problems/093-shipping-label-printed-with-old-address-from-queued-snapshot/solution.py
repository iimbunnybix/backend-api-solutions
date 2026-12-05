"""Shipping labels printed with an address the customer had already changed.

When an order was paid, the API put a copy of the whole order (address and
all) on the job queue, and the label worker printed whatever was in that
copy. Jobs wait in the queue for minutes or hours, so a customer who fixed
their address in the meantime still got a parcel sent to the old one, and a
cancelled order still got a label.

The fix enqueues only the order ID and the version the job was created for.
The worker re-reads the order when it runs, skips cancelled orders, and
prints from the current data. If the order changed since the job was
created, the label uses the new data and the change is reported, so the
team can see how often the queue is stale.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

STATUS_PAID = "paid"
STATUS_CANCELLED = "cancelled"
STATUS_SHIPPED = "shipped"

# Outcomes of one label job.
PRINTED = "printed"
PRINTED_WITH_NEWER_DATA = "printed_with_newer_data"
SKIPPED_CANCELLED = "skipped_cancelled"
SKIPPED_ALREADY_SHIPPED = "skipped_already_shipped"
SKIPPED_MISSING = "skipped_missing"


@dataclass
class Order:
    """An order row. ``version`` goes up by one on every change."""
    order_id: str
    address: str
    status: str = STATUS_PAID
    version: int = 1


class OrderStore:
    """The orders table: the single source of truth."""

    def __init__(self) -> None:
        self._orders: dict[str, Order] = {}

    def add(self, order: Order) -> None:
        """Insert a new order."""
        self._orders[order.order_id] = order

    def get(self, order_id: str) -> Order | None:
        """Read the current row, or None if it was deleted."""
        return self._orders.get(order_id)

    def change_address(self, order_id: str, new_address: str) -> None:
        """Customer edits the shipping address."""
        order = self._orders[order_id]
        order.address = new_address
        order.version += 1

    def set_status(self, order_id: str, status: str) -> None:
        """Move the order to a new status (cancelled, shipped...)."""
        order = self._orders[order_id]
        order.status = status
        order.version += 1


@dataclass
class LabelPrinter:
    """Fake carrier API: records every label it was asked to print."""
    labels: list[tuple[str, str]] = field(default_factory=list)

    def print_label(self, order_id: str, address: str) -> None:
        """Print one shipping label."""
        self.labels.append((order_id, address))


# --- Original: the job carries a snapshot of the order -----------------------

def naive_enqueue_label_job(queue: list[dict], order: Order) -> None:
    """Put a full copy of the order on the queue."""
    queue.append({"order": copy.deepcopy(order)})


def naive_run_label_job(job: dict, printer: LabelPrinter) -> str:
    """Print from the snapshot; never looks at the current order."""
    snapshot: Order = job["order"]
    printer.print_label(snapshot.order_id, snapshot.address)
    return PRINTED


# --- Fix: the job carries a reference; the worker re-reads -------------------

@dataclass(frozen=True)
class LabelJob:
    """What goes on the queue: which order, and which version it was for."""
    order_id: str
    enqueued_version: int


def enqueue_label_job(queue: list[LabelJob], order: Order) -> None:
    """Enqueue only the ID and version, never the data itself."""
    queue.append(LabelJob(order.order_id, order.version))


def run_label_job(job: LabelJob, store: OrderStore, printer: LabelPrinter) -> str:
    """Re-read the order and print from what is true now."""
    order = store.get(job.order_id)
    if order is None:
        return SKIPPED_MISSING
    if order.status == STATUS_CANCELLED:
        return SKIPPED_CANCELLED
    # A duplicate job (queue redelivery, double click on "pay") must not
    # produce a second parcel.
    if order.status == STATUS_SHIPPED:
        return SKIPPED_ALREADY_SHIPPED
    # The version check does not block the job; it tells us the queue lag
    # was long enough for the customer to change something.
    changed_since_enqueue = order.version != job.enqueued_version
    printer.print_label(order.order_id, order.address)
    store.set_status(order.order_id, STATUS_SHIPPED)
    if changed_since_enqueue:
        return PRINTED_WITH_NEWER_DATA
    return PRINTED
