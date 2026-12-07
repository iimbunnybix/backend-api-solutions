"""Gzip request bodies that bypass the request-size limit ("gzip bombs").

The ingest API accepted ``Content-Encoding: gzip`` and enforced its 1 MiB
limit on the bytes that came over the wire, then called ``gzip.decompress``
on the whole body. Gzip shrinks long runs of zeros about 1000 times, so a
request of about 1 MiB could expand to about 1 GiB in memory and OOM-kill
the worker.

The fix decompresses in small steps with ``zlib.decompressobj`` and counts
the *decompressed* bytes, stopping with 413 as soon as they pass the limit.
Unknown encodings get 415, and broken or truncated gzip data gets 400.
"""
from __future__ import annotations

import gzip
import zlib
from typing import Protocol

MAX_WIRE_BYTES = 1 * 1024 * 1024           # what the client may send
MAX_DECOMPRESSED_BYTES = 1 * 1024 * 1024   # what the handler may hold after decoding
READ_CHUNK_BYTES = 64 * 1024
# zlib only reads the gzip header and trailer when wbits is 16 + window size.
GZIP_WBITS = 16 + zlib.MAX_WBITS
SUPPORTED_ENCODINGS = ("identity", "gzip")

HTTP_OK = 200
HTTP_BAD_REQUEST = 400
HTTP_PAYLOAD_TOO_LARGE = 413
HTTP_UNSUPPORTED_MEDIA_TYPE = 415


class Stream(Protocol):
    """Anything with a ``read(size)`` method, like a socket file."""

    def read(self, size: int = -1) -> bytes: ...


class BodyRejected(Exception):
    """The request body cannot be accepted; ``status`` is the HTTP code."""

    def __init__(self, status: int, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason


def read_wire_body(stream: Stream, max_bytes: int = MAX_WIRE_BYTES) -> bytes:
    """Read the raw (still encoded) body in chunks, 413 once over ``max_bytes``.

    This is the limit problem 018 added; it is still needed so a client
    cannot send gigabytes of *compressed* data either.
    """
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = stream.read(READ_CHUNK_BYTES)
        if not chunk:
            return b"".join(chunks)
        total += len(chunk)
        if total > max_bytes:
            raise BodyRejected(HTTP_PAYLOAD_TOO_LARGE, "request body too large")
        chunks.append(chunk)


def naive_read_body(stream: Stream, headers: dict[str, str]) -> bytes:
    """Original reader: limits the wire bytes, then decompresses everything."""
    raw_body = read_wire_body(stream)
    if headers.get("content-encoding", "").strip().lower() == "gzip":
        # The whole decompressed body is built in memory before anyone
        # looks at its size.
        return gzip.decompress(raw_body)
    return raw_body


def content_encoding(headers: dict[str, str]) -> str:
    """The request's Content-Encoding, lower-cased; 415 if we cannot decode it.

    A list such as ``gzip, gzip`` is rejected too: allowing it would let a
    client nest bombs, and no normal client sends it.
    """
    encoding = "identity"
    for name, value in headers.items():
        if name.lower() == "content-encoding":
            encoding = value.strip().lower() or "identity"
    if encoding not in SUPPORTED_ENCODINGS:
        raise BodyRejected(HTTP_UNSUPPORTED_MEDIA_TYPE,
                           f"unsupported Content-Encoding: {encoding}")
    return encoding


def decompress_chunk(decompressor: zlib._Decompress, data: bytes, room_left: int,
                     output: list[bytes]) -> int:
    """Decompress ``data`` into ``output`` without producing much more than allowed.

    ``max_length`` makes zlib stop after ``room_left + 1`` bytes; the input
    it has not used yet is kept in ``unconsumed_tail``, and we only feed it
    again while there is room. One byte over the limit is enough to know
    the body is too large. Returns how many bytes were produced.
    """
    produced = 0
    pending = data
    while pending and not decompressor.eof:
        piece = decompressor.decompress(pending, room_left - produced + 1)
        produced += len(piece)
        output.append(piece)
        if produced > room_left:
            raise BodyRejected(HTTP_PAYLOAD_TOO_LARGE, "decompressed body too large")
        pending = decompressor.unconsumed_tail
    return produced


def finish_gzip(decompressor: zlib._Decompress) -> None:
    """400 if the gzip stream was cut short or followed by extra bytes."""
    if not decompressor.eof:
        raise BodyRejected(HTTP_BAD_REQUEST, "truncated gzip body")
    if decompressor.unused_data:
        # Extra gzip members or junk after the trailer: refuse rather than
        # silently ignore or decode data we never counted.
        raise BodyRejected(HTTP_BAD_REQUEST, "unexpected data after gzip body")


def read_gzip_body(stream: Stream, max_wire_bytes: int, max_decompressed_bytes: int) -> bytes:
    """Stream-decompress a gzip body, enforcing both size limits as it goes."""
    decompressor = zlib.decompressobj(GZIP_WBITS)
    output: list[bytes] = []
    wire_total = 0
    decompressed_total = 0
    while True:
        chunk = stream.read(READ_CHUNK_BYTES)
        if not chunk:
            break
        wire_total += len(chunk)
        if wire_total > max_wire_bytes:
            raise BodyRejected(HTTP_PAYLOAD_TOO_LARGE, "request body too large")
        if decompressor.eof:
            raise BodyRejected(HTTP_BAD_REQUEST, "unexpected data after gzip body")
        try:
            decompressed_total += decompress_chunk(
                decompressor, chunk, max_decompressed_bytes - decompressed_total, output)
        except zlib.error as error:
            raise BodyRejected(HTTP_BAD_REQUEST, f"invalid gzip body: {error}") from error
    finish_gzip(decompressor)
    return b"".join(output)


def read_body(stream: Stream, headers: dict[str, str],
              max_wire_bytes: int = MAX_WIRE_BYTES,
              max_decompressed_bytes: int = MAX_DECOMPRESSED_BYTES) -> bytes:
    """Fixed reader: limits what is sent *and* what it expands to."""
    encoding = content_encoding(headers)
    if encoding == "gzip":
        return read_gzip_body(stream, max_wire_bytes, max_decompressed_bytes)
    # Without an encoding the wire bytes are the body, so one limit is
    # enough; use the smaller of the two so neither is exceeded.
    return read_wire_body(stream, min(max_wire_bytes, max_decompressed_bytes))


def handle_ingest(stream: Stream, headers: dict[str, str]) -> tuple[int, int]:
    """The endpoint: returns (HTTP status, number of body bytes accepted)."""
    try:
        body = read_body(stream, headers)
    except BodyRejected as rejection:
        return rejection.status, 0
    return HTTP_OK, len(body)
