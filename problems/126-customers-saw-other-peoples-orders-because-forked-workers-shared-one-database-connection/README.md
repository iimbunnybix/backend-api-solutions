# 126 · Customers saw other people's orders after the web server started loading the app before creating its workers

## Problem
A team turned on "preload" in its web server to save memory: the app is loaded once, and
then the worker processes are created as copies of it. Memory use went down. Within minutes
some customers opened "My orders" and saw the orders of somebody else.

The code had no shared variables and each worker handles one request at a time, so the team
first looked for a caching bug. In development nothing was wrong, because only one worker
runs there.

## Root cause
The app opened its database connection while it was loading. A forked process inherits the
open sockets of its parent, so **all workers held the same connection**.

The database answers in the order it receives the queries, and an answer does not say which
process it is for. In the tests worker A asks for Asha's orders and worker B for Ben's. B
reads first and gets Asha's answer; A then gets Ben's.

## Solution
`ForkSafeConnection` remembers the ID of the process that opened the socket:

- It connects on first use, not while the app loads.
- If the process ID has changed since then, it opens a new socket for this process.
- It does **not close** the inherited socket. Closing it properly sends a goodbye message, and
  that would end the session of the parent as well.

One test uses a real `os.fork()` and checks that the child gets its own connection.

## Trade-offs
- Each worker now has its own connection, so the total number of connections grows with the
  workers. Check it against the database limit (see problem 036).
- Most libraries have a hook for this. With SQLAlchemy, call `engine.dispose(close=False)` in
  the web server's "after fork" hook. That is better than writing your own check.
- The check runs on every use of the connection, but reading the process ID is very cheap.
- The same mistake affects everything that holds a socket or a random state: caches, message
  brokers, TLS sessions. Open them after the fork as well.
- A lock around the connection does not help, because an ordinary lock is copied by the fork
  and each process then has its own.

## Run
```bash
python -m unittest -v test_solution.py
```
