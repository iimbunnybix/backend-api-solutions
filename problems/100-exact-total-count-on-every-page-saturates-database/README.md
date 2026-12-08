# 100 · Opening the order list for big merchants pinned database CPU at 100% and every page took seconds

## Problem
A marketplace's seller dashboard lists orders 50 per page, filtered by
status, with "Showing 1-50 of 240,000" and a page count at the top. Small
sellers never noticed anything. When a few large sellers (hundreds of
thousands of orders each) started keeping the dashboard open with
auto-refresh, the primary database's CPU went to 100%, the order list took
several seconds, and unrelated queries (checkout, inventory) slowed down
with it.

Slow-query logs showed the cost was not the page query but
`SELECT COUNT(*) FROM orders WHERE seller_id = ? AND status = ?`, run on
every page request.

In the test a big seller has 300,000 orders, 240,000 of them shipped. One
request for the first page of shipped orders reads **240,050** index
entries: 240,000 for the count and 50 for the page. A hundred refreshes read
**24,005,000** entries to show 5,000 rows.

## Root cause
**An exact count has to visit every matching row, every time.** Databases
with MVCC (PostgreSQL, MySQL InnoDB) do not keep a ready-made row count per
filter: each transaction may see a different set of rows, so `COUNT(*)` walks
the whole index range (or the table) for the filter. Its cost grows with the
number of matches, not with the page size. The endpoint paid that full cost
on every page, refresh and "next" click, only to print a number nobody
needed exactly and to decide whether to show a "next" link.

## Solution
`list_orders` keeps the page query and replaces the exact count:

1. **Capped count.** Count at most `COUNT_CAP + 1` (10,001) matches
   (`SELECT COUNT(*) FROM (SELECT 1 ... LIMIT 10001) t`). Above the cap the
   API returns `"10000+"`; below it, the exact number, so small sellers see
   no change (37 orders still shows "37").
2. **`has_next` from one extra row.** Fetch `PAGE_SIZE + 1` rows; if the
   extra row exists there is a next page. No total is needed for that.

The same first-page request now reads **10,052** entries (10,001 + 51)
instead of 240,050, about 24 times less, and the cost stays the same however
many orders the seller has. The returned order IDs are identical.

## Trade-offs
- Users see "10,000+" and no exact last-page number. Most UIs (search
  engines, Gmail) do this; jumping to page 4,800 is not a real use case.
- The capped count is still up to 10,001 reads per request. Showing the
  count only on the first page, or caching it for a minute per filter,
  removes most of that.
- If an exact figure is required (reports, exports), keep a counter table
  updated by the write path or a CDC job, or use the planner's estimate
  (`EXPLAIN` row estimate / `pg_class.reltuples`) where approximate is fine.
- Deep `OFFSET` pages still walk past the skipped rows; keyset pagination
  (problem 004) fixes that separately.

## Run
```bash
python -m unittest -v test_solution.py
```
