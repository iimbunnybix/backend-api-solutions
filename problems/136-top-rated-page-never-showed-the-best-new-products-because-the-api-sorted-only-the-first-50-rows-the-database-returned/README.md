# 136 · "Top rated" page never showed the best new products, because the API sorted only the first 50 rows the database returned

## Problem
An electronics shop's "Top rated" tab shows the ten best-rated products of a category.
The headphones category has 500 products: 300 older models and 200 newer ones that
customers rate higher. For months the tab showed only old models. Product managers
noticed when a new pair of headphones rated 5.0 by hundreds of buyers never appeared,
while a 4.5 model from three years ago sat at the top. Merchandising had been buying ads
for the new range while the shop's own "best of" page hid it.

## Root cause
The endpoint ran `SELECT * FROM products WHERE category = ? LIMIT 50` **without an
ORDER BY**, then sorted those 50 rows by rating in Python and returned the first 10. SQL
makes no promise about the order of unordered rows; in practice a table scan returns the
oldest rows first, so the 50 rows were always the 50 oldest products. Sorting afterwards
only ranks that sample. In the reproduction every product shown has an id of 50 or less,
none of the true top ten appears, and the best rating shown is 4.5 while the catalog's best
is 5.0.

## Solution
- **Order in the query, limit after ordering**: `top_rated` asks for
  `ORDER BY rating DESC, product_id LIMIT 10 OFFSET ?`, so the database ranks every
  matching row before cutting the page.
- **Add a unique tie-breaker** (`product_id`). Ratings rounded to one decimal tie often;
  without a tie-breaker the database may order equal ratings differently on each query,
  and page 2 can repeat or skip products from page 1. The test walks all 50 pages and
  sees each of the 500 products exactly once.
- The result no longer depends on how rows happen to be stored (tested with a shuffled
  table).

## Trade-offs
- Sorting every row of a large category on each request is slow. Add an index on
  `(category, rating DESC, product_id)` so the database reads the first ten entries of
  the index instead of sorting; or precompute a ranking table refreshed every few minutes.
- `OFFSET` gets slower on deep pages; for infinite scrolling use keyset pagination
  (`WHERE (rating, product_id) < (?, ?)`), see problem 004.
- Raw average rating ranks a product with one 5-star review above one with 4.9 from a
  thousand buyers; a real "top rated" list should rank by a confidence-adjusted score
  (e.g. a Bayesian average), which belongs in the `ORDER BY` for the same reason.
- If the ranking must be computed in application code (for example, a score the database
  cannot calculate), fetch all candidates or use `heapq.nlargest` over a streamed cursor;
  never rank a prefix of unordered rows.

## Run
```bash
python -m unittest -v test_solution.py
```
