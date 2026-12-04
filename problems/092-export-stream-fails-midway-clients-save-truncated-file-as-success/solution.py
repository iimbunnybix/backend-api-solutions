"""Streaming exports that fail half-way still look like a successful download.

A reporting API streams large exports row by row so it never holds the whole
file in memory. The status line ``200 OK`` and the headers go out with the
first row, so when the database connection drops at row 6,000 of 10,000 the
server can no longer change the status; it just stops writing. The proxy in
front ends the response cleanly and the client saves a truncated CSV as if it
were complete.

The fix makes completeness part of the body: every line is a JSON record, a
failure is reported in-band as an ``error`` record, and a successful export
ends with an ``end`` record holding the row count and a SHA-256 of the rows.
The client accepts the file only if that trailer is present and matches.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from typing import Iterable, Iterator

RECORD_ROW = "row"
RECORD_ERROR = "error"
RECORD_END = "end"


class DatabaseConnectionLost(Exception):
    """The export query died while rows were still being read."""


class IncompleteExportError(Exception):
    """The client could not prove the export it received is complete."""


# --- Server side --------------------------------------------------------------

def naive_export_csv(rows: Iterable[dict]) -> Iterator[str]:
    """Original endpoint body: plain CSV lines, nothing marks the end."""
    first = True
    for row in rows:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(row))
        if first:
            writer.writeheader()
            first = False
        writer.writerow(row)
        yield buffer.getvalue()


def _json_line(record: dict) -> str:
    """One NDJSON line with a fixed key order, so the checksum is stable."""
    return json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"


def export_ndjson(rows: Iterable[dict]) -> Iterator[str]:
    """Fixed endpoint body: row records, then an end (or error) record."""
    digest = hashlib.sha256()
    row_count = 0
    try:
        for row in rows:
            line = _json_line({"type": RECORD_ROW, "data": row})
            # The checksum covers exactly the bytes the client will hash.
            digest.update(line.encode("utf-8"))
            row_count += 1
            yield line
    except DatabaseConnectionLost:
        # Status 200 is already on the wire; the only way left to say
        # "this failed" is inside the body. Keep internal details out of it.
        yield _json_line({"type": RECORD_ERROR, "message": "export failed, retry",
                          "rows_sent": row_count})
        return
    yield _json_line({"type": RECORD_END, "row_count": row_count,
                      "sha256": digest.hexdigest()})


# --- What reaches the client --------------------------------------------------

def serve_through_proxy(body: Iterator[str]) -> list[str]:
    """Collect the chunks a client receives.

    If the body generator raises, the app server stops writing and the proxy
    ends the response normally, so the client just sees fewer lines.
    """
    received: list[str] = []
    try:
        for chunk in body:
            received.append(chunk)
    except DatabaseConnectionLost:
        pass
    return received


def naive_save_download(status: int, chunks: list[str]) -> str:
    """Original client: a 200 means the file is complete."""
    if status != 200:
        raise IncompleteExportError(f"HTTP {status}")
    return "".join(chunks)


# --- Fixed client -------------------------------------------------------------

def _parse_line(line: str) -> dict:
    """Decode one NDJSON line; a cut-off line is not valid JSON."""
    try:
        return json.loads(line)
    except json.JSONDecodeError as error:
        raise IncompleteExportError("export ends with a partial line") from error


def verify_export(status: int, chunks: list[str]) -> list[dict]:
    """Return the rows only if the stream proves it is complete."""
    if status != 200:
        raise IncompleteExportError(f"HTTP {status}")
    lines = "".join(chunks).splitlines(keepends=True)
    digest = hashlib.sha256()
    rows: list[dict] = []
    for line in lines:
        record = _parse_line(line)
        if record.get("type") == RECORD_ROW:
            digest.update(line.encode("utf-8"))
            rows.append(record["data"])
        elif record.get("type") == RECORD_ERROR:
            raise IncompleteExportError(f"server reported: {record['message']}")
        elif record.get("type") == RECORD_END:
            _check_trailer(record, len(rows), digest.hexdigest())
            return rows
    # No trailer: the stream was cut before the server could finish.
    raise IncompleteExportError(f"no end record after {len(rows)} rows")


def _check_trailer(trailer: dict, row_count: int, sha256_hex: str) -> None:
    """The end record must agree with what was actually received."""
    if trailer["row_count"] != row_count:
        raise IncompleteExportError(
            f"end record says {trailer['row_count']} rows, received {row_count}")
    if trailer["sha256"] != sha256_hex:
        raise IncompleteExportError("checksum mismatch: rows were altered or lost")
