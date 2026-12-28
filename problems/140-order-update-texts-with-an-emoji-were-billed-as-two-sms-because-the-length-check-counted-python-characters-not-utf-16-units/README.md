# 140 · Order-update texts with an emoji were billed as two SMS, because the length check counted Python characters, not UTF-16 units

## Problem
A grocery delivery app sends 1.5 million order-status SMS a day ("📦 Your order is on
the way 🚚 …"). Marketing added the emoji, and the notification service kept costs down
by trimming every Unicode message to 70 characters, the size of one UCS-2 SMS. The next
invoice from the SMS provider was almost double: most emoji messages were billed as two
segments, and on some phones they arrived as two separate texts.

## Root cause
A text containing any character outside the GSM 7-bit alphabet is sent in UCS-2/UTF-16,
where one segment holds **70 UTF-16 code units** (67 per part when a message is split).
Emoji such as 📦 and 🚚 lie outside the Basic Multilingual Plane and take **two** code
units (a surrogate pair). Python's `len()` and slicing count code points, so `text[:70]`
kept 70 code points that were **72 units** long — two units too many — and the carrier
split the message into two billed parts.

A tempting "fix", slicing the UTF-16 bytes at 140, has a second bug: it can cut a
surrogate pair in half, and the phone shows a replacement character instead of the
emoji.

## Solution
- `utf16_units()` measures text the way the carrier does (UTF-16 bytes / 2).
- `sms_segments()` picks the encoding (GSM-7 for a conservative set of plain characters,
  otherwise UCS-2) and applies the real limits: 160/153 GSM characters or 70/67 UCS-2
  units for single/concatenated messages.
- `trim_to_utf16_units()` walks whole code points and stops before the one that would not
  fit, so an emoji is kept whole or dropped, never split.
- `fit_one_segment()` leaves short messages alone and trims long ones to 69 units plus
  "…". Plain GSM messages are cut to 157 characters plus "...", because a "…" would itself
  switch the message to UCS-2 and shrink the limit to 70.

## Trade-offs
- `GSM_SAFE_CHARACTERS` is a deliberately small subset of GSM 03.38. Characters such as
  `[`, `€` or `{` are valid GSM but take two septets (escape + char); treating them as
  UCS-2 here only costs room, never money. A full GSM table is better at scale.
- Trimming by code point can still split a multi-code-point emoji (👨‍👩‍👧 is several code
  points joined by zero-width joiners) into its parts. Trimming on grapheme clusters
  needs the Unicode segmentation rules, which the standard library lacks.
- The cheapest fix is often editorial: drop the emoji from transactional SMS, or keep the
  template short enough that the variable parts can never push it over a segment.
- The same unit mismatch appears with any JavaScript/Java/Kotlin client, which count
  UTF-16 units: a "max 30 characters" rule must say which unit it means.

## Run
```bash
python -m unittest -v test_solution.py
```
