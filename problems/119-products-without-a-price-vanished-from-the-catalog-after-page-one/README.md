# 119 · Products without a price vanished from the catalog after page one

## Problem
A shop's catalog API lists products sorted by price, cheapest first, with keyset
pagination: each response carries a cursor holding the last row's price and id, and the
next request asks for rows after that position. New products are imported from suppliers
before the pricing team sets their price, so for a few days their `price` column is NULL.

Merchandisers noticed that newly imported products never showed up in the app's
"price: low to high" view, although the product pages existed and search found them.
Products that were not yet priced were invisible exactly when the team was checking them,
and some were never priced because nobody saw them in the list.

The tests use 10 products, 4 of them without a price. With 3 products per page the client
receives the 6 priced products and then the listing ends; the 4 unpriced ones never appear.
If a page happens to end inside the block of unpriced products (page size 8), the next
page comes back empty.

## Root cause
The next-page query was

```sql
WHERE price > :last_price OR (price = :last_price AND id > :last_id)
```

In SQL every comparison with NULL is "unknown", which a `WHERE` clause treats as false.

- After a priced row, `price > 900` is unknown for NULL prices, so those rows are skipped.
- After an unpriced row, the cursor price is NULL, so `price > NULL` is unknown for
  **every** row and the page is empty.

The `ORDER BY` put NULLs at the end, but the `WHERE` clause did not know about that order,
so the two disagreed about what "after" means.

## Solution
- The sort order is written out explicitly: `ORDER BY price IS NULL, price, id`. Priced rows
  come first, NULL prices last, and `id` breaks ties. This does not depend on the database's
  default NULL placement, which differs between SQLite/MySQL (NULLs first) and PostgreSQL
  (NULLs last for ascending order).
- The `WHERE` clause matches that order in two cases:
  - cursor on a priced row: bigger price, or same price with bigger id, **or price IS NULL**;
  - cursor on an unpriced row: `price IS NULL AND id > :last_id`.
- The cursor stores `price=None` for an unpriced row, so the server knows which case to use.

The tests walk every page size from 1 to 11 and check that every product appears exactly
once, in the right order. They also cover catalogs with no prices, all prices, no products,
and an unpriced product added while a client is paging.

## Trade-offs
- An index on `(price, id)` cannot serve the `OR price IS NULL` branch as one range scan.
  On large tables use an expression index on `(price IS NULL, price, id)` (PostgreSQL and
  SQLite support expression indexes), or store a NOT NULL sort key such as a very large
  sentinel price used only for sorting.
- Making the column NOT NULL would avoid the problem, but "no price yet" is real information
  here; inventing a price of 0 would put unpriced products at the top of the list as the
  cheapest items.
- The same bug appears with any nullable sort column (last login, due date, rating). Every
  keyset cursor needs a NULL-aware comparison or a NOT NULL sort key.

## Run
```bash
python -m unittest -v test_solution.py
```
