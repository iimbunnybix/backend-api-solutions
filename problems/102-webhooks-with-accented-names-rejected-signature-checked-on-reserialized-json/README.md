# 102 · Payment webhooks for customers with accented names were rejected as forged and their orders stayed unpaid

## Problem
An order service receives `charge.succeeded` webhooks from its payment
provider and marks orders paid. Each webhook carries an `X-Signature`
header: hex HMAC-SHA256 of the request body with a shared secret. After a
launch in Spain and Germany, support saw a pattern: orders from customers
named José, Müller or Zoë stayed "awaiting payment" even though the card was
charged, and customers were sent "payment failed" emails. The receiver's
logs showed `signature mismatch` for exactly those events. The provider
retried each one for three days, every retry was rejected, and the events
went to the provider's failed-deliveries list.

A second, rarer group failed too: events containing a decimal with a
trailing zero (`"fx_rate": 10.10`).

## Root cause
The handler did `event = json.loads(body)` and then computed the HMAC over
`json.dumps(event).encode()`. The provider signs the bytes it sends, not a
JSON value, and `json.dumps` does not reproduce those bytes:

- the provider sends UTF-8 `"José"`; `json.dumps` writes `"José"`
  (`ensure_ascii=True` by default),
- `10.10` parses to the float `10.1` and is written back as `10.1`,
- compact output (`{"id":"evt_4",...}`) is written back with spaces.

ASCII events in Python's default format happened to round-trip byte for byte,
which is why the bug passed testing with names like "John Smith".

## Solution
`handle_webhook` verifies the signature over `request.raw_body`, exactly as
received, with `hmac.compare_digest` (constant time), and only then parses
the JSON. In the tests all four genuine events (ASCII, accented, `10.10`,
compact) are accepted, and a body with a changed amount, a wrong secret or a
missing header is rejected.

In a real framework this means reading the raw body (`request.body` /
`await request.body()` / `request.get_data()`) before any JSON middleware
consumes it, and making sure no proxy or middleware rewrites it.

## Trade-offs
- The raw body must be kept until verification. Frameworks that parse JSON
  automatically need a hook or a route-specific setting to keep the bytes.
- A body-rewriting proxy (re-compressing, normalising whitespace or
  charsets) breaks verification. That is correct behaviour, but it must be
  configured to pass webhook routes through untouched.
- This fixes verification only. Replay protection (timestamp in the signed
  payload, event-id dedup) is a separate control and still needed.

## Run
```bash
python -m unittest -v test_solution.py
```
