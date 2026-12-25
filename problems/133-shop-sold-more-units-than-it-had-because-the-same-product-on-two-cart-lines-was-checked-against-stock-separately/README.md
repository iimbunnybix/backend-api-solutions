# 133 · Shop sold more units than it had because the same product on two cart lines was checked against stock separately

## Problem
A home-goods shop's checkout API accepts an order as a list of lines, each a SKU and
a quantity. The mobile app added a "buy again" button and the web shop added bundles,
and both could put a product into the cart that was already there, as a second line.
Within a week the warehouse had several products with negative stock: orders had been
confirmed and paid for lamps that did not exist. Customers got cancellation emails days
later, and support had to refund and apologise for every one.

Example from the tests: 3 lamps in stock, an order with `lamp × 2`, `bulb × 1`,
`lamp × 2`. The order was accepted and stock went to **-1**, although a single
`lamp × 4` line was correctly rejected.

## Root cause
The handler checked **each line on its own** against the current stock, and only
reserved after all checks passed. Nothing had been taken yet while checking, so the
second `lamp` line saw the same 3 units the first line saw. Each line asked for 2,
both passed, and the order took 4. The check validated lines, but stock is consumed
per SKU.

## Solution
- **Sum the quantities per SKU first** (`total_quantity_per_sku`), then compare each
  total with the stock. An order needs what all its lines add up to.
- **Validate every line before summing**: quantities must be 1 to 1000. Otherwise a
  `-3` line could cancel out a `+5` line and pass the check with a total of 2.
- **All-or-nothing**: shortages are collected for every SKU first and the order is
  rejected before anything is taken, with one message naming every short SKU.
- In a real database, do the check and the decrement in one transaction with a
  conditional update (`... WHERE units >= :total`), so two concurrent orders cannot
  both pass the check either.

## Trade-offs
- Merging lines changes what the API returns: the reservation is per SKU, so if the
  order record must keep the original lines (e.g. different prices per line), store
  both.
- A conditional update per SKU in one transaction locks those rows until commit; for
  very hot products consider escrow or sharded counters instead.
- Rejecting duplicate SKUs outright (400) is simpler, but breaks the bundle feature;
  summing is what customers expect.

## Run
```bash
python -m unittest -v test_solution.py
```
