# 139 · Exchange-rate endpoint failed for a full minute after one upstream timeout, because the cache stored the error like a result

## Problem
A cross-border checkout calls an internal `/rates/USD-INR` endpoint for every cart
total. The endpoint fronts a paid rate provider and caches each answer for 60 seconds so
thousands of carts share one upstream call. One afternoon the provider timed out a single
time. For the next minute every cart in the affected currency pair showed "prices
unavailable" and checkouts in that pair dropped to zero, while the provider's own status
page (and a manual `curl`) showed it healthy again after about a second. The same
one-minute outage repeated every time the provider blipped.

## Root cause
The cache stored *the outcome of the loader*, whatever it was. When the loader raised
`UpstreamError`, the exception went into the cache with the same 60-second TTL as a
real rate, and every request in that window re-raised it without asking the provider
again. In the test, one failure at second 0 causes 60 failed requests out of 60, from a
single upstream call.

## Solution
`ResilientCache` treats failures as something to remember briefly, not as data:
- **Results** are cached for 60 s as before.
- **Errors** are remembered for only 2 s (`ERROR_BACKOFF_SECONDS`). That still protects a
  struggling provider from a retry stampede (10 seconds of outage cost 5 upstream calls
  in the test instead of one per request) but lets a recovered provider be used almost
  at once: the same single timeout now causes 2 failed requests instead of 60.
- **Stale fallback**: if a good value up to 10 minutes old exists, it is served during the
  outage instead of an error. In the test, a 10-second provider outage causes 0 failed
  requests.

## Trade-offs
- Serving a stale rate is a business decision. For display prices a rate a few minutes
  old is fine; for the final charge you may need a fresh quote, or a quote ID the provider
  honours. Keep `MAX_STALE_SECONDS` short and log/alert whenever stale values are served.
- Negative caching is still useful for answers that are *true* (a currency pair that does
  not exist); that is a result, not a failure, and can use the normal TTL.
- This example is single-threaded. A real cache also needs request coalescing, so that
  concurrent misses share one load; the same rule applies there: share the failure with the
  callers already waiting, but do not keep it for later callers.
- Libraries such as HTTP caches implement the same idea as `stale-if-error`
  (RFC 5861).

## Run
```bash
python -m unittest -v test_solution.py
```
