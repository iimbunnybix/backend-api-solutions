# 141 · Warehouse received orders for 1 and 0 units that no customer typed, because the API accepted JSON true/false as quantities

## Problem
A grocery chain's order API (`POST /orders`) takes lines like
`{"sku": "KETTLE-RED", "quantity": 3}`. After a partner app shipped a new
"quick add" button, the warehouse started seeing two odd kinds of orders:
lines for exactly **1** unit when the shopper had picked several, and lines
for **0** units that still reserved a picking slot, printed a label and
created a delivery stop. Support refunded the short deliveries by hand and
the warehouse wasted picker time on empty lines.

The partner app was sending `"quantity": true` when the shopper tapped
"add" and `"quantity": false` when they untapped it. The API answered
`201 Created` to both.

## Root cause
The validator checked `isinstance(quantity, int)`. In Python `bool` is a
subclass of `int`: `isinstance(True, int)` is `True`, and `True == 1`,
`False == 0`. So `json.loads` produced a `bool`, the type check passed, the
range check (`0 <= quantity <= 100`) passed, and the order was stored as 1
or 0 units. The range also allowed 0, so `false` was not stopped by it.

## Solution
`validate_quantity` in `solution.py`:

- rejects `bool` **before** the integer check, because the integer check
  alone cannot tell them apart;
- rejects every other non-integer JSON value (`2.0`, `"2"`, `null`, a
  missing field), so the API never guesses what a client meant;
- requires `1 <= quantity <= 100`, so a zero-unit line is impossible even if
  a client sends a real `0`;
- raises `ValidationError` with the field name and the JSON type received
  (`quantity: must be an integer, got boolean`), which the handler turns
  into a `400` the partner can act on.

`naive_validate_quantity` keeps the original check for comparison.

## Trade-offs
- Rejecting `2.0` and `"2"` is stricter than some clients expect. It may
  break a sloppy client that worked before; announce it and log rejected
  types for a while before enforcing, or accept them in an old API version.
- A schema library (JSON Schema, pydantic in strict mode) does this for
  every field and is the better long-term fix; hand-written checks drift.
  Check its coercion rules: lenient modes may convert values you meant to
  reject.
- The same trap hides elsewhere in Python: `sum()` over booleans counts
  them, and `True`/`False` dict keys collide with `1` and `0`.

## Run
```bash
python -m unittest -v test_solution.py
```
