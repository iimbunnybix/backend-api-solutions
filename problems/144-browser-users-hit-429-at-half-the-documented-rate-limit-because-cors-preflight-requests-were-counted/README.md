# 144 · The web dashboard hit "network error" after 50 calls a minute although the API allowed 100, because CORS preflight requests were counted against the rate limit

## Problem
An order-management API documents a limit of **100 requests per minute per
client** and is used by a partner-facing React dashboard on another origin
(`dashboard.shop.example`). Server-to-server integrations never had a
problem. The dashboard, which opens one order-detail URL per table row,
started showing "Network error, please retry" for the last rows of busy
pages, and the API team could not reproduce it with `curl`: their own
counts showed the dashboard sending far fewer than 100 calls a minute.

In the tests the dashboard fetches 80 different `/orders/{id}` URLs over 40
seconds. Only **50** succeed; the other **30** reach the app as CORS errors,
and the app never sees a 429.

## Root cause
Three things combined:
1. The dashboard sends `Authorization: Bearer ...` cross-origin, so the
   browser must send an `OPTIONS` **preflight** first. The preflight result
   is cached per URL and method, so every new order URL costs a preflight
   plus the real call.
2. The rate limiter ran before routing and counted every request,
   preflights included. Preflights carry no credentials, so it keyed by
   client IP. 80 calls became 160 counted requests, and the window was full
   after 50 calls.
3. The 429 had no `Access-Control-Allow-Origin`. When a preflight (or a
   call) fails CORS, the browser hides the response from JavaScript and
   reports a network error, so the app could not read the status or
   `Retry-After` and back off.

The API also sent no `Access-Control-Max-Age`, so browsers kept preflight
results for the Fetch standard's default of 5 seconds: a widget polling
`/status` every 10 seconds sent a preflight before every poll.

## Solution
- `is_preflight` recognises a preflight (`OPTIONS` with `Origin` and
  `Access-Control-Request-Method`) and `fixed_api` answers it **without
  counting it**. A plain `OPTIONS` without those headers is still counted.
- Preflight responses carry `Access-Control-Max-Age: 7200`, the most
  Chromium honours (Firefox allows up to a day), so repeated calls to the
  same URL need one preflight: the polling widget sends 1 instead of 6.
- 429 responses include the CORS headers and
  `Access-Control-Expose-Headers: Retry-After`, so the app sees a real 429
  and can wait the right time.
- With the fix all 80 dashboard calls succeed, and the real limit still
  applies: of 110 calls, exactly 100 succeed and the rest get a readable 429.

## Trade-offs
- Free preflights could be abused to flood the API cheaply. Answer them at
  the edge (CDN or gateway) from static configuration, or give them their
  own much higher limit, rather than sending them through the application.
- Preflight caching is per URL, so a long `Max-Age` helps repeated calls
  but not an app that touches many distinct URLs; avoiding the preflight
  entirely (same-origin API behind the dashboard's domain, or a
  backend-for-frontend) removes the cost.
- Keying a browser client's limit by IP still lumps together users behind
  one NAT; keying real calls by API key or user, after authentication, is
  fairer.

## Run
```bash
python -m unittest -v test_solution.py
```
