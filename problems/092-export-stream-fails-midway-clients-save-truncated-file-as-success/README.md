# 092 · Finance imported half an order export as the full month because the failed download still ended with 200 OK

## Problem
A merchant dashboard offers "Export all orders" as a CSV. Exports can run to
millions of rows, so the API streams them: it reads rows from a database
cursor and writes each CSV line to the response as it goes, keeping memory
flat.

During a database failover, a long export lost its connection part-way. The
merchant's finance team downloaded the file, the browser reported success,
and the file opened normally; it simply stopped at an order in the middle of
the month. They imported it into their accounting system and booked about
60% of the month's revenue. Nobody noticed until the bank statement did not
match.

In the test, an export of **10,000** orders whose database connection drops
after row **6,000** is saved by the client as a complete file of exactly
6,000 rows, ending on a clean line (`6000,600000`).

## Root cause
With a streamed response, the status line and headers are sent before the
first row. When the generator raised `DatabaseConnectionLost` at row 6,001,
`200 OK` was already on the wire and could not be changed. The app server
stopped writing, and the reverse proxy, which re-frames the upstream
response for the client, ended the response normally.

Plain CSV has no way to say "this is the end". A file cut between two lines
is still a valid CSV, so neither the browser nor the client code had anything
to check. HTTP-level signals do not reliably help either: there is no
`Content-Length` for a streamed body, and an aborted chunked response is not
always surfaced as an error by proxies, browsers and download tools.

## Solution
Move the "did it succeed" signal into the body, where the server can still
write it after the status is sent (`solution.py`):

1. `export_ndjson` streams one JSON record per line:
   `{"type":"row","data":{...}}`.
2. If the query fails, it writes an in-band `{"type":"error", ...}` record
   with a generic message (no stack traces or hostnames) and the number of
   rows sent.
3. A successful export ends with `{"type":"end","row_count":N,"sha256":...}`,
   where the SHA-256 covers the exact bytes of every row line.
4. `verify_export` accepts the download only if it reaches the end record and
   the row count and checksum match what it received. A missing trailer, an
   error record, a cut-off line, a lost row or an altered row all raise
   `IncompleteExportError`, which the UI shows as "export failed, please
   retry" instead of saving a file.

`naive_export_csv` and `naive_save_download` keep the original behaviour.

## Trade-offs
- The format changes from CSV to NDJSON, so spreadsheet users need the client
  (or a small conversion step) to verify and convert the file. Keeping CSV
  with a final `# END rows=N sha256=...` comment line works too, but tools that
  open the CSV directly will show that line as data.
- The server has to compute the checksum while streaming; SHA-256 costs far
  less than the database read, but it is not free.
- In-band errors only help clients that read them. For exports that matter,
  an asynchronous job (write the file to object storage, mark it complete,
  then hand out a download link with a known size and checksum) gives
  `Content-Length`, resumable downloads and a clear failed state; it costs a
  second request and storage.
- HTTP trailers can carry a checksum after a chunked body, but browsers and
  many proxies drop them, so they are not a reliable completeness signal.

## Run
```bash
python -m unittest -v test_solution.py
```
