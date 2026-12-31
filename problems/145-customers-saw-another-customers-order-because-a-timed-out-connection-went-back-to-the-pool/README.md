# 145 · Customers saw another customer's order history after the order API had a slow minute, because a timed-out connection went back to the pool

## Problem
The account service renders "My orders" by calling the internal order API
over a pool of HTTP/1.1 keep-alive connections, with a 1-second read
timeout. During a database hiccup some order lookups took several seconds.
Most users just saw a "try again" message, but support received a handful of
screenshots in which a customer's order page listed **someone else's
orders**, with names and delivery addresses. It was a reportable personal
data leak, and it could not be reproduced on a quiet staging system.

In the tests Alice's lookup takes 3 seconds and times out after 1 second.
One second later Bob's lookup borrows a connection from the pool and is
answered with **"orders of alice"**.

## Root cause
HTTP/1.1 has no request ids on the wire: on a keep-alive connection the
client simply assumes the next response it reads belongs to the request it
just sent. When the read timed out, the client's `finally` block returned the
connection to the pool. The order API did not know the client had given up;
it finished Alice's lookup and wrote the response onto that socket. Bob's
request was then sent on the same connection, and the first bytes his read
found were Alice's late response.

The bug only shows when a timeout is followed by reuse of that exact
connection before the late response is discarded, which is why it appeared
only under load.

## Solution
- `fixed_fetch` closes the connection whenever anything goes wrong on it
  (timeout, mismatch, any exception) instead of returning it to the pool.
  After an error the client cannot know what is left on the socket, so the
  only safe choice is to throw it away. Healthy connections are still
  reused (two successful calls open one connection).
- As a second guard the client sends a request id and
  `check_response_matches` refuses a response that echoes a different id,
  closing that connection too. This also catches desyncs from other causes
  (a proxy bug, a wrong `Content-Length`).
- With the fix Bob gets "orders of bob" and the pool opens a second
  connection to replace the discarded one.

## Trade-offs
- Every timeout now costs a new TCP (and TLS) handshake. Under a real
  outage that adds connection churn; a circuit breaker in front of the pool
  limits it.
- The request-id check needs the server (or a proxy) to echo the id, for
  example in an `X-Request-Id` response header.
- HTTP/2 and gRPC tag every response with a stream id, so this class of bug
  cannot happen there; well-maintained HTTP/1.1 clients (urllib3, for
  example) already drop connections after an error. The bug is typical of
  hand-written pools and wrappers that "always release in finally".

## Run
```bash
python -m unittest -v test_solution.py
```
