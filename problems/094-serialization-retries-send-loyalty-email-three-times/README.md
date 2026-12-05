# 094 · Customers got the same "you earned points" email two or three times during a sale

## Problem
A shop's checkout writes the order and updates the customer's loyalty
balance in one database transaction under `SERIALIZABLE` isolation. When two
checkouts touch the same rows, PostgreSQL aborts one with a serialization
failure (SQLSTATE `40001`), and the code retries the whole transaction
function, as the database documentation recommends.

The same function also sent the "you earned 25 points" email. During a
flash sale, conflicts became common and customers received the email two or
three times. Some thought they had been charged several times and opened
support tickets; others complained that their balance showed 25 points, not
75.

In the test, **1,000** checkouts run during the sale: **815** commit first
time, **132** need one retry and **53** need two. The original code sends
**1,238** emails for 1,000 committed checkouts, so **185** customers got
duplicates.

## Root cause
**The retry loop repeats everything in the function, but only the database
part can be undone.** A rolled-back attempt throws away its writes, so the
points were written once. The email was sent to the provider during the
attempt, and nothing rolls back an email. Every retried attempt sent
another one, including attempts whose transaction never committed.

## Solution
`run_in_transaction` gives each attempt a fresh `Transaction` object. Code
inside the transaction does not send the email; it calls
`tx.on_commit(callback)`. The callbacks are kept in that attempt's list:

- if the commit fails with a serialization failure, the attempt and its list
  are thrown away and a new attempt starts with an empty list;
- if the function raises any other error, the transaction is rolled back and
  no callback runs;
- only after `commit()` returns are the callbacks run, in the order they
  were registered.

In the test, the same 1,000 checkouts send exactly **1,000** emails, and a
checkout that gives up after `MAX_ATTEMPTS` (5) failures sends none. Django's
`transaction.on_commit` and SQLAlchemy's `after_commit` session event work
the same way.

## Trade-offs
- After-commit callbacks run outside the transaction. If the process crashes
  between the commit and the callback, the email is never sent. When a side
  effect must not be lost, write it to an outbox table inside the
  transaction and let a relay deliver it (problem 006); that turns "at most
  once" into "at least once", so the receiver should deduplicate.
- A slow callback (an email provider call) delays the response. Let the
  callback enqueue a job rather than call the provider directly.
- A callback that fails does not undo the commit; log it or retry it
  separately.
- Anything else that is not transactional (cache writes, HTTP calls to other
  services, metrics such as "orders placed") has the same problem inside a
  retried function and should move into `on_commit` too.

## Run
```bash
python -m unittest -v test_solution.py
```
