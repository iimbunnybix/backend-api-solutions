"""Saving a profile without changing anything returned "404 Not Found".

The API used the row count of its UPDATE statement to decide whether the
profile exists. MySQL reports *changed* rows by default, not matched rows, so
writing the values that are already stored reports 0 and the API answered 404
for a customer who does exist. This version treats 0 as "nothing changed or
not there" and looks the row up before answering 404.
"""
from __future__ import annotations

from dataclasses import dataclass

STATUS_OK = 200
STATUS_NOT_FOUND = 404


@dataclass
class Response:
    """A minimal HTTP response."""

    status: int
    body: dict[str, str]


class ProfileTable:
    """A stand-in for a MySQL table, including how it counts updated rows."""

    def __init__(self, rows: dict[int, dict[str, str]], count_matched_rows: bool = False) -> None:
        self.rows = rows
        # MySQL's CLIENT_FOUND_ROWS connection flag: count matched rows instead.
        self.count_matched_rows = count_matched_rows

    def update(self, customer_id: int, new_values: dict[str, str]) -> int:
        """Run "UPDATE ... WHERE id = ?" and return the affected-row count."""
        row = self.rows.get(customer_id)
        if row is None:
            return 0
        row_before = dict(row)
        row.update(new_values)
        if self.count_matched_rows:
            return 1
        # Default behaviour: a row that already had these values is not counted.
        return 1 if row != row_before else 0

    def select(self, customer_id: int) -> dict[str, str] | None:
        """Run "SELECT ... WHERE id = ?"."""
        row = self.rows.get(customer_id)
        return None if row is None else dict(row)


def naive_save_profile(table: ProfileTable, customer_id: int,
                       new_values: dict[str, str]) -> Response:
    """Original handler: reads "0 rows affected" as "this customer does not exist"."""
    affected_rows = table.update(customer_id, new_values)
    if affected_rows == 0:
        return Response(STATUS_NOT_FOUND, {"error": "profile not found"})
    return Response(STATUS_OK, new_values)


def save_profile(table: ProfileTable, customer_id: int,
                 new_values: dict[str, str]) -> Response:
    """Fixed handler: 404 only when a lookup confirms the row is missing."""
    table.update(customer_id, new_values)
    # The count cannot tell "unchanged" from "missing", so read the row back.
    # This also gives the client the complete stored profile.
    stored_profile = table.select(customer_id)
    if stored_profile is None:
        return Response(STATUS_NOT_FOUND, {"error": "profile not found"})
    return Response(STATUS_OK, stored_profile)
