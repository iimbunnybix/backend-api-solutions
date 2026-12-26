# 135 · Shipping texts reported "2000 sent" while a third were rejected, because gathered exceptions were counted as successes

## Problem
A retailer's order service calls a bulk endpoint every evening to text "your order has
shipped" to the day's customers, about 2,000 phone numbers per run. The endpoint sends
all messages concurrently and returns `{"sent": N}`, which the dashboard shows as
delivered. For two weeks the dashboard said every message went out, yet support kept
getting "where is my order?" calls that the text was meant to prevent. The SMS gateway's
logs showed it had answered **429 Too Many Requests** for one call in three during each
burst, and nothing was ever retried.

## Root cause
The endpoint used `asyncio.gather(*sends, return_exceptions=True)` so that one failed send
would not cancel the others. With that flag, gather does not raise: it **returns each
exception as an ordinary item in the result list**. The code then reported
`len(results)` as the number sent. In the reproduction, 2,000 sends with every third one
throttled report `{"sent": 2000}` while only 1,334 messages were delivered, and a total
gateway outage still reports every message as sent.

## Solution
- Keep `return_exceptions=True` (one failure must not cancel the other sends), but
  **inspect every result** (`sort_results`): `None` is a success, a
  `TransientSendError` (429/503) is retried, anything else is a permanent failure.
- Gather keeps results in task order, so each result is paired with its phone number.
- **Retry only the transient failures**, up to `MAX_ATTEMPTS = 3` rounds. In the
  reproduction this delivers all 2,000 messages with 2,666 calls (2,000 + 666 retries)
  instead of resending to everyone.
- Return a `BulkSendReport` that lists who was sent and who failed with the reason, so
  the dashboard shows real numbers and the caller can act on the failures.
- Unexpected exceptions (a client-library bug) are reported as failures, not hidden.

## Trade-offs
- Retries run immediately here to keep the example small. Against a real gateway, wait
  between rounds (honour `Retry-After`, or exponential backoff with jitter) or the retry
  burst is throttled again; when the gateway keeps throttling past the last attempt, the
  remaining phones are reported as failed (74 of 2,000 in the test where one call in
  three keeps failing).
- Sending 2,000 requests at once is what tripped the rate limit. Limiting concurrency
  with an `asyncio.Semaphore` or a client-side rate limiter avoids most 429s up front.
- For large or critical sends, put each message on a durable queue with its own retry
  state instead of doing everything inside one HTTP request that can time out.
- `asyncio.TaskGroup` (Python 3.11+) cancels the remaining tasks on the first error,
  which is the wrong behaviour for independent notifications.

## Run
```bash
python -m unittest -v test_solution.py
```
