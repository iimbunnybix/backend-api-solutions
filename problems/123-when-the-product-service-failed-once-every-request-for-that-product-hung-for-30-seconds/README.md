# 123 · When the product service failed once, every request for that product hung for 30 seconds

## Problem
A shop's product API puts a cache in front of the product service. To stop a cache miss on a
popular product from sending hundreds of identical calls to the service, it coalesces them
("single-flight"): the first request for a key becomes the leader and calls the service, and
every concurrent request for the same key waits for the leader's answer, with a 30-second
timeout.

During a short blip the product service answered one call for a best-selling kettle with a
503. From that moment every request for that product page waited exactly 30 seconds and then
failed, even after the product service had recovered. Other products were fine. The page
stayed broken until the pods were restarted, and the kettle's sales for the evening were lost.

The tests reproduce it with one leader and 5 waiting requests: when the loader raises, all 5
waiters time out instead of hearing about the error, and a later request also times out while
the healthy product service is never called again.

## Root cause
The leader ran `call.result = loader()` and only then set the "done" event and removed the
in-flight entry. When `loader()` raised, those lines never ran:

1. The event was never set, so every waiter blocked until its own timeout.
2. The in-flight entry stayed in the dictionary forever, so every *later* request for that
   key joined a call that would never finish and also waited the full timeout.

A single exception turned into a permanent outage for one key.

## Solution
- The leader records either the result or the error on the shared call object.
- Clean-up runs in a `finally` block, so it happens whether the loader returns, raises, or is
  interrupted: the in-flight entry is removed first and then the event is set.
- Waiters re-raise the leader's error immediately. In the tests the 5 waiters, given the real
  30-second timeout, all receive `ProductServiceDown` straight away, and the service is called
  once, not once per request.
- Because the entry is removed before waiters wake, the next request after a failure starts a
  fresh load, so recovery of the product service is picked up at once.

## Trade-offs
- Waiters share the leader's failure. If the error was transient, all of them fail together;
  that is usually right (it protects the struggling service), and callers can retry with
  backoff.
- Failures are not cached, so a down service still receives one call per burst of requests.
  If that is too much, add a short negative cache or a circuit breaker (problems 016 and 009).
- A leader that hangs (rather than fails) still makes waiters wait for their timeout. Give the
  loader its own deadline (problem 008) so a stuck call cannot hold the key.
- Sharing one exception object across threads is fine for reading, but its traceback grows each
  time it is re-raised; wrap it in a new exception if you log tracebacks per request.

## Run
```bash
python -m unittest -v test_solution.py
```
