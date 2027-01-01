# 148 · Order statuses scrambled after a new status was added in the middle of the enum, because the database stored its position

## Problem
An online shop's order service kept each order's status as an integer in
the `orders` table: the index of the status in a Python list
`["created", "paid", "shipped", "delivered", "cancelled"]`. A release
added `"payment_pending"` for bank transfers and, to keep the list readable,
put it right after `"created"`.

No migration ran because "no column changed". Within an hour the warehouse
screen filled with orders marked `paid` that had shipped days earlier, and
the pickers packed them again. Customers with cancelled orders got
"delivered" emails. In the tests, five orders written before the release
(one per status) are read with the new list: **4 of 5** come back with the
wrong status. Only `created`, still at position 0, survives.

## Root cause
A stored number like `2` has no meaning of its own: it only means
"`shipped`" together with the list that wrote it. Inserting, removing or
re-sorting entries in the list silently changes the meaning of every row
already stored. The database cannot notice, because `2` is still a valid
integer, and the code cannot notice, because `2` is still a valid index.
The same happens with `enum.auto()` values or ORM "ordinal" enum columns.

## Solution
- `NamedOrderStore` stores a **stable text code** (`"shipped"`). Codes are
  never renamed or reused; adding a status adds a new code and leaves every
  existing row's meaning alone, wherever the new status appears in the code.
- A `CHECK (status IN (...))` constraint rejects a misspelt code at write
  time, and `decode_status` raises `UnknownStatusCode` for a code this version
  does not know instead of mapping it to a different status.
- `migrate_positional_rows` converts the old integer rows by decoding them
  with the list **as it was when they were written** (passed in explicitly).
  Decoding with the current list would copy the scrambled statuses into the
  new column. A position outside the old list stops the migration.
- `PositionalOrderStore` keeps the original behaviour for comparison.

## Trade-offs
- Text codes take a few more bytes per row than a small integer. If storage
  matters, keep integers but assign each status a fixed explicit number
  (`PAID = 20`) that never changes, instead of deriving it from position.
- The `CHECK` list must be widened (a migration) before a release that writes
  a new code, and old app versions that read the new code will raise; roll
  out readers first, writers second.
- The migration here is not wrapped in an explicit transaction; on a real
  database run it in one (or in batches with a resumable marker) so a failure
  midway does not leave a half-filled column.
- Some databases offer a native enum type; it also stores labels safely, but
  adding or reordering values needs `ALTER TYPE` and can lock the table.

## Run
```bash
python -m unittest -v test_solution.py
```
