# 150 · Catalog kept selling at supplier prices from three days ago while every price refresh was failing

## Problem
An electronics web shop prices its products from a supplier's price API. To
keep product pages fast, the catalog service puts each price in a
stale-while-revalidate cache: a price is fresh for 5 minutes, and after that
the cache returns the old price immediately and refreshes it in the
background.

Over a long weekend the supplier's API started timing out. Every background
refresh failed, each failure wrote one log line that nobody was paged for,
and the cache went on serving the last good prices. No request failed and no
dashboard turned red. Meanwhile the supplier raised several prices, and the
shop kept selling those products below cost until purchasing noticed the
margin report on Tuesday.

In the tests, the supplier goes down and raises a graphics card from
**1049.00** to **1199.00**. Over **72** hourly requests (three days) the
naive cache serves 1049.00 every time, never raises, and the only trace is
**72** log lines.

## Root cause
Stale-while-revalidate trades freshness for speed on the assumption that the
refresh will succeed soon. The cache had no upper bound on staleness (what
HTTP calls `stale-if-error` or `max-stale`), so "soon" was never checked: a
value that expired three days ago was returned the same way as one that
expired a second ago. Failed refreshes were swallowed into a log line, and
callers got no age or "stale" flag, so nothing downstream could tell the
price was old.

## Solution
- `BoundedStaleCache` serves a stale value only for `MAX_STALE_SECONDS`
  (30 minutes) **after it expires**. Past that window `get` raises
  `StaleValueTooOld`, carrying the key and the refused value's age, so the
  page shows "price unavailable" or the checkout stops instead of using a
  three-day-old price. In the tests the refused value is **259200** seconds
  (72 hours) old.
- Every `ServedValue` carries `age_seconds` and `is_stale`, so the API can
  send an `Age` header and callers can decide for themselves (checkout may
  want a stricter limit than a listing page).
- Each failed refresh increments `failed_refreshes[key]`; a successful
  refresh resets it. Export this as a metric and alert on it, long before the
  staleness limit is reached.
- A stale `get` keeps scheduling refreshes, so once the supplier recovers the
  next refresh stores the new price and requests succeed again.
- `NaiveStaleWhileRevalidateCache` keeps the original behaviour for
  comparison. Problem 139 covers a related bug, a cache storing the error
  itself; this one is about a missing staleness limit.

## Trade-offs
- Failing loudly turns a supplier outage into visible errors after 30
  minutes. That is the point, but pick the window per use: a product
  description can be a day old, a price or an exchange rate should not.
- Past the limit this cache raises at once and leaves the retry to the
  background refresh. A request could instead try one synchronous fetch
  before raising; that recovers one refresh sooner but makes requests wait on
  a slow supplier.
- The cache is in process memory and the background worker is simulated by
  `run_background_refreshes`; a real service would use a shared cache, a
  scheduler or a task queue, and limit concurrent refreshes per key.
- Counting failures per key does not replace an alert on the supplier's
  health as a whole; with many keys, alert on the total as well.

## Run
```bash
python -m unittest -v test_solution.py
```
