"""One NaN rating scrambled the "Top rated" product listing.

A product with no reviews got an average rating of 0/0, which the ratings
job stored as NaN. Every comparison with NaN is False, so Python's sort
(and many database sorts on floats) no longer gets a consistent ordering:
products after the NaN are left in whatever order they were in.

The fix validates ratings at the boundary (NaN and infinity become "no
rating") and sorts with an explicit key that puts unrated products last
and breaks ties by review count and then product id, so the order is total
and repeatable.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

MIN_RATING = 0.0
MAX_RATING = 5.0


@dataclass(frozen=True)
class Product:
    product_id: int
    name: str
    rating_sum: float
    review_count: int


def naive_average_rating(product: Product) -> float:
    """Original ratings job: numpy-style division, so 0/0 becomes NaN."""
    if product.review_count == 0:
        # WHY: this mirrors numpy / pandas, where 0.0 / 0 yields nan with a warning.
        return math.nan
    return product.rating_sum / product.review_count


def naive_top_rated(products: list[Product]) -> list[Product]:
    """Original endpoint: sort by the float rating, highest first."""
    return sorted(products, key=naive_average_rating, reverse=True)


def clean_rating(raw_rating: float | None) -> float | None:
    """Return a usable rating, or None for missing / invalid values."""
    if raw_rating is None:
        return None
    # WHY: NaN and infinity cannot be compared consistently; treat as unknown.
    if math.isnan(raw_rating) or math.isinf(raw_rating):
        return None
    if raw_rating < MIN_RATING or raw_rating > MAX_RATING:
        return None
    return raw_rating


def average_rating(product: Product) -> float | None:
    """Average star rating, or None when the product has no reviews."""
    if product.review_count <= 0:
        return None
    return clean_rating(product.rating_sum / product.review_count)


def top_rated_sort_key(product: Product) -> tuple[int, float, int, int]:
    """Sort key giving a total order: rated first, then rating, reviews, id."""
    rating = average_rating(product)
    if rating is None:
        has_no_rating = 1
        rating_for_order = 0.0
    else:
        has_no_rating = 0
        rating_for_order = rating
    # WHY: negate so a plain ascending sort puts the highest values first;
    # product_id is unique, so the order never depends on input order.
    return (has_no_rating, -rating_for_order, -product.review_count, product.product_id)


def top_rated(products: list[Product]) -> list[Product]:
    """Fixed endpoint: deterministic "Top rated" order, unrated products last."""
    return sorted(products, key=top_rated_sort_key)


def is_sorted_by_rating(products: list[Product]) -> bool:
    """True if every rated product appears in non-increasing rating order."""
    previous_rating = math.inf
    for product in products:
        rating = average_rating(product)
        if rating is None:
            continue
        if rating > previous_rating:
            return False
        previous_rating = rating
    return True
