# 128 · Category pages showed no products for everyone but the first visitor because the cache stored a generator

## Problem
A furniture shop's catalogue API serves `GET /categories/{name}/products`, returning a
`total` and the list of products. To cut memory use on large categories, a developer changed
the repository function to **yield** rows one at a time instead of building a list. Unit
tests of the repository still passed, because they called `list()` on the result.

Right after the deploy the mobile app showed "3 products" above an empty lamps page, and a
minute later "0 products" for every visitor. Every category looked empty until the cache
expired, then broke again on the next request. Sales from category pages stopped for the
hour it took to roll back.

## Root cause
A Python generator is a **single-use iterator**: once it has been read to the end, iterating
it again yields nothing, and it raises no error.

Two pieces of code read the same generator:

1. The handler counted the rows for `total` by iterating them, and then serialised the same
   object. The count used up the rows, so the first visitor got `{"total": 3, "items": []}`.
2. The cache stored the object the repository returned, the generator itself. Every later
   request got the already exhausted generator: `{"total": 0, "items": []}`.

Both are reproduced in the tests. Lists hide this mistake, which is why the code worked for
years before the repository changed.

## Solution
- **Materialise at the boundary.** `materialize()` reads the rows once into a tuple before the
  result is cached or used twice. A tuple can be iterated any number of times and has a
  `len()`, so the handler no longer counts by iterating.
- **A tuple, not a list**, so one request cannot append to or reorder the rows that other
  requests read from the cache.
- **The cache refuses one-shot iterators.** `ResultCache.put` raises `TypeError` when given an
  object for which `iter(x) is x` (true for generators, file objects and database cursors),
  so the same mistake fails in the first test instead of silently in production.

## Trade-offs
- Materialising gives up the memory saving that streaming was meant to bring. That is fine for
  a page of results; for exports of millions of rows, stream them straight to the response
  and do not cache or count them by iterating (get the count with a separate `COUNT(*)`).
- The `iter(x) is x` check catches iterators, not every unsafe object: a custom class that
  returns a fresh but empty iterator each time would pass.
- Type hints help reviewers: a function that returns `Iterator[Row]` instead of `list[Row]`
  tells callers it can be read once. A type checker does not catch the double read on its own.
- `itertools.tee` can split one iterator into several, but it keeps all the rows in memory
  anyway, so a tuple is simpler.

## Run
```bash
python -m unittest -v test_solution.py
```
