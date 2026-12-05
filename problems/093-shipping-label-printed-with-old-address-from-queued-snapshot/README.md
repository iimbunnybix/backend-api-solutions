# 093 · Parcels shipped to addresses customers had already corrected, and cancelled orders still got labels

## Problem
An online shop prints shipping labels in a background worker. When an order
is paid, the API puts a label job on the queue; the worker calls the
carrier's API to buy and print the label. On a normal day the queue drains in
seconds, but during a sale the backlog grows to hours.

Customers notice typos in their address on the confirmation email and fix
them in "My orders", and some cancel. During one sale, support was flooded
with "I changed my address but it went to the old one" tickets, returned
parcels piled up, and the shop paid for labels and postage on orders it had
already refunded.

In the test, a backlog of **1,000** paid orders waits in the queue while
**32** customers change their address and **13** cancel. The original worker
prints **45** wrong labels: every one of those orders.

## Root cause
**The job carried a copy of the order instead of a reference to it.** The
API serialised the whole order (address included) into the job payload at
payment time. The worker printed from that payload and never looked at the
database. The payload is a snapshot of the past, and the longer a job waits,
the more likely the real order has moved on. Edits and cancellations went to
the orders table, which the worker did not read.

## Solution
`enqueue_label_job` puts only a `LabelJob(order_id, enqueued_version)` on the
queue. `run_label_job` re-reads the order when it actually runs and:

1. skips orders that were deleted or cancelled;
2. skips orders already marked shipped, so a duplicate job (queue
   redelivery, double submit) does not ship a second parcel;
3. prints from the **current** address and marks the order shipped;
4. compares the current `version` with the one in the job and reports
   `printed_with_newer_data` when they differ. The job is not blocked: the
   current data is what the customer wants. The count shows how often queue
   lag matters.

In the test, the same backlog prints **0** wrong labels: 32 labels use the
new address, 13 cancelled orders are skipped, and the other 955 print
normally.

## Trade-offs
- Re-reading costs one database read per job. That is cheap compared with a
  carrier API call, and far cheaper than a returned parcel.
- There is still a small window between the read and the carrier call. If
  the customer edits the address in that window the label is wrong. Lock the
  order (or move it to a "label printing" status that blocks edits) while
  the label is being bought, and show "too late to change" in the UI.
- Checking "shipped" and then setting it is only safe with one worker per
  order. With several workers, set the status with a conditional update
  (`UPDATE ... WHERE status = 'paid'`, problem 007) before calling the
  carrier.
- Snapshots are right when the job must act on the past: an invoice or
  receipt should show the prices at payment time, not today's. Decide per job
  whether it needs "what was true then" or "what is true now".
- Large payloads in the queue also cost memory and leak personal data into
  queue logs and dead-letter queues; IDs avoid that too.

## Run
```bash
python -m unittest -v test_solution.py
```
