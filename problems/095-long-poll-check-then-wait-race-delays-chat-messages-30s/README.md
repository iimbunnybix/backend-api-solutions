# 095 · Support-chat replies sometimes reached customers exactly 30 seconds late, even though the agent had already sent them

## Problem
An online bank's in-app support chat delivers agent replies by long polling:
the app calls `GET /chat/poll`, and the API either returns queued messages
straight away or holds the request open for up to 30 seconds until one
arrives. Most replies showed up instantly. A steady trickle did not: the
customer stared at an empty chat, typed "hello??", and the reply appeared
exactly 30 seconds after the agent had sent it. During busy periods, when
agents answer fast and many polls are in flight, complaints about "the chat
freezing" rose, and the chat's satisfaction score dropped. Nothing was lost
and no errors were logged, so the team first blamed mobile networks.

## Root cause
**The poll checked for messages and started waiting in two separate steps,
with the lock released in between.** The handler did:

1. take the lock, find the queue empty, release the lock;
2. create an `Event`, take the lock again, add it to the waiter list;
3. sleep on the event for up to 30 seconds.

`publish()` appends the message and wakes the waiters registered *at that
moment*. If the agent's reply was published between steps 1 and 2, the poll
was not yet a waiter, so nothing woke it. It slept the whole 30-second
timeout, then found the message on its final re-check. This is the classic
"lost wakeup" race. The gap is a few microseconds, so it only shows up under
load, which is why load on busy evenings made it worse.

`test_message_published_between_check_and_wait_waits_full_timeout` forces
the publish into that gap: the naive poll reports `timed_out=True` and only
then returns the reply.

## Solution
`solution.py` keeps `NaiveMessageHub` and adds `MessageHub`:

- **Check and wait under one lock.** The hub uses a `threading.Condition`.
  `poll()` calls `condition.wait_for(predicate, timeout)`, which evaluates
  "is there a message newer than my cursor?" while holding the lock, and
  releases the lock only as part of going to sleep. `publish()` must take the
  same lock and calls `notify_all()`, so a publish either happens before the
  check (and the check sees it) or after the poller is asleep (and wakes it).
- **Cursor instead of a destructive queue.** Each message gets a sequence
  number, and the client sends the last one it saw. A reply published while
  the app is between two polls is returned by the next poll, and several
  devices or tabs polling the same chat all receive every message instead of
  racing to take it from a shared queue.
- **Bounded history.** The hub keeps the most recent `HISTORY_LIMIT`
  (1,000) messages so memory cannot grow without limit.

## Trade-offs
- `notify_all()` wakes every poller of the hub, and each re-checks its own
  cursor. With thousands of pollers on one hub, use one condition per
  conversation (or per user) rather than one for everything.
- A client whose cursor is older than the retained history silently misses
  the dropped messages. A production version should detect
  `after_sequence < oldest retained sequence` and tell the client to reload
  the conversation from the database.
- This in-process design only works when the publisher and the poller are in
  the same process. Across several API servers, the wake-up must come from a
  shared broker (Redis pub/sub, Postgres `LISTEN/NOTIFY`), and the same rule
  applies: subscribe *before* reading the latest messages, then deduplicate
  by sequence number.
- WebSockets or Server-Sent Events avoid repeated polls, but have the same
  race between "load history" and "subscribe" when a connection opens.

## Run
```bash
python -m unittest -v test_solution.py
```
