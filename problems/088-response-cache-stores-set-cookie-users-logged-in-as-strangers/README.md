# 088 · Users opened "My account" and found themselves logged in as a stranger

## Problem
To cut origin load before a marketing campaign, the team put a response cache
in the API gateway: every successful GET was stored for 60 seconds, keyed by
path. Within an hour, support received reports of customers seeing someone
else's name, address and order history on the account page, and some could
place orders as that other person. The gateway was rolled back and every
session was revoked, forcing all customers to log in again.

## Root cause
**The cache stored responses that were never meant to be shared.** The
`/account` response was personalised, said `Cache-Control: private`, and
carried a `Set-Cookie: session=...` header because the session was refreshed
on each visit. The gateway's only rule was "GET and status 200", so it stored
the first visitor's page together with their `Set-Cookie`. The next visitor
received both, and their browser replaced its own session cookie with the
stranger's. In the reproduction, Bob's request to `/account` returns
"Account page for alice" and Alice's session cookie.

Problem 019 is about a cache *key* missing the tenant; problem 049 is about
caching 5xx errors. Here the key is fine for public pages: the bug is storing
responses that are per-user by nature.

## Solution
`is_shareable(request, response)` runs before anything is stored. A response
is stored only if it is a 200 to a GET, has **no `Set-Cookie`**, has none of
`private`, `no-store` or `no-cache`, and, when the request carried a `Cookie`
or `Authorization` header, the origin explicitly marked it `public`. This
follows the HTTP caching rules for shared caches (RFC 9111). The public
`/catalog` page is still cached for logged-in users (1 origin call for two
visitors), while each user now gets their own `/account` page and cookie.

## Trade-offs
- **Lower hit rate.** Any endpoint that sets a cookie on every response (a
  sliding session, an A/B bucket cookie) becomes uncacheable. Move such cookies
  to separate endpoints or stop refreshing them on cacheable pages.
- **`no-cache` is treated as "do not store".** Strictly, it means "store but
  revalidate before reuse"; this gateway does not revalidate, so not storing is
  the safe reading.
- **Origins must label responses correctly.** A personalised page sent without
  cookies or `private` (e.g. user identified by a query token) would still be
  cached. Defence in depth: default to `private` in the application framework
  and opt pages into `public`.
- Stripping `Set-Cookie` and caching the body anyway is a common shortcut, but
  it still leaks the personalised body; only do it for responses known to be
  identical for all users.

## Run
```bash
python -m unittest -v test_solution.py
```
