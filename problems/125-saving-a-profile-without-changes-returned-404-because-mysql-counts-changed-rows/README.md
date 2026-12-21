# 125 · Customers who pressed "Save" without changing anything were told their profile does not exist

## Problem
The account page of a shop sends `PUT /profile` when a customer presses "Save". Some
customers got the message "Profile not found" on a page that was showing their profile at
that moment. Support could not reproduce it, because support staff always changed something
before saving.

The mobile app was hit harder. It repeats a save when the first answer gets lost on a bad
connection. The first save worked, the repeat got `404 Not Found`, and the app logged the
customer out because it took the 404 to mean that the account had been deleted.

## Root cause
The handler ran `UPDATE ... WHERE id = ?` and answered 404 when the database reported 0
affected rows. By default, MySQL counts the rows that were **changed**, not the rows that
were **found**. Writing the values that are already stored changes nothing, so the count is
0, exactly as for a customer who does not exist.

The same code works on PostgreSQL and SQLite, which count the rows found. It also works on
MySQL connections opened with the `CLIENT_FOUND_ROWS` flag, which some drivers and
frameworks set and others do not. So a driver change can start or stop this bug.

## Solution
- `save_profile` does not use the row count to decide whether the customer exists. It reads
  the row after the update and answers 404 only if the row is not there.
- The answer contains the complete stored profile, so a repeated save gets the same answer as
  the first one. That is what clients expect from `PUT`.

The tests run the handler with both ways of counting and get the same result.

## Trade-offs
- One more query per save, by primary key. To avoid it, do the lookup only when the count is
  0, or set `CLIENT_FOUND_ROWS` on every connection.
- If you choose the flag, add a start-up test for it. Nothing in the code shows that the
  handler depends on it.
- Code that uses the count for optimistic locking (`WHERE id = ? AND version = ?`) is safe,
  because the update also raises the version and so always changes the row.
- Another request can delete the row between the update and the read. The 404 is correct then.

## Run
```bash
python -m unittest -v test_solution.py
```
