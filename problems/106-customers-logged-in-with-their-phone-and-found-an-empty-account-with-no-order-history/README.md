# 106 · Customers logged in with their phone and found an empty account with no order history

## Problem
A food delivery app in India uses the phone number as the login: enter your
number, receive an OTP, you are in. Support started getting tickets from
regular customers who logged in on a new phone and found an empty account: no
saved addresses, no order history, no loyalty points. A query on the accounts
table found tens of thousands of people with two or more accounts. Loyalty
balances were split across them, referral bonuses had been paid twice to the
same person, and OTP-based account recovery sometimes opened the wrong one.

In the tests, five ordinary spellings of the same number
(`98765 43210`, `+91 98765 43210`, `098765-43210`, `0091 9876543210`,
`(+91) 98765.43210`) create **5 accounts** with the original code and
**1** with the fix.

## Root cause
The signup and login endpoints used the phone number exactly as typed as the
account key. The same number can be written many ways: with or without the
country code, with `+` or the international prefix `00`, with the national
trunk prefix `0`, and with spaces, dashes, dots or brackets between digit
groups. Phone keyboards and autofill also produce different formats. The
unique index on the column could not help, because the strings really were
different.

## Solution
`normalize_phone` in `solution.py` converts every input to **E.164**
(`+<country code><national number>`, digits only) before it is stored or
looked up:
1. Strip separator characters.
2. `+` or `00` means the country code follows; otherwise the number is
   national: drop a leading trunk `0` and add the default country (`91`).
3. Split off a supported country code and check the national number has the
   expected length; anything else raises `InvalidPhoneNumber`, so bad input
   is rejected at signup instead of becoming another account.

`AccountStore.login_or_signup` uses the canonical form as the key, so the
unique index now protects identity. `find_duplicate_accounts` groups existing
rows by canonical number so support can merge the duplicates; rows that
cannot be normalised are left for manual review.

## Trade-offs
- Real numbering plans are far more complex (variable lengths, mobile vs
  landline prefixes, countries without trunk prefixes). Production code
  should use a maintained library such as Google's libphonenumber; this code
  supports only the few countries it lists, on purpose.
- The default country is a guess for national-format input. Use the
  country picker or the device's SIM country when available.
- Merging accounts needs product rules (which address book wins, how to sum
  points) and an audit trail; it is not just a database update.
- Phone numbers get recycled by carriers. Normalisation does not solve
  "new owner of an old number"; that needs re-verification after long
  inactivity.

## Run
```bash
python -m unittest -v test_solution.py
```
