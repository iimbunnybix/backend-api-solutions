# 104 · A customer downloaded their invoice and got another company's PDF

## Problem
A billing portal lets business customers upload purchase orders and
invoices, then download them later from their document list. Files go to an
object storage bucket and a database row records the owner and the storage
key. One morning a customer reported that clicking their own `invoice.pdf`
opened another company's invoice, with that company's bank details and
prices. The investigation found dozens of documents whose content had been
replaced, all with common names such as `invoice.pdf`, `PO.pdf` and
`scan.pdf`. It was both a data leak (reportable under GDPR) and data loss:
the overwritten originals were gone because bucket versioning was off.

## Root cause
The upload handler stored each file at `uploads/<original file name>`.
Object stores such as S3 and GCS overwrite an existing key by default, so the
second customer to upload `invoice.pdf` replaced the first customer's file.
The first customer's database row still pointed at `uploads/invoice.pdf`, so
the download handler's ownership check passed (the row really was theirs)
and it served whatever bytes were now at that key. The authorization check
was correct; the storage key was not unique.

## Solution
`DocumentService.upload` in `solution.py`:

1. **Generates the storage key on the server**:
   `tenants/<owner>/<128-bit random id>` from `secrets`. No two uploads share
   a key, even from the same customer with the same file name.
2. **Keeps the original file name only as metadata** in the database row, for
   the download's file name. It never reaches the key, so `../` or odd
   characters cannot affect the path either.
3. **Writes create-only** (`If-None-Match: *` on S3 and GCS conditional
   writes). If a key ever did collide, because of an id-generation bug or a
   retried request, the write fails loudly instead of replacing someone's
   file. A test forces the same id twice and checks the first file survives.

The tests replay the incident: with the original handler, Acme passes the
ownership check and receives Globex's invoice; with the fix both customers
get their own file.

## Trade-offs
- Two uploads of the same name by the same customer are now two documents.
  If "replace my file" is a feature, make it explicit (a new version of an
  existing document id), not a side effect of the name.
- Random keys make the bucket hard to browse by hand; tooling must go
  through the database. The owner prefix keeps per-tenant deletion, lifecycle
  rules and access policies simple.
- Turn on bucket versioning as a safety net anyway: it would have made the
  overwritten originals recoverable.
- Content-addressed keys (a hash of the bytes) also avoid collisions and
  deduplicate, but they reveal whether a given file already exists and need
  reference counting before deletion.

## Run
```bash
python -m unittest -v test_solution.py
```
