"""Remove the right quote line even when someone else edited the quote first.

The quote editor sent JSON-Patch style edits that pointed at line items by
their position ("/items/2"). When two people edited the same quote, the
second edit was applied to a list that had already shifted, so it removed or
changed a different line than the one its author clicked. This module keeps
the position-based version for comparison and adds a fix that addresses each
line by its stable id and validates the whole patch before changing anything.
"""
from __future__ import annotations

from dataclasses import dataclass, field

ITEMS_PREFIX = "/items/"
QUANTITY_SUFFIX = "/quantity"


@dataclass
class LineItem:
    """One line of a sales quote."""
    item_id: str
    sku: str
    quantity: int


@dataclass
class Quote:
    items: list[LineItem] = field(default_factory=list)
    version: int = 1


class PatchConflict(Exception):
    """The patch refers to a line that no longer exists (HTTP 409)."""


class InvalidPatch(Exception):
    """The patch is malformed (HTTP 422)."""


# --------------------------------------------------------------------------
# ORIGINAL: lines addressed by their current position in the list
# --------------------------------------------------------------------------

def naive_apply_patch(quote: Quote, operations: list[dict]) -> None:
    """Apply index-based operations such as {"op": "remove", "path": "/items/2"}.

    The index was computed on the client's copy of the quote, which may be
    out of date, so it can point at a different line on the server.
    """
    for operation in operations:
        path = operation["path"]
        if operation["op"] == "remove":
            index = int(path[len(ITEMS_PREFIX):])
            del quote.items[index]
        elif operation["op"] == "replace":
            index = int(path[len(ITEMS_PREFIX):-len(QUANTITY_SUFFIX)])
            quote.items[index].quantity = operation["value"]
    quote.version += 1


# --------------------------------------------------------------------------
# FIX: lines addressed by stable id, whole patch validated first
# --------------------------------------------------------------------------

def parse_item_path(path: str) -> tuple[str, bool]:
    """Split "/items/<id>" or "/items/<id>/quantity" into (id, is_quantity)."""
    if not path.startswith(ITEMS_PREFIX):
        raise InvalidPatch(f"unsupported path {path!r}")
    rest = path[len(ITEMS_PREFIX):]
    is_quantity = rest.endswith(QUANTITY_SUFFIX)
    if is_quantity:
        rest = rest[:-len(QUANTITY_SUFFIX)]
    if not rest or "/" in rest:
        raise InvalidPatch(f"unsupported path {path!r}")
    return rest, is_quantity


def find_item(quote: Quote, item_id: str) -> LineItem:
    """Return the line with this id, or raise PatchConflict if it is gone."""
    for item in quote.items:
        if item.item_id == item_id:
            return item
    raise PatchConflict(f"line {item_id!r} no longer exists; reload the quote")


def validate_operation(quote: Quote, operation: dict, removed_ids: set[str]) -> None:
    """Check one operation against the quote as it will be at that point."""
    item_id, is_quantity = parse_item_path(operation.get("path", ""))
    if item_id in removed_ids:
        raise InvalidPatch(f"line {item_id!r} is used after being removed")
    find_item(quote, item_id)
    if operation.get("op") == "remove" and not is_quantity:
        removed_ids.add(item_id)
    elif operation.get("op") == "replace" and is_quantity:
        value = operation.get("value")
        # bool is a subclass of int in Python; "true" is not a quantity.
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise InvalidPatch(f"quantity must be a positive integer, got {value!r}")
    else:
        raise InvalidPatch(f"unsupported operation {operation!r}")


def apply_patch(quote: Quote, operations: list[dict]) -> None:
    """Apply id-based operations, all or nothing.

    Every operation is validated before any is applied, so a conflict on the
    third operation does not leave the first two half-applied.
    """
    removed_ids: set[str] = set()
    for operation in operations:
        validate_operation(quote, operation, removed_ids)
    for operation in operations:
        item_id, is_quantity = parse_item_path(operation["path"])
        if is_quantity:
            find_item(quote, item_id).quantity = operation["value"]
        else:
            quote.items.remove(find_item(quote, item_id))
    quote.version += 1
