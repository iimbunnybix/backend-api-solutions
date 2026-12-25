# 134 · Customers whose signup failed halfway could never sign up again because the account row was already committed

## Problem
A subscription app's signup endpoint does two writes: an `accounts` row (with a unique
index on email) and a `profiles` row built by a separate profile step that validates the
display name and talks to the profile store. During a week when the profile store had
intermittent timeouts, support received hundreds of tickets: "Signup failed, and now it
says my email is already registered, but I can't log in either." Every affected customer
was lost unless an engineer deleted their row by hand, and marketing was paying for the
ad clicks that brought them in.

## Root cause
The handler **committed the account row before running the profile step**. When the
profile step raised (a timeout, or a rejected display name such as all spaces), the
request returned an error but the account stayed. The account had no profile, so login
did not work, and every retry with the same email hit the unique index and returned
"email already registered". A transient failure became a permanent one, and even fixing
the input could not recover.

## Solution
- **One transaction for the whole signup** (`signup`): insert the account, build the
  profile, insert the profile, then commit once. On any exception, roll back and re-raise,
  so a failed signup leaves no rows and the customer can just retry.
- The unique index still rejects a real duplicate email, and the rejected attempt leaves
  no pending writes.
- **Clean up customers already stuck**: `find_orphan_accounts` lists accounts without a
  profile so they can be removed (or completed) once after deploying the fix.

## Trade-offs
- Keeping a transaction open while calling another service holds the row lock (and a
  pooled connection) for the duration of that call. If the profile step is a slow remote
  call, call it **before** opening the transaction, then do both inserts together.
- If the two rows live in different databases, a single transaction is not available:
  make the second step idempotent and let a retry resume a half-finished signup (e.g. an
  account `status = 'pending'` that a retry with the same email may complete), plus a
  sweeper for pending accounts that never finish.
- The orphan cleanup must not delete accounts created by a signup that is still in
  progress; in production, only remove orphans older than a few minutes.

## Run
```bash
python -m unittest -v test_solution.py
```
