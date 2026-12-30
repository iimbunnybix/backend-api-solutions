# 143 · Shoppers with big carts were sent back to the address step, or reached payment with an empty cart, because the session cookie outgrew 4096 bytes

## Problem
A fashion shop's checkout is a three-step wizard: cart, delivery address,
delivery option, then payment. To keep the web tier stateless, the wizard
stored its whole state as signed JSON in a `checkout` cookie, and every
step read the cookie, added its data and sent it back with `Set-Cookie`.

During a "fill a bag" promotion, support got a wave of complaints from the
best customers: after choosing next-day delivery they landed on the address
step again, or reached payment and found their bag empty. Nothing was logged
on the server, every request returned 200, and the bug never happened for
the developers, who tested with two or three items.

In the tests (each cart line is SKU, name, size, colour, quantity and
price), a 24-item cart works. A **25-item** cart's cookie is 3,953 bytes
after the cart step, 4,077 after the address step and **4,109** after the
delivery step, so the shopper is bounced back to "address". A **40-item**
cart is 6,273 bytes at the first step, so the cart is never stored and the
shopper reaches payment with no items.

## Root cause
Browsers only guarantee 4096 bytes for a cookie's name plus value (RFC 6265,
section 6.1, sets that as the minimum a browser must support, and major
browsers use it as the maximum). A larger `Set-Cookie` is **ignored without
any error**, and the browser keeps sending the cookie it already had. The
server therefore never sees a failure: it just reads the previous step's
state (or none) on the next request. Base64 and the signature make the
cookie about a third larger than the JSON, so a cart of a few dozen lines is
enough.

## Solution
- `ServerSideSessions` keeps the checkout state on the server (a dict here;
  Redis or a database table in production) and puts only a random 43-character
  session id from `secrets.token_urlsafe` in the cookie. Cart size no longer
  affects the cookie at all; a 40-item cart reaches payment intact.
- `checked_set_cookie` measures name plus value in **bytes** and raises
  `CookieTooLarge` instead of emitting a cookie the browser would drop, so if
  anything does put too much in a cookie again it fails in testing and in the
  logs, not silently in the shopper's browser.
- `NaiveCookieSessions` is kept so the tests can show the original failure
  with a `FakeBrowser` that applies the same silent size limit.

## Trade-offs
- Server-side sessions need shared storage that every web node can reach,
  plus expiry and cleanup, which the cookie approach avoided.
- Keeping the cookie approach but storing less (only cart ids, or
  compressing) moves the limit further out but does not remove it; the
  loud check is still needed. Some proxies and servers also cap the whole
  `Cookie` request header (often around 8 KB), which counts every cookie for
  the domain together.
- The cart itself usually belongs in the database anyway (it should survive
  across devices); only the wizard step and short-lived choices need a
  session.

## Run
```bash
python -m unittest -v test_solution.py
```
