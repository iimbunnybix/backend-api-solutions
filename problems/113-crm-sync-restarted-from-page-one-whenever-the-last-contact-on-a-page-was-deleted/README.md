# 113 · CRM sync restarted from page one whenever the last contact on a page was deleted

## Problem
A CRM exposes its contacts through a paginated API, and partners copy them
every night. For months one partner reported that the sync "sometimes takes
twice as long" and imported contacts it had already processed, which sent a
second welcome message to some people. Support could not reproduce it: it
happened only when somebody deleted a contact while the sync was running.

In the test replay, 1,000 contacts are read in pages of 100 and one contact is
deleted after page 9. The sync receives **1,899 contacts** instead of 1,000.
If deletions keep hitting page boundaries, the sync may never finish.

## Root cause
The cursor was the **id of the last row on the page**, and the next request had
to *find that row* to know where to continue. Once the row was deleted there
was no position to continue from, and the code's starting value of 0 meant
"first page". A lost position was treated as "no cursor", with status 200, so
the client had no way to notice.

## Solution
- `encode_cursor` stores the **sort position itself**, `(created_at,
  contact_id)`, not a reference to a row.
- `list_contacts` returns rows whose position is *greater than* the cursor:
  `WHERE (created_at, contact_id) > (?, ?)`. That comparison gives the right
  answer whether or not the original row still exists. The replay now reads all
  1,000 contacts exactly once, in order.
- `decode_cursor` raises `InvalidCursor` for anything malformed, so the API can
  answer 400. An unusable cursor must never silently mean "start again".

## Trade-offs
- The position must be built from columns that do not change. If the list is
  sorted by `updated_at`, editing a contact moves it, and it can be seen twice
  or missed; change feeds need a different design.
- The cursor exposes the values inside it (base64 is not encryption). Sign or
  encrypt it if the sort column is sensitive.
- Changing the sort order breaks cursors already handed out. Put a version in
  the cursor if clients keep them for days.
- Soft deletes would also keep the row findable, but only until the rows are
  purged, so they hide the bug instead of removing it.

## Run
```bash
python -m unittest -v test_solution.py
```
