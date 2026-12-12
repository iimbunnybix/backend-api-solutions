"""CSV export that Excel opens with the right characters.

The order-export endpoint wrote CSV as plain UTF-8. When a user double-clicks
such a file, Excel on Windows does not guess UTF-8: without a byte order mark
(BOM) it decodes the bytes with the legacy Windows-1252 code page, so "José"
shows as "JosÃ©" and "₹" as "â‚¹". The fix writes the "utf-8-sig" encoding
(UTF-8 with a BOM) for human downloads, keeps plain UTF-8 for machine clients,
and makes our own CSV import strip a BOM so round trips still work.
"""
from __future__ import annotations

import csv
import io

# The three bytes Excel looks for to switch to UTF-8.
UTF8_BOM = b"\xef\xbb\xbf"
# What Excel uses for a BOM-less CSV on a Western-European Windows install.
EXCEL_FALLBACK_ENCODING = "cp1252"
# The BOM as a character, which is what a BOM-unaware UTF-8 reader sees.
BOM_CHARACTER = "﻿"

EXPORT_COLUMNS = ["order_id", "customer_name", "city", "total"]

FORMAT_EXCEL = "excel"
FORMAT_MACHINE = "machine"


def rows_to_csv_text(rows: list[dict[str, str]]) -> str:
    """Render rows as CSV text with Windows line endings, as csv does by default."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=EXPORT_COLUMNS)
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


def naive_export(rows: list[dict[str, str]]) -> bytes:
    """Original endpoint: UTF-8 bytes with no hint of which encoding they use."""
    return rows_to_csv_text(rows).encode("utf-8")


def fixed_export(rows: list[dict[str, str]], export_format: str = FORMAT_EXCEL) -> bytes:
    """Export with a BOM for people (Excel) and without one for scripts.

    "utf-8-sig" is still valid UTF-8; the BOM is only a marker. Scripts and
    other APIs often treat it as part of the first column name, so machine
    clients keep getting plain UTF-8.
    """
    if export_format == FORMAT_MACHINE:
        return rows_to_csv_text(rows).encode("utf-8")
    if export_format == FORMAT_EXCEL:
        return rows_to_csv_text(rows).encode("utf-8-sig")
    raise ValueError(f"unknown export format: {export_format!r}")


def excel_opens_csv(data: bytes) -> list[list[str]]:
    """Model how Excel decodes a double-clicked CSV file.

    With a UTF-8 BOM it reads UTF-8 and hides the BOM. Without one it uses the
    Windows-1252 code page; the five byte values that code page leaves
    undefined become replacement characters instead of failing.
    """
    if data.startswith(UTF8_BOM):
        text = data.decode("utf-8-sig")
    else:
        text = data.decode(EXCEL_FALLBACK_ENCODING, errors="replace")
    return list(csv.reader(io.StringIO(text, newline="")))


def naive_import(data: bytes) -> list[dict[str, str]]:
    """Original importer: plain UTF-8 decode, so a BOM sticks to the first header."""
    text = data.decode("utf-8")
    return list(csv.DictReader(io.StringIO(text, newline="")))


def fixed_import(data: bytes) -> list[dict[str, str]]:
    """Importer that accepts files with or without a BOM.

    "utf-8-sig" removes a leading BOM if present and is plain UTF-8 otherwise,
    so files re-saved by Excel ("CSV UTF-8") and files from scripts both work.
    """
    text = data.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text, newline="")))


def garbled_names(rows: list[dict[str, str]], opened: list[list[str]]) -> list[str]:
    """Customer names that Excel shows differently from what we exported."""
    name_column = EXPORT_COLUMNS.index("customer_name")
    garbled = []
    # opened[0] is the header row, so data row N is opened[N + 1].
    for index, row in enumerate(rows):
        shown = opened[index + 1][name_column]
        if shown != row["customer_name"]:
            garbled.append(shown)
    return garbled


def sample_orders() -> list[dict[str, str]]:
    """Orders from a store with customers across India and Europe."""
    return [
        {"order_id": "1001", "customer_name": "José Álvarez", "city": "Madrid", "total": "₹4,999"},
        {"order_id": "1002", "customer_name": "Priya Sharma", "city": "Pune", "total": "₹1,250"},
        {"order_id": "1003", "customer_name": "Zoë Müller", "city": "Zürich", "total": "₹12,400"},
        {"order_id": "1004", "customer_name": "Łukasz Nowak", "city": "Kraków", "total": "₹899"},
        {"order_id": "1005", "customer_name": "प्रिया शर्मा", "city": "पुणे", "total": "₹2,100"},
    ]


if __name__ == "__main__":
    orders = sample_orders()
    for label, data in (("naive", naive_export(orders)), ("fixed", fixed_export(orders))):
        opened = excel_opens_csv(data)
        print(label, garbled_names(orders, opened))
