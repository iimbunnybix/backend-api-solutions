# 110 · Report downloads returned 404 when the app retried, because the first read deleted the result

## Problem
A B2B expense platform generates PDF and CSV reports asynchronously. The
mobile app polls the job and, once it is done, downloads the file with
`GET /reports/{id}/result`. To keep storage small the handler deleted each
result as it served it ("results are read once").

Field staff often download reports on trains and in basements. Support
tickets started saying "my report expired straight away": the user tapped
download, the spinner hung, and then the app showed *Report expired, please
generate it again*. Regenerating a large report takes minutes and re-runs
expensive queries, so users kept hammering the generate button.

In the simulation (1,000 reports, a seeded network that loses 10% of
responses on the way back, the app retrying up to 3 times) **103 of 1,000
reports** never reach the user with the original handler.

## Root cause
**The GET had a destructive side effect, and the delete happened before the
server could know the client had received the file.** When the response was
lost (timeout, connection reset, app sent to the background) the file was
already gone, so the app's perfectly reasonable retry got a 404. HTTP treats
GET as safe and idempotent, and every layer (the app's HTTP client, proxies,
the user tapping again) relies on being able to repeat it.

## Solution
- **`get_result` is a pure read.** Any number of retries return the same
  file.
- **Results expire by TTL**, 24 hours after the job finished; `sweep_expired`
  removes them in the background, so storage stays bounded without tying
  deletion to delivery.
- **`acknowledge_result` (`DELETE /reports/{id}/result`)** lets the app free
  the file early once it has saved it. It returns 204 even if the result is
  already gone, because the acknowledgement itself can be retried.

With the same traffic only **1 of 1,000** downloads fails, the one where all
three attempts lost their response (expected about 1,000 × 0.1³ = 1).

## Trade-offs
- Results now occupy storage until the TTL or an acknowledgement. Size the TTL
  to how long users realistically take to download, and put large files in
  object storage with a lifecycle rule rather than in the database.
- Anyone holding the result URL can download it repeatedly within the TTL;
  keep the per-user authorization check on every GET (and short-lived signed
  URLs if the file is served from object storage).
- If a result must truly be single-use (a one-time secret export), make the
  client confirm receipt in a separate step instead of deleting on read.

## Run
```bash
python -m unittest -v test_solution.py
```
