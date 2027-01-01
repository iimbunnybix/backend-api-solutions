# 147 · Customer got another customer's order confirmation, because idempotency keys were shared across accounts

## Problem
A furniture shop's checkout API supports an `Idempotency-Key` header so the
mobile app can retry a timed-out `POST /checkout` without charging twice.
The server saved each response under the key and replayed it for any later
request with the same key.

The mobile SDK built keys from the local cart number (`cart-1042`). Cart
numbers are counters inside each installed app, so thousands of customers
sent the same keys. Support got two kinds of tickets on the same day:
"my confirmation shows someone else's name and address" and "I checked out
but no order exists". Both were the same bug. In the tests, Alice checks out
with `cart-1042`, then Bob checks out with `cart-1042`: Bob receives Alice's
saved order (her address `1 Elm St`), and the order book holds **1** order
instead of 2. Bob's desk was never ordered, and Alice's address leaked.

## Root cause
The idempotency store was a global map: `key -> response`. An idempotency key
is only unique *within one client's* requests (the client chose it), yet the
server treated it as globally unique. Any collision, whether from a weak key
generator, a copied example key, or a malicious client guessing keys,
replays one account's response to another account.

## Solution
- `ScopedCheckoutService` stores responses under **(account id, key)**. The
  account id comes from the authenticated session, never from the request
  body, so a client cannot reach another account's key space.
- Each saved response keeps a SHA-256 fingerprint of the canonical JSON body.
  A retry with the same body (key order ignored) replays the response; the
  same key with a **different** body from the same account gets `422` instead
  of a replay, so a reused key can never silently swallow a new order.
- `NaiveCheckoutService` keeps the original global map for comparison.

## Trade-offs
- The store grows per account; real systems expire entries (commonly after
  24 hours) and keep them in a shared database or cache so every API node
  sees them, not in process memory as this example does.
- Scoping fixes the leak but not the weak key generator: the SDK should still
  send random UUIDs, or two carts from the same install could collide.
- For anonymous (guest) checkouts there is no account id; scope by a
  server-issued guest session id instead of accepting keys unscoped.
- Concurrent duplicates (the retry arriving while the first request is still
  running) need an in-progress marker on the scoped key that returns `409`,
  as problem 001 does; this example leaves that out to stay focused.

## Run
```bash
python -m unittest -v test_solution.py
```
