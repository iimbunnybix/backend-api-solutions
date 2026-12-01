# 085 · Checkout timed out with "could not get a database connection" whenever a few customers downloaded their order history on their phones

## Problem
A shop API lets customers download their full order history as CSV. The
endpoint streams the file so that memory stays flat even for 20,000-row
exports. Each API pod has a database pool of 10 connections. After the mobile
app added an "Export orders" button, checkout began failing in bursts with
`timeout waiting for a connection from the pool`. Database CPU was low,
there were no slow queries, and no connections leaked: every burst ended on
its own a few minutes later. The bursts matched customers on slow mobile
networks downloading large exports.

## Root cause
The export was a generator that checked out a pooled connection, opened a
cursor and yielded rows straight from it (`naive_export_orders_csv`). The
web server only asks the generator for the next line after the previous one
has been sent, so the generator, and the connection it holds, waits for the
**client's download speed**. A query that takes milliseconds kept its
connection checked out for the minutes a phone needed to download the file.
Ten slow downloads on one pod held all 10 connections, and every other
request on that pod waited for the pool until it timed out.

This is not a leak (every connection does come back when the download ends)
and not a slow query. The connection's lifetime was simply tied to how fast
a stranger's network was.

In the reproduction (pool of 10, 10 slow clients exporting 20,000 rows, one
line per client per tick of a fake clock) the exports hold **10 of 10**
connections between reads, and **200 of 200** checkout requests find the
pool empty.

## Solution
`export_orders_csv` reads the table in bounded keyset pages
(`WHERE order_id > :last_sent_id ORDER BY order_id LIMIT 500`):
- `fetch_chunk` checks out a connection, fetches one page and releases the
  connection in a `finally` block, **before** any row reaches the client;
- the generator then yields that page's rows while holding no connection;
- keyset paging (not `OFFSET`) continues exactly after the last row sent, so
  rows inserted or deleted during a long download neither shift nor
  duplicate the rest of the file;
- `chunk_size` is validated when the export is created, not on first read.

In the same simulation the exports hold **0** connections while clients
read, and **0 of 200** checkouts fail. A 20,000-row export makes **41** short
checkouts (40 full pages and a final empty one) instead of one long one. The
CSV bytes are identical to the original export.

## Trade-offs
- The export is no longer one consistent snapshot: a row changed between two
  pages shows its new value. If the file must be a point-in-time snapshot,
  write it to a temporary file (or object storage) inside one short
  transaction at server speed, then stream that file to the client.
- Each page is a separate query, so keyset paging needs an index on the
  sort key (`order_id` here) and a unique sort key. With a non-unique key
  (e.g. `created_at`), page on `(created_at, id)`.
- Under heavy load a page fetch can itself wait for the pool. That wait is
  bounded by query time, not by the client's network.
- Spooling the whole file first (a buffer or temp file) also frees the
  connection early, but costs memory or disk per export and delays the
  first byte.
- Limiting concurrent exports per pod (a semaphore) or moving exports to a
  background job with a download link are complementary safeguards.

## Run
```bash
python -m unittest -v test_solution.py
```
