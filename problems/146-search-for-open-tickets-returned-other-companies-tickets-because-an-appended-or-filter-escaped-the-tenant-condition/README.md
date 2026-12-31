# 146 · Agents searching for "open or pending" tickets saw other companies' tickets, because an appended OR filter escaped the tenant condition

## Problem
A multi-tenant helpdesk stores every customer company's tickets in one
`tickets` table and isolates them with `tenant_id = ?` in every query. A
release added multi-select status filters to the search page. A week later
an Acme support agent reported a ticket called "Payroll export wrong" that
nobody at Acme had written: it belonged to Globex. Every query used bind
parameters and the code review had checked for SQL injection, so the team
first suspected the cache.

In the tests Acme has 3 tickets and Globex 4 (two pending). Acme searching
for `open` + `pending` gets **4** rows: its own 2 plus **Globex's 2 pending
tickets**. Searching for a single status returns only Acme's tickets, which
is why the bug survived testing.

## Root cause
The query builder appended fragments to a string:

```sql
WHERE tenant_id = ? AND status = ? OR status = ?
```

SQL gives `AND` higher precedence than `OR`, so the database reads this as
`(tenant_id = ? AND status = ?) OR status = ?`. The second status condition
stands alone and matches every tenant's pending tickets. Bind parameters stop
injection, but they do nothing about the structure the developer wrote.

## Solution
- `fixed_build_query` collects **whole conditions** in a list, wraps each
  one in parentheses and joins them with `AND`. Whatever a condition
  contains, the tenant condition applies to the full result.
- Several statuses become one `status IN (?, ?)` condition, and unknown
  status values are rejected.
- `check_rows_belong_to_tenant` refuses to return any row whose `tenant_id`
  differs from the caller's. It turns a future query bug into a loud error
  instead of a data leak (the tests run the old builder through it and get
  `CrossTenantRowError`).

## Trade-offs
- The row check only covers queries that select `tenant_id`; aggregates
  (counts, sums) can still leak across tenants without it. Database-level
  isolation (PostgreSQL row-level security, or a schema per tenant) enforces
  the boundary for every query, at the cost of more setup.
- A query builder or ORM that builds an expression tree (for example
  SQLAlchemy's `and_` / `or_`) avoids precedence mistakes, but raw-SQL
  escape hatches need the same discipline.
- Linting for `OR` in hand-built SQL catches some cases but gives false
  alarms; a test that searches as one tenant with several filters and
  asserts no foreign rows is cheaper and catches this exact bug.

## Run
```bash
python -m unittest -v test_solution.py
```
