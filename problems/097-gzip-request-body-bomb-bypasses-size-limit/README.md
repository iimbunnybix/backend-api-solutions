# 097 · Analytics ingest workers were OOM-killed by 1 MiB gzip uploads even though the 1 MiB body limit was in place

## Problem
An analytics ingest API receives batches of client events at
`POST /v1/events`. Mobile SDKs send them gzipped (`Content-Encoding: gzip`)
to save bandwidth. Workers run with a 512 MiB memory limit, and after an
earlier incident (problem 018) every request body was capped at 1 MiB.

One night a single client started posting requests of about one megabyte.
Each one passed the limit, yet every worker that picked one up grew past
512 MiB in under a second and was OOM-killed, taking every other in-flight
request with it. The pool restarted in a loop for 25 minutes, and the
events SDKs gave up on during that window were lost. The requests were
gzip bombs: tiny compressed files that expand to gigabytes.

## Root cause
**The limit counted compressed bytes, but the handler held decompressed
bytes.** The reader capped what came over the wire, then called
`gzip.decompress(raw_body)`, which builds the whole decoded body in memory
before anyone looks at its size. Deflate compresses long runs of the same
byte by about 1000:1, so the wire limit says almost nothing about memory:

| Payload (all zeros) | Size on the wire | Original reader |
|---|---|---|
| 64 MiB | 65,250 bytes | returns a 64 MiB body; Python's peak allocation was 148 MB (3.13) |
| 1 GiB | 1,043,656 bytes (under the 1 MiB limit) | tries to return a 1 GiB body |

This is different from problem 018: there the client sent a huge
*un-encoded* body and the fix was to stop reading the socket at 1 MiB. That
fix is still in place here and still works; gzip moves the expansion to
*after* the check, so it needs a second limit on the decoded size.

## Solution
`read_body()` checks the encoding first and limits both sizes:

1. **Only known encodings.** `identity` (or no header) and `gzip` are
   accepted; anything else, including stacked values like `gzip, gzip`, is
   **415 Unsupported Media Type**, so nobody can nest bombs or send formats
   we never budgeted for.
2. **Wire limit, as before.** The raw body is read in 64 KiB chunks and
   rejected with **413** once it passes 1 MiB.
3. **Decompressed limit, while decompressing.** Each chunk goes through
   `zlib.decompressobj(16 + MAX_WBITS)` with `max_length` set to "room left
   plus one byte". zlib stops at that size and keeps the unused input in
   `unconsumed_tail`, so the reader never holds more than the limit plus a
   chunk. One byte over the limit is enough to answer **413**.
4. **Broken data is a 400.** Corrupt gzip, a truncated stream (no end
   marker) or extra bytes after the gzip trailer are rejected instead of
   being half-decoded or ignored.

With the fix, the 1 GiB bomb is rejected after reading only its first
64 KiB chunk, and the peak allocation while doing so was about 2.2 MB
(`tracemalloc`, Python 3.13). Normal gzipped JSON, and a body exactly at the
limit, are decoded unchanged.

## Trade-offs
- The decoded limit must fit the largest legitimate batch. Too low, and
  real clients with highly compressible data get 413; raising it raises the
  worst-case memory per request one for one.
- `x-gzip` and `deflate` are refused here. Supporting them is the same
  loop with different `wbits`; Brotli and zstd need extra libraries.
- Multi-member gzip files (several gzip streams joined together) are valid
  per RFC 1952 but rejected; few HTTP clients produce them.
- Many frameworks and proxies decompress request bodies for you. Check
  where the limit is applied: nginx's `client_max_body_size` counts
  compressed bytes, so an app-level decoded limit is still needed.
- Decompression costs CPU even when rejected quickly; a rate limit per
  client stops someone sending many small bombs.

## Run
```bash
python -m unittest -v test_solution.py
```
