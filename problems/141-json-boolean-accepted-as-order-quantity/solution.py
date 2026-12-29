"""Validate order quantities strictly so JSON true/false are not taken as 1 and 0.

The order API checked `isinstance(quantity, int)`. In Python `bool` is a
subclass of `int`, so a client that sent `"quantity": true` passed the check
and created an order for 1 unit, and `"quantity": false` an order for 0 units.
The fix checks the exact type, rejects booleans explicitly, and returns a clear
error that names the field and the type that was received.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

MIN_QUANTITY = 1
MAX_QUANTITY = 100


class ValidationError(ValueError):
    """Raised when a request body field has the wrong type or value."""

    def __init__(self, field_name: str, message: str) -> None:
        super().__init__(f"{field_name}: {message}")
        self.field_name = field_name


@dataclass(frozen=True)
class OrderLine:
    """A validated order line."""
    sku: str
    quantity: int


def naive_validate_quantity(value: object) -> int:
    """Original check: True and False pass, because bool is a subclass of int."""
    if not isinstance(value, int):
        raise ValidationError("quantity", "must be an integer")
    if value < 0 or value > MAX_QUANTITY:
        raise ValidationError("quantity", f"must be between 0 and {MAX_QUANTITY}")
    return int(value)


def json_type_name(value: object) -> str:
    """Name of the JSON type a parsed value came from, for error messages."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def validate_quantity(value: object) -> int:
    """Accept only a real JSON integer between MIN_QUANTITY and MAX_QUANTITY."""
    # The bool check must come first: isinstance(True, int) is True in Python.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("quantity", f"must be an integer, got {json_type_name(value)}")
    if value < MIN_QUANTITY or value > MAX_QUANTITY:
        raise ValidationError("quantity",
                              f"must be between {MIN_QUANTITY} and {MAX_QUANTITY}, got {value}")
    return value


def validate_sku(value: object) -> str:
    """A SKU must be a non-empty string."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("sku", f"must be a non-empty string, got {json_type_name(value)}")
    return value


def naive_parse_order_line(body: str) -> OrderLine:
    """Original handler: parses the JSON body with the lenient quantity check."""
    data = json.loads(body)
    return OrderLine(sku=validate_sku(data.get("sku")),
                     quantity=naive_validate_quantity(data.get("quantity")))


def parse_order_line(body: str) -> OrderLine:
    """Fixed handler: parses the JSON body with the strict quantity check."""
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValidationError("body", f"must be an object, got {json_type_name(data)}")
    return OrderLine(sku=validate_sku(data.get("sku")),
                     quantity=validate_quantity(data.get("quantity")))
