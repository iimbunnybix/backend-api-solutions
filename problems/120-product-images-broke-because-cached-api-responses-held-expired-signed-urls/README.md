# 120 · Product images broke because cached API responses held expired signed URLs

## Problem
A shop keeps product photos in a private storage bucket. The product API does not return
plain image links; it returns **signed URLs** that are valid for 15 minutes, so the photos
cannot be scraped in bulk or linked from other sites.

During a sale the product endpoint overloaded the database, so the team cached each product
response for one hour. Database load dropped, but support soon received screenshots of
product pages full of broken-image icons. It was hard to reproduce: right after a deploy
everything worked, and the same product looked fine for some people and broken for others.

In the tests one product is requested every minute for an hour. The images load for the
first 15 minutes and fail with `403` for the remaining **45 of 60 minutes**, because every
request in that hour gets the same cached response.

## Root cause
The cache stored the finished response, and the response contained something with its own,
shorter lifetime: a signature that expires 15 minutes after it was made. A cache entry is only
correct as long as everything in it is still valid, so the real limit was 15 minutes, not
one hour. Nothing connected the two numbers, and they were set by different teams.

It looked random because whether a page broke depended on how long ago the cache entry had
been filled.

## Solution
- Cache only the data that does not expire: the list of image **paths** from the database.
- Sign the URLs for **each** response. Signing is a local HMAC over the path and expiry time,
  far cheaper than the database query that the cache is there to avoid. The database is
  still read once per hour (a test checks this).
- Tell clients how long they may reuse the response with
  `Cache-Control: private, max-age=840`: the URL lifetime minus a 60-second margin, so a URL
  taken from a response at the end of that time still works (a test checks this too).

## Trade-offs
- Every response now has different URLs, so a CDN or the browser cannot reuse a downloaded
  image across responses by URL. A common middle ground is to round the expiry to a time
  bucket (for example, all URLs signed in the same 5 minutes expire together) and make
  `max-age` the time left in that bucket.
- Caching the response for at most `URL lifetime - margin` would also be correct, but it
  would bring back most of the database load the cache was added to remove.
- Longer-lived URLs (for example 24 hours) would hide the bug, but a leaked link would then
  work for a day, which defeats the point of signing.
- The same mistake happens with anything time-limited inside a cached response: CSRF tokens,
  one-time download links, short-lived access tokens, or "expires in 5 minutes" offers.

## Run
```bash
python -m unittest -v test_solution.py
```
