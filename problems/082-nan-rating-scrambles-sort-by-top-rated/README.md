# 082 · "Top rated" listing shows 1-star products above 4.9-star ones after a new product is added

## Problem
A marketplace's `GET /categories/{id}/products?sort=top_rated` endpoint
sorts products by average star rating in the API service. One morning the
"Headphones" category's top-rated page opened with a 3.0-star product,
followed by a 1.0-star one, and the 4.9-star bestseller sat in fourth
place. Sellers complained, and conversion on that category dropped for the
day. Every other category looked fine. Re-indexing changed nothing.

## Root cause
The nightly ratings job divided `rating_sum / review_count` with numpy. For
a newly listed product with no reviews, that gives `0/0 = NaN`, and the job
stored the NaN. Every comparison involving NaN (`<`, `>`, `==`) is `False`,
so a comparison sort no longer sees a consistent ordering. Python's sort
does not raise. It leaves elements in a partly sorted, input-dependent
order. In the reproduction, ratings `[3.0, 1.0, NaN, 4.9, 2.0, 4.5]` come
back as `[3.0, 1.0, NaN, 4.9, 4.5, 2.0]`. Remove the NaN product, and the
same code sorts correctly.

## Solution
- `clean_rating` treats NaN, ±infinity and values outside 0-5 as "no
  rating" (`None`). Bad values are rejected at the boundary instead of
  reaching the comparison.
- `top_rated_sort_key` returns
  `(has_no_rating, -rating, -review_count, product_id)`. Every part is a
  well-ordered value, and `product_id` is unique, so the order is **total**.
  Unrated products go last. Ties go to the product with more reviews. The
  result is identical whatever order the database returned rows in.

Fixed output for the same page: `[4.9, 4.5, 3.0, 2.0, 1.0, unrated]`.

## Trade-offs
- Sorting in the database avoids the problem only if NULL is used instead of
  NaN. PostgreSQL treats `NaN` as larger than every number, so a
  `DESC` sort puts NaN products *first*. Store NULL and use
  `ORDER BY rating DESC NULLS LAST, review_count DESC, id`.
- Raw averages favour a product with a single 5-star review. A Bayesian
  average (blend in the category mean, weighted by review count) or a Wilson
  lower bound gives a fairer ranking. That changes the ranking itself and is
  a separate decision.
- Validating at write time (reject NaN in the ratings job) is better still.
  The read-side check protects against data that is already stored.

## Run
```bash
python -m unittest -v test_solution.py
```
