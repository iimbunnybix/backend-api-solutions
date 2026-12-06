# 096 · The helpdesk "Unassigned" queue always showed zero tickets while new tickets breached their SLA unnoticed

## Problem
A fintech's support team triages new tickets from an "Unassigned" queue in
its helpdesk. The web app calls `GET /tickets?assignee=none` to fill that
queue and `GET /tickets?assignee_not=<me>` for the "Everyone else's tickets"
view. After the ticket API was rewritten, the Unassigned queue showed
"No tickets — nice work!" every day. Leads assumed the new auto-assignment
was working. A week later a compliance review found tickets about blocked
cards and account closures that had sat untouched for days, past their
24-hour response SLA. They had never been assigned to anyone, so no view
anyone looked at listed them: "Everyone else's tickets" left them out too.

## Root cause
**The API compared a nullable column with `=` and `!=`.** It turned
`assignee=none` into Python `None` and ran `WHERE assignee = ?`, which the
driver sends as `assignee = NULL`. In SQL, any comparison with NULL is
UNKNOWN, not TRUE, and `WHERE` keeps only TRUE rows, so the query returns no
rows at all — even though most tickets were unassigned.

The negative filter had the mirror-image bug: `WHERE assignee != 'priya'` is
UNKNOWN for unassigned rows, so "not assigned to Priya" quietly meant
"assigned to someone other than Priya". With the six tickets in the tests
(three unassigned), the original filters return:

| Request | Expected ids | Original query returned |
|---|---|---|
| `assignee=none` | 2, 4, 6 | nothing |
| `assignee_not=priya` | 2, 3, 4, 6 | 3 |
| `assignee_not=none` | 1, 3, 5 | nothing |

No error is raised anywhere: the SQL is valid, it just means something else.

## Solution
`solution.py` keeps `naive_assignee_condition` / `naive_not_assignee_condition`
and adds fixed builders that handle NULL explicitly:

- `assignee=none` → `assignee IS NULL`; `assignee_not=none` →
  `assignee IS NOT NULL`.
- `assignee=priya` → `assignee = ?` (unchanged).
- `assignee_not=priya` → `(assignee != ? OR assignee IS NULL)`, so
  unassigned tickets count as "not Priya's".

The key test checks that, for every value, a filter and its negation together
return every ticket exactly once. That property is what NULL comparisons
break, and it catches the bug for any new nullable filter. User values are
still bound as parameters, never pasted into the SQL.

## Trade-offs
- SQLite (`IS` / `IS NOT`), PostgreSQL and SQL Server 2022+
  (`IS [NOT] DISTINCT FROM`) and MySQL (`<=>`) have null-safe comparison
  operators that make this one expression. The explicit branches are more
  verbose but read the same on every database, and make "none" a deliberate
  API value rather than an accident of binding `None`.
- `OR assignee IS NULL` can stop some databases from using an index on
  `assignee` for the negative filter. A partial index on unassigned tickets,
  or a non-NULL sentinel such as an `unassigned` team, avoids that, at the
  cost of a sentinel every query must know about.
- An ORM usually translates `filter(assignee=None)` into `IS NULL`, but not
  always for `!=` / `exclude()` or for raw query builders. Test each nullable
  filter with NULL rows present.
- This fixes the query; the incident also showed the need for an alert on
  ticket age, so an empty-looking queue cannot hide breached SLAs again.

## Run
```bash
python -m unittest -v test_solution.py
```
