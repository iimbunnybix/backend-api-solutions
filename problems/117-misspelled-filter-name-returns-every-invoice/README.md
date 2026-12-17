# 117 · Customers who had already paid got payment reminders, because the script had misspelled a filter name

## Problem
An accounting team wrote a small script that sends payment reminders. It asked the
billing API for `GET /invoices?statsu=unpaid`. The filter is called `status`; two letters
were swapped.

The API answered `200 OK` with **every** invoice. The script trusted the answer and sent a
reminder for each one. In the test data that means 50 reminders instead of 3: 47 customers
are asked for money they have already paid.

Nothing was logged as an error on either side.

## Root cause
The endpoint read only the filter names it knew. A name it did not know was dropped
without a word. For a filter this is dangerous: **losing a filter does not give less data,
it gives more.** The caller cannot see the difference between "filtered" and "filter
ignored", as both look like a normal answer.

## Solution
- `list_invoices` checks the query before it reads any data. An unknown filter name gets
  `400 Bad Request`.
- The error names the mistake and suggests the closest known name:
  `unknown filter 'statsu', did you mean 'status'?`
- Unknown status values are refused too. `status=open` would otherwise return an empty
  list, which looks like "nobody owes us money".
- All mistakes are reported in one answer, so the caller does not fix them one by one.

## Trade-offs
- Switching this on for an existing API breaks callers that send extra names today, even
  harmless ones. First only log the unknown names, tell those callers, then start refusing.
- Some names are added by others, such as `utm_source` from marketing links. Public web
  pages should allow those; a data API normally does not need to.
- Old servers refuse filters that were added later. New callers then get a clear error
  during a deployment instead of unfiltered data, which is the safer result.
- Do not apply the same rule to fields in **answers**. Clients should ignore answer fields
  they do not know, or no field could ever be added.

## Run
```bash
python -m unittest -v test_solution.py
```
