# 101 · Japanese customers were charged ¥50,000 for a ¥500 order, and Kuwaiti orders went through at a tenth of the price

## Problem
A checkout service launched in Japan and the Gulf on the same day. Payment
providers take amounts as integers in the currency's smallest unit ("minor
units"): cents for USD, but whole yen for JPY and fils (1/1000 dinar) for
KWD and BHD. The service's conversion was `int(round(float(amount) * 100))`
for every currency.

- A ¥500 order was sent as `50000`, which the provider read as ¥50,000.
  Customers saw a charge 100x the price, card issuers declined many of them
  as suspicious, and support had to refund the ones that went through.
- A 1.250 KWD order was sent as `125`, i.e. 0.125 KWD. Every Kuwaiti and
  Bahraini order was charged a tenth of its price until finance noticed in
  the settlement report.
- A price of ¥10.5 (from a bad currency conversion upstream) was accepted
  and charged as ¥1,050 instead of being rejected.

## Root cause
"Two decimal places" is true for most currencies the team had used, so it
was hard-coded. ISO 4217 defines a per-currency exponent: 0 for JPY, KRW,
VND, CLP and ISK, 2 for USD/EUR/GBP/INR, 3 for KWD, BHD, OMR, JOD and TND.
The code never looked at the currency when scaling, and it rounded instead
of checking, so impossible amounts were silently changed.

## Solution
- `CURRENCY_EXPONENTS` holds the ISO 4217 exponent for each supported
  currency; `to_minor_units` scales by `10 ** exponent` with `Decimal`, so the
  scaling is exact (`"500" JPY -> 500`, `"1.250" KWD -> 1250`,
  `"19.99" USD -> 1999`).
- Unknown currencies raise `AmountError` instead of falling back to 2.
- An amount with more decimals than the currency allows (`"10.5"` JPY,
  `"1.999"` USD) is rejected instead of rounded, because rounding silently
  changes what the customer pays. Trailing zeros (`"500.00"` JPY) are fine.
- `NaN`, `Infinity`, zero and negative amounts are rejected.
- `from_minor_units` converts provider amounts back for receipts and refunds
  using the same table, so both directions agree.

## Trade-offs
- The table must be maintained. Exponents rarely change, but they do
  (currencies are redenominated, providers sometimes differ from ISO: some
  treat ISK or HUF differently). Many teams take the table from their
  payment provider's documentation rather than ISO alone.
- Rejecting extra precision pushes the rounding decision upstream (FX
  conversion, discount calculation), which is where it belongs, but those
  callers must now round explicitly per currency.
- An alternative is to store and pass integer minor units everywhere plus
  the currency, and only format for display. That avoids conversion at the
  edge but still needs this table to display and to accept user input.

## Run
```bash
python -m unittest -v test_solution.py
```
