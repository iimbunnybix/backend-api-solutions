# 142 · Nightly reconciliation flagged hundreds of invoices a cent short of the processor, because Decimal.quantize used banker's rounding

## Problem
A subscription shop bills about 10,000 invoices a night. Each invoice line
carries 7.5% sales tax, computed by the billing service, while the card
processor computes the same tax on its side and charges the result. The
nightly reconciliation job compares the two and opens a finance ticket for
every invoice that differs.

After billing moved from floats to `Decimal` ("so money is exact"), the
job kept flagging invoices where our tax was **one cent lower** than the
processor's. The simulated night in the tests (10,000 seeded invoices,
29,993 lines, prices 1.00–200.00) reproduces it: **354 invoices**
mismatched, and we under-billed tax by **$3.63** in total. Small money, but
every mismatch was a manual ticket and the tax filing no longer matched the
processor's settlement reports.

## Root cause
The code rounded each line with `(price * rate).quantize(Decimal("0.01"))`.
`quantize` without a `rounding` argument uses the decimal context's
default, **ROUND_HALF_EVEN** (banker's rounding): an exact half cent goes
to the nearest *even* cent. So:

| price | exact tax | half-even (ours) | half-up (processor) |
|---|---|---|---|
| 31.40 | 2.355 | 2.36 | 2.36 |
| 31.80 | 2.385 | **2.38** | 2.39 |
| 0.60 | 0.045 | **0.04** | 0.05 |

At 7.5%, a line lands on an exact half cent when its price in cents leaves
remainder 20 when divided by 40 (770 of the 29,993 lines), and half of
those round down instead of up. Python's built-in `round()` on numbers
behaves the same way (`round(2.5)` is `2`, `round(0.125, 2)` is `0.12`), so
switching to `round()` would not have helped.

## Solution
- `line_tax` rounds with an explicit `rounding=ROUND_HALF_UP`, the rule
  the processor uses. Decimal's `ROUND_HALF_UP` rounds half away from zero,
  so a refund line of -31.80 gets -2.39, the exact mirror of the charge.
- Rounding happens in one place, once per line; invoice totals are sums of
  already-rounded lines, which is also how the processor computes them.
- `to_decimal` refuses floats, so an amount like `31.8` never carries
  binary error into the calculation.
- The tests check our result against `processor_line_tax_cents`, an
  independent integer-only implementation of half-up rounding. On the same
  night the fixed code has **0** mismatches.

## Trade-offs
- Banker's rounding is not wrong; it avoids a systematic upward bias when
  you round many values and sum them. The bug was not choosing a mode. The
  rule must come from whoever you reconcile with (processor, tax authority,
  contract), and some jurisdictions or providers use other rules.
- Rounding per line versus once per invoice gives different totals (here
  per line, matching the processor). Pick one, document it, and never mix.
- Setting the rounding mode globally with `decimal.getcontext()` also
  works but is per-thread and easy to lose in another worker or library;
  passing `rounding=` at the call site is explicit.

## Run
```bash
python -m unittest -v test_solution.py
```
