# 121 · Half of the renewal reminders were never sent because the batch job paged with OFFSET while marking rows sent

## Problem
A subscription service sends "your plan renews in 7 days" emails from a nightly batch job.
The job reads pending reminders 100 at a time:

```sql
SELECT * FROM reminders WHERE status = 'pending' ORDER BY id LIMIT 100 OFFSET :offset
```

It sends each page, marks those rows `sent`, and adds 100 to the offset. The job finished
every night without errors, yet customers complained about renewals they were never warned
about, and support refunded the surprise charges. Re-running the job by hand "fixed" some of
them, which made the bug look random.

In the tests, 1,000 pending reminders go in and only **500** emails go out. The rows that are
skipped are whole pages: ids 101-200, 301-400, and so on.

## Root cause
`OFFSET` counts rows in the *current* result of the query, and the job changes that result
while it pages through it. After page 1 (ids 1-100) is marked `sent`, those rows no longer
match `status = 'pending'`. The pending set now starts at id 101, but the job asks for
`OFFSET 100`, which skips ids 101-200 and returns 201-300. Every loop jumps over one page, so
half the work is lost. A manual re-run picks up some of what was left, and skips half of that.

## Solution
Page by position in the table instead of by row count (keyset paging):

```sql
SELECT * FROM reminders WHERE status = 'pending' AND id > :last_id ORDER BY id LIMIT 100
```

`id > last_id` refers to a fixed point in the id order. Rows before it changing status does
not move it, so no pending row can be jumped over. All 1,000 reminders are sent exactly once,
using 11 queries (10 pages plus the empty one that ends the loop). Tests also cover gaps in
ids, rows that were already sent, a count that is not a multiple of the page size, and an
empty table.

## Trade-offs
- A row that fails to send stays `pending` and is not retried in the same run (the cursor has
  moved past it). It is picked up the next night; add a retry counter if that is too slow.
- Rows inserted during the run with an id below the cursor are left for the next run. With an
  auto-increment id new rows always land above the cursor, so they are still picked up.
- Keyset paging needs a unique, indexed sort key; `(status, id)` as a composite index keeps
  each page an index range scan.
- Alternative: always read `LIMIT 100` with no offset and rely on marking rows to shrink the
  set. That also works, but one row that keeps failing to send is returned forever and the
  job never ends. Claiming rows with `UPDATE ... RETURNING` or `SELECT ... FOR UPDATE SKIP
  LOCKED` is the usual choice when several workers share the job.

## Run
```bash
python -m unittest -v test_solution.py
```
