# 112 · Admin export listed some orders twice and skipped others, because pages were sorted by date alone

## Problem
A marketplace's back-office API lists orders for finance with
`GET /admin/orders?page=N`, newest day first, 50 per page. The nightly
reconciliation job walks every page and compares the totals with the
payment provider's settlement file.

Reconciliation started failing a few nights a week: the exported row count
was always right, yet some order ids appeared twice and others were missing,
so revenue was double-counted for some sellers and payouts were held for
others. Re-running the job "fixed" it, with a different set of wrong orders.

In the simulation (3,000 orders over 10 days, 300 per day, pages of 50, seed
7) one full export returns all **3,000 rows**, but **201 orders appear twice
and 201 orders never appear**.

## Root cause
The query was `ORDER BY order_date DESC LIMIT 50 OFFSET n`, and 300 orders
share each date. SQL only guarantees the order you ask for: **rows that tie on
every sort key may come back in any order, and that order can differ between
two runs of the same query.** Here it differs because PostgreSQL's
`synchronize_seqscans` lets a new sequential scan start in the middle of the
table to share I/O with a scan already running; parallel workers, a new query
plan, or `VACUUM` moving rows have the same effect.

Every page is a separate query, so when a page boundary falls inside one
day's ties, page 2 can re-read rows that page 1 already returned, and the
rows it should have returned land on no page. With small test data one scan
start was always used, so the tests never saw it.

## Solution
Make the sort order **total** by adding the primary key as the last sort
column: `ORDER BY order_date DESC, order_id DESC` (`fixed_sort_key`). No two
rows can tie any more, so every query sorts the same rows into the same
positions whatever order the scan reads them in, and the export returns each
of the 3,000 orders exactly once for every scan start tested.

## Trade-offs
- The tie-breaker fixes ordering, not concurrency: with `OFFSET`, an order
  inserted or deleted between page requests still shifts every later page.
  Keyset pagination (`WHERE (order_date, order_id) < (:last_date, :last_id)`)
  fixes both and stays fast on deep pages; the unique tie-breaker is a
  prerequisite for it too.
- An index on `(order_date DESC, order_id DESC)` is needed to keep the
  query from sorting the whole table on every page.
- Any unique, immutable column works as the tie-breaker; a mutable one (such
  as `updated_at`) brings the same problem back.

## Run
```bash
python -m unittest -v test_solution.py
```
