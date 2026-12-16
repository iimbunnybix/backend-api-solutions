# 116 · The tax auditor asked for nine invoices that never existed, because failed checkouts used up their numbers

## Problem
A shop must number its invoices one after the other, as tax rules in many countries
require. Its API took each number from a database sequence. At the yearly audit the
numbers had holes: 9 was followed by 11, 19 by 21. A hole looks like a deleted
invoice, in other words like hidden sales. The finance team spent days showing that
those invoices had never existed.

The test runs 100 checkouts, and every tenth one fails while the invoice is being
saved. Numbers 10, 20, ... 90 are missing afterwards.

## Root cause
**A sequence does not take part in the transaction.** When a checkout fails, the
database undoes the invoice but not the sequence. This is deliberate: requests never
have to wait for each other to get a number. A sequence promises *different* numbers,
not *consecutive* ones. PostgreSQL's documentation says so explicitly, and
`AUTO_INCREMENT` in MySQL behaves in the same way.

## Solution
The last number is stored in a normal table, `invoice_counters`, with one row per
series (for example `IN-2026`). `create_invoice` does three things in **one
transaction**:
1. Save everything that can fail.
2. Raise the counter by one.
3. Save the invoice with that number.

If anything fails, the counter goes back together with the rest. Raising the counter
also locks it, so a parallel request waits and then gets the next number. A test with 8
threads creates 80 invoices and gets exactly the numbers 1 to 80. The primary key
`(series, number)` is a second safety net against duplicates.

## Trade-offs
- **Invoices of one series are created one at a time.** The counter is locked until the
  commit, so keep the transaction short and never call a payment provider inside it. If
  one series is too slow, use several, for example one per shop, if your tax rules
  allow it.
- Use this only where gaps are forbidden. For order ids and all other ids a sequence is
  faster and gaps do not matter.
- SQLite locks the whole database for a write. PostgreSQL and MySQL lock only the
  counter row in step 2.
- A wrong invoice must not be deleted, as that leaves a gap again. Keep it and issue a
  credit note.
- To switch over, start the counter at the highest number already used. Old gaps stay
  and need a written explanation.

This is an engineering example, not tax advice. Check the rules for your country.

## Run
```bash
python -m unittest -v test_solution.py
```
