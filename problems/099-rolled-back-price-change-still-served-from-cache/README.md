# 099 · A price change that failed and rolled back still showed at checkout, and headphones sold for $1.99

## Problem
An e-commerce pricing API stores prices in Postgres and serves them to
product pages and checkout from Redis (cache-aside, 10-minute TTL). A
merchandiser updating a pair of $199.00 headphones to $179.00 typed `1.99`.
The update handler runs in one transaction: it writes the new price, writes
the price to the cache, then checks a discount guard that refuses drops of
more than 90%. The guard did its job: it raised, the transaction rolled back,
and the admin screen showed "price rejected".

But for the next ten minutes checkout charged $1.99. The database never held
that price, so the admin screen (which reads Postgres) looked correct and the
on-call engineer could not find the bad price anywhere. In the test, the 200
checkouts that read the price after the failed update pay **$398.00** in
total instead of **$39,800.00**: **$39,402.00** lost on one product, and the
orders had to be cancelled or honoured.

## Root cause
**The cache was changed inside the transaction, before COMMIT, and a cache
write cannot be rolled back.** Until a transaction commits, its writes are
only a proposal; any later step may still abort it. Writing the value into
Redis published that proposal to every reader. When the transaction rolled
back, Postgres discarded the write but Redis kept it, so the cache served a
value that never existed in the database: a dirty read delivered through the
cache. The same happens when the commit itself fails (serialization failure,
deferred constraint, lost connection).

## Solution
`update_price` registers the cache work as an **after-commit hook**
(`transaction.on_commit(cache.delete, sku)`):

1. The hook is stored with the transaction, not run.
2. `commit()` makes the writes visible first, then runs the hooks.
3. `rollback()` throws the hooks away, so a rejected price never reaches the
   cache; the 200 checkouts in the test pay the real $199.00.

The hook **deletes** the key instead of setting the new value. The next
reader loads the committed price (one database read in the test, then cache
hits), so the cache can only ever hold something the database has committed,
and two concurrent updates cannot leave the older value behind by running
their hooks in the wrong order.

Frameworks have this built in: Django's `transaction.on_commit()`,
SQLAlchemy's `after_commit` session event, Rails' `after_commit`.

## Trade-offs
- There is a small window after COMMIT and before the delete in which readers
  still get the old cached price. That is stale data that *was* true, which is
  much safer than data that was never true. Keep a TTL as a backstop.
- If the process crashes between COMMIT and the hook, the invalidation is
  lost until the TTL expires. When that matters, invalidate from the
  database's change stream (CDC) or a transactional outbox (problem 006)
  instead of from the request.
- After-commit hooks must not be relied on for work that must happen
  exactly once (emails, payments); those need an outbox too. Problem 094
  shows the related failure of side effects repeated by transaction retries.
- Deleting instead of setting costs one extra database read per update and
  does not by itself fix the reader-refill race in problem 011.

## Run
```bash
python -m unittest -v test_solution.py
```
