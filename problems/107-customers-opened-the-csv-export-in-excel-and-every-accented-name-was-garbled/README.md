# 107 · Customers opened the CSV export in Excel and every accented name was garbled

## Problem
A storefront admin API has an "Export orders (CSV)" button. Merchants
download the file and double-click it, which opens it in Excel. After the
store expanded to Europe, merchants started reporting that customer names
looked like `JosÃ© Ã�lvarez` and `ZoÃ« MÃ¼ller`, Hindi names were
unreadable, and every total began with `â‚¹` instead of `₹`. Some merchants
printed shipping labels straight from the export, so parcels went out with
garbled names; others re-typed names by hand. Developers could not
reproduce it: the file looked perfect in their editors and in `curl` output.

In `sample_orders` (five orders), Excel shows **4 of the 5 customer names**
garbled, and the rupee sign in **all 5** totals. The one name that survives,
"Priya Sharma", is plain ASCII, which is why the feature passed testing with
English test data.

## Root cause
**The bytes were correct UTF-8, but nothing told Excel they were UTF-8.**
A CSV file has no header saying which encoding it uses. When a user opens a
CSV by double-clicking it, Excel on Windows assumes the system's legacy code
page (Windows-1252 on Western-European and many Indian installs) unless the
file starts with a UTF-8 byte order mark (BOM, the bytes `EF BB BF`). Each
non-ASCII character is two to four bytes in UTF-8, and Windows-1252 reads
each byte as its own character: `é` (`C3 A9`) becomes `Ã©`. Editors and
`curl` assume UTF-8, so the file looked fine everywhere except where users
actually opened it. The `Content-Type: text/csv; charset=utf-8` header does
not help: it is lost once the file is saved to disk.

## Solution
`fixed_export` encodes with Python's `"utf-8-sig"` codec, which is UTF-8
with a BOM in front:

1. **Downloads for people get a BOM.** Excel sees the marker, decodes UTF-8
   and hides the BOM, so all 5 names and totals appear exactly as exported.
2. **Machine clients get plain UTF-8** (`export_format="machine"`). Many
   scripts decode with plain UTF-8 and would see the BOM as part of the
   first column name: `naive_import` turns `order_id` into `﻿order_id`,
   and code that looks up `row["order_id"]` breaks.
3. **Our own importer decodes with `"utf-8-sig"`**, which strips a BOM if
   present and is plain UTF-8 otherwise, so files re-uploaded after editing in
   Excel ("CSV UTF-8") and files from scripts both load.

`excel_opens_csv` models Excel's double-click behaviour so the tests can show
the before and after without Excel.

## Trade-offs
- A BOM fixes Excel's double-click path, the common one. Other spreadsheet
  apps (LibreOffice, Google Sheets, Numbers) either ask for the encoding or
  assume UTF-8, and handle the BOM correctly.
- The BOM is a breaking change for anyone already consuming the export with
  a script. That is why the machine format exists; announce the change, or add
  the BOM only for the browser download button.
- Older Excel for Mac versions (2011 and earlier) ignore the BOM. If those
  users matter, offer an `.xlsx` export, which stores text as Unicode
  internally and also avoids Excel's other CSV surprises (leading zeros,
  long numbers turned into dates or scientific notation).
- Exporting in Windows-1252 instead "works" for Western names but cannot
  represent `Ł`, Devanagari or `₹`, so it would lose data rather than fix it.
- This fixes encoding only. Cells starting with `=`, `+`, `-` or `@` are a
  separate security issue (CSV formula injection, security problem 021).

## Run
```bash
python -m unittest -v test_solution.py
```
