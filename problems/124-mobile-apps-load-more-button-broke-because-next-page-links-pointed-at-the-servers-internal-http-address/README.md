# 124 · Mobile app's "load more" button broke because next-page links pointed at the server's internal HTTP address

## Problem
A shop's orders API returns 20 orders per page plus a `next` URL for the following page, and
the mobile app's "load more" button simply opens that URL. After the API was moved behind a
new load balancer that terminates TLS, the first page still loaded, but every customer with
more than 20 orders saw "Couldn't load more orders" when they scrolled down. Support could not
reproduce it on the office network for a day, because staff laptops could reach the private
address.

The `next` field now looked like `http://10.0.0.5:8080/v1/orders?limit=20&cursor=20`. In the
tests a customer has 45 orders: the original code returns the first 20 and then the app hits an
unreachable URL; the fix returns all 45 over 3 pages.

## Root cause
The handler built the link from the request it received: `request.scheme` and the `Host`
header. Behind a TLS-terminating proxy that request is a different hop: plain `http`, sent to
the app server's private address, with `Host` rewritten to `10.0.0.5:8080`. The code echoed
the internal hop back to the public client. Phones on mobile networks cannot reach a private
`10.x` address, and mobile platforms block plain-HTTP requests by default anyway.

## Solution
- Build links from a configured public base URL (`PUBLIC_BASE_URL`), taking only the path and
  query string from the request.
- Keep every other query parameter (filters such as `status=shipped`, `limit`) and replace,
  not duplicate, an existing `cursor`, so page 2 belongs to the same list as page 1.
- Ignore `X-Forwarded-Host` / `X-Forwarded-Proto` completely. Anyone can send those headers;
  trusting them would let a caller put an attacker's domain into links that caches or other
  clients might follow (see security-engineering-solutions problems 024 and 097).
- The last page has `next: null`, so clients know to stop.

## Trade-offs
- The base URL is one more setting per environment (staging, production, regional hosts); a
  wrong value breaks links everywhere at once, so check it in a deploy smoke test.
- An API served under several public hostnames needs a list of allowed hosts and a way to pick
  one; then using `X-Forwarded-Host` is acceptable only when the request came from a trusted
  proxy address and the value is in the allowlist.
- Returning a relative link (`/v1/orders?cursor=20`) or only the cursor avoids the question of
  the origin entirely, but clients must then know the base URL themselves.
- Most web frameworks have proxy-header middleware (for example `ProxyFix` in Werkzeug);
  enable it only with the exact number of trusted proxy hops.

## Run
```bash
python -m unittest -v test_solution.py
```
