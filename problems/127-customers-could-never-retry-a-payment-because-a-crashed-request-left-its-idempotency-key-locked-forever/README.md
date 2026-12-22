# 127 · Customers could never retry a payment because a crashed request left its idempotency key locked forever

## Problem
A checkout API accepts an `Idempotency-Key` header so that a mobile app can safely retry a
payment after a network error. To stop two copies of the same request from charging the card
at the same time, the API first saves an "in progress" record for the key; a second request
that finds this record gets `409 Conflict` and the app retries a little later.

After a Friday deploy that killed workers in the middle of requests, support received dozens
of tickets: "Payment failed, and every retry says *a request with this key is in progress*".
The app reuses the same key for every retry of one order, so those orders could never be paid.
Some of the stuck orders had in fact been charged; others had not.

## Root cause
The "in progress" record had no expiry. Only the request that created it could move it to
"done", and that request was dead. The 409 was meant to mean "wait a moment", but for a
crashed owner it meant "never".

There were two kinds of stuck key, and a fix has to handle both:

- the worker died **before** calling the provider: the customer was never charged;
- the worker died **after** the provider charged the card but before the response was saved.

## Solution
`LeasedIdempotentPayments`:

- Each in-progress record holds a **lease** (`LEASE_SECONDS = 30`, longer than the provider
  timeout). A duplicate inside the lease still gets 409, so two live requests never race.
- After the lease expires, the next retry **takes the key over** with a new owner token.
- A takeover first **asks the provider** whether a charge with this key already exists and
  reuses it. A charge only happens if the dead owner never made one.
- `finish` only stores a response if the caller still owns the key, so a slow owner that wakes
  up after a takeover cannot overwrite the new result.
- If the provider call fails with an exception (not a crash), the key is **released** at once,
  so the client does not have to wait for the lease.

The tests reproduce both crash points, a duplicate inside the lease, a late finish from the old
owner, and a provider timeout.

## Trade-offs
- The lease length is a guess. Too short and a slow but alive request is taken over (the
  provider lookup still prevents a double charge, but work is done twice); too long and
  customers wait. Renewing the lease while the request runs (a heartbeat) allows a short lease.
- The takeover relies on the provider supporting idempotency keys or a lookup by your own
  request id. Stripe, Adyen and most card processors support one of these; if yours does not,
  a stuck key must go to a manual review queue instead of being retried.
- In the database, "take over if expired" must be one conditional `UPDATE ... WHERE
  lease_expires_at < now()` (or a compare-and-set), otherwise two retries can both take over.
- A cleanup job that deletes expired in-progress keys looks simpler, but without the provider
  lookup it turns "stuck" into "charged twice".

## Run
```bash
python -m unittest -v test_solution.py
```
