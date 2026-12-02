# 087 · Sold-out product pages hammered the database while in-stock pages were served from cache

## Problem
A shop's product API caches each item's stock count, review list and
description in Redis for 60 seconds. During a flash sale, half of the
catalogue sold out and database CPU jumped from 30% to 95%, even though
traffic was flat and the cache hit rate for in-stock items stayed near 100%.
Query logs showed the same `SELECT stock FROM inventory WHERE sku = ?` for
sold-out SKUs on every single page view. New products with no reviews yet and
draft items with an empty description behaved the same way.

## Root cause
**The cache lookup used truthiness to decide "hit or miss".** The code was:

```python
cached = cache.get(key)
if cached:
    return cached
```

A stock count of `0`, an empty list `[]`, an empty string `""` and `False`
are all falsy in Python. They were written to the cache correctly, but the
next read treated them as a miss and went back to the database. In the
reproduction, 100 views of a sold-out item cause 100 database queries, while
100 views of an in-stock item cause 1.

This is different from problem 016 (negative caching): there, a key that does
not exist in the database was never cached at all. Here the value *is* in the
cache; the read path just cannot see it.

## Solution
`cached_get` asks the cache for a dedicated sentinel default (`MISSING =
object()`) and checks identity: `if cached is not MISSING`. Only a truly absent
key triggers a load, so a cached `0`, `""`, `[]`, `False` or even `None` is a
hit. The sentinel is a fresh object rather than `None` so that a loader may
return `None` (row not found) and have that cached as well. With the fix, 100
views of any of those values cause exactly 1 database query.

## Trade-offs
- **The cache client must support a default or an "exists" check.** Most do
  (`dict.get(key, default)`, Redis returns `None` for absent keys while the
  stored value is a serialised `b"0"`). If the client returns `None` both for
  "absent" and "stored None", wrap stored values (e.g. store `{"v": value}`) so
  absence is unambiguous.
- **Caching falsy values means caching "sold out" too.** When stock is
  restocked, the 0 stays for the TTL unless writes invalidate the key; keep
  TTLs short or invalidate on write (see problem 011).
- Linters cannot find this bug reliably; a code-review rule of "compare cache
  results with `is None` / a sentinel, never with `if value:`" catches it.

## Run
```bash
python -m unittest -v test_solution.py
```
