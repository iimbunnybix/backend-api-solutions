# 083 · Storefront showed "in stock" for sold-out items although the warehouse sync reported every batch as successful

## Problem
A warehouse service pushes stock levels to the storefront every five minutes
through `POST /v2/inventory/batch`, up to 100 SKUs per call. After a
storefront release, merchandisers started editing product pages during the
day, and customers began ordering items that the warehouse had already sold
out. Support refunded the orders by hand. The sync dashboard was green the
whole time: every batch had returned HTTP 207, and the outbox was empty.

## Root cause
The batch endpoint answers **207 Multi-Status**. The HTTP status only says
the batch was parsed. Each item has its own status: `200` saved, `409` the
SKU is locked because someone is editing it, `422` the update is invalid
(for example a negative quantity). The client (`naive_sync`) checked
`200 <= status < 300`, marked **every** SKU in the batch as saved, and
deleted them from its outbox. A locked or rejected SKU kept its old "in
stock" quantity until the next change to that SKU, which for slow sellers
could take days.

In the reproduction, `SKU-3` (rejected with 422) and a locked `SKU-4` are
both reported as saved while neither reached the storefront.

## Solution
`sync` reads the per-item results:
- results are matched to updates **by SKU**, not by position, because the
  storefront may answer in a different order (the fake answers in reverse);
- `200` → saved; `409` and `503` → retried, resending only those items;
  `422` and any other status → reported in `failed` with the reason, never
  retried;
- an update with **no result at all** is treated as not saved. Sending an
  absolute stock level twice is harmless, losing it is not;
- a non-2xx batch status means nothing was saved, so everything is retried;
- after `MAX_ATTEMPTS` (3) whatever is still failing is returned in
  `still_pending`, so the caller keeps it in the outbox for the next run.

## Trade-offs
- Retries are safe here only because each update is an absolute quantity
  ("set to 7"). For relative updates ("subtract 2") a retry after a missing
  result could apply twice; those need an idempotency key per item.
- Permanent failures still need a human or an alert. The report gives the
  reasons, but this code does not page anyone.
- Retrying inside one sync run waits no time between attempts. A real client
  would back off, or simply leave locked items for the next scheduled run.
- An alternative is an all-or-nothing batch API (one bad item rejects the
  batch). That is simpler for clients, but one invalid SKU would block 99
  valid updates.

## Run
```bash
python -m unittest -v test_solution.py
```
