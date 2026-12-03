# 089 · After a supplier import, product pages showed other products' stock and some items read "out of stock"

## Problem
A marketplace imports supplier feeds every hour through a bulk endpoint. Each
feed line has a SKU, a name, a warehouse and a quantity. The endpoint inserts
the products in one multi-row statement and then writes the stock table.
The first imports on a new catalog were fine. From the second day on,
customer support saw orders for chairs that were not in the warehouse,
while lamps that were on the shelf showed "out of stock". The stock counts
were real numbers, just on the wrong products, so no alert fired and orders
kept being accepted for items that could not ship.

In the test feed, LAMP and DESK already exist and CHAIR and MAT are new.
After the original import, CHAIR shows LAMP's quantity (5), MAT shows CHAIR's
quantity (7), and LAMP and DESK get no stock row at all.

## Root cause
The code ran `INSERT ... ON CONFLICT (sku) DO NOTHING RETURNING id` and then
did `zip(rows, returned_ids)`. Two assumptions were wrong:

- **RETURNING only emits rows that were inserted.** A SKU that already
  exists is skipped, so 4 input rows produced 2 ids. Pairing by position
  gives row 1 the id of row 2, row 2 the id of row 4, and `zip()` silently
  stops when the shorter list runs out.
- **RETURNING has no guaranteed order.** SQLite's documentation says the
  rows appear in an arbitrary order, and PostgreSQL makes no promise either,
  so even an all-new batch is only correct by accident.

The bug is invisible on an empty catalog, which is what the first
integration tests used.

## Solution
`safe_import` in `solution.py` never pairs by position:

1. `RETURNING sku, id` makes each result row carry its own key.
2. SKUs the INSERT skipped are looked up with `SELECT sku, id ... WHERE sku IN (...)`.
3. Stock is written by looking up each input row's SKU in that map.
4. A batch with the same SKU twice is rejected up front, because "which
   quantity wins" has no right answer, and the whole import runs in one
   transaction so a rejected batch writes nothing.

`naive_import` keeps the original code for comparison.

## Trade-offs
- The extra `SELECT` for existing SKUs costs one round trip. The common
  alternative, `ON CONFLICT (sku) DO UPDATE SET name = excluded.name
  RETURNING sku, id`, returns every row in one statement but rewrites
  existing rows (new row versions, triggers, `updated_at` changes). Still
  return the key with the id.
- Very large batches hit bind-parameter limits (`SQLITE_MAX_VARIABLE_NUMBER`,
  PostgreSQL's 65,535); split them into chunks (see problem 031).
- Rejecting duplicate SKUs is strict. If suppliers legitimately send one SKU
  for several warehouses, make the duplicate check use `(sku, warehouse)`.
- An ORM's bulk insert can have the same flaw when it assigns returned
  primary keys back to objects by position; check how yours does it.

## Run
```bash
python -m unittest -v test_solution.py
```
