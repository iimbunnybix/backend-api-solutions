import gzip
import io
import tracemalloc
import unittest
import zlib

from solution import (GZIP_WBITS, HTTP_BAD_REQUEST, HTTP_OK, HTTP_PAYLOAD_TOO_LARGE,
                      HTTP_UNSUPPORTED_MEDIA_TYPE, MAX_DECOMPRESSED_BYTES, MAX_WIRE_BYTES,
                      READ_CHUNK_BYTES, BodyRejected, handle_ingest, naive_read_body,
                      read_body)

MIB = 1024 * 1024
BOMB_DECOMPRESSED_BYTES = 64 * MIB
# Lower-case header names, as HTTP/2 and most proxies deliver them.
GZIP_HEADERS = {"content-encoding": "gzip"}


def make_gzip_bomb(decompressed_bytes: int) -> bytes:
    """Gzip data that expands to ``decompressed_bytes`` zeros, built 1 MiB at a time."""
    compressor = zlib.compressobj(9, zlib.DEFLATED, GZIP_WBITS)
    zeros = bytes(MIB)
    parts = []
    for _ in range(decompressed_bytes // MIB):
        parts.append(compressor.compress(zeros))
    parts.append(compressor.flush())
    return b"".join(parts)


class CountingStream:
    """A client socket stand-in that remembers how many bytes were read."""

    def __init__(self, data: bytes) -> None:
        self.buffer = io.BytesIO(data)
        self.bytes_read = 0

    def read(self, size: int = -1) -> bytes:
        chunk = self.buffer.read(size)
        self.bytes_read += len(chunk)
        return chunk


def peak_memory_while(function, *args) -> int:
    """Peak bytes allocated by Python while running ``function(*args)``."""
    tracemalloc.start()
    try:
        function(*args)
    except BodyRejected:
        pass
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return peak


BOMB = make_gzip_bomb(BOMB_DECOMPRESSED_BYTES)


class ReproduceProblem(unittest.TestCase):
    def test_bomb_is_far_below_the_wire_limit(self):
        self.assertLess(len(BOMB), MAX_WIRE_BYTES // 10)

    def test_naive_reader_expands_bomb_to_64_mib(self):
        body = naive_read_body(CountingStream(BOMB), GZIP_HEADERS)
        self.assertEqual(BOMB_DECOMPRESSED_BYTES, len(body))

    def test_naive_reader_allocates_memory_for_whole_decompressed_body(self):
        peak = peak_memory_while(naive_read_body, CountingStream(BOMB), GZIP_HEADERS)
        self.assertGreater(peak, BOMB_DECOMPRESSED_BYTES)


class FixWithStreamingDecompressionLimit(unittest.TestCase):
    def test_bomb_is_rejected_with_413(self):
        status, accepted = handle_ingest(CountingStream(BOMB), GZIP_HEADERS)
        self.assertEqual((HTTP_PAYLOAD_TOO_LARGE, 0), (status, accepted))

    def test_bomb_rejection_stays_within_a_few_mib_of_memory(self):
        peak = peak_memory_while(read_body, CountingStream(BOMB), GZIP_HEADERS)
        self.assertLess(peak, 4 * MIB)

    def test_reading_stops_after_the_first_chunk_of_a_bomb(self):
        # 256 MiB of zeros compresses to several 64 KiB wire chunks.
        stream = CountingStream(make_gzip_bomb(256 * MIB))
        with self.assertRaises(BodyRejected):
            read_body(stream, GZIP_HEADERS)
        self.assertEqual(READ_CHUNK_BYTES, stream.bytes_read)

    def test_normal_gzip_json_is_decoded(self):
        payload = b'{"events": [' + b'{"type": "click"},' * 1000 + b'{}]}'
        body = read_body(CountingStream(gzip.compress(payload)), GZIP_HEADERS)
        self.assertEqual(payload, body)

    def test_body_exactly_at_decompressed_limit_is_accepted(self):
        payload = bytes(MAX_DECOMPRESSED_BYTES)
        body = read_body(CountingStream(gzip.compress(payload)), GZIP_HEADERS)
        self.assertEqual(MAX_DECOMPRESSED_BYTES, len(body))

    def test_one_byte_over_decompressed_limit_is_rejected(self):
        payload = bytes(MAX_DECOMPRESSED_BYTES + 1)
        with self.assertRaises(BodyRejected) as caught:
            read_body(CountingStream(gzip.compress(payload)), GZIP_HEADERS)
        self.assertEqual(HTTP_PAYLOAD_TOO_LARGE, caught.exception.status)

    def test_encoding_header_name_and_value_ignore_case(self):
        payload = b'{"ok": true}'
        body = read_body(CountingStream(gzip.compress(payload)), {"Content-Encoding": " GZIP "})
        self.assertEqual(payload, body)

    def test_compressed_body_over_wire_limit_is_rejected(self):
        incompressible = bytes(range(256)) * (MAX_WIRE_BYTES // 256)
        # Pad the wire size past the limit while the decompressed limit is generous.
        wire = gzip.compress(incompressible + b"x" * 1024, compresslevel=0)
        with self.assertRaises(BodyRejected) as caught:
            read_body(CountingStream(wire), GZIP_HEADERS, max_decompressed_bytes=10 * MIB)
        self.assertEqual(HTTP_PAYLOAD_TOO_LARGE, caught.exception.status)


class FixRejectsBadEncodings(unittest.TestCase):
    def test_unknown_encoding_is_rejected_with_415(self):
        status, _ = handle_ingest(CountingStream(b"data"), {"Content-Encoding": "br"})
        self.assertEqual(HTTP_UNSUPPORTED_MEDIA_TYPE, status)

    def test_stacked_gzip_encodings_are_rejected_with_415(self):
        status, _ = handle_ingest(CountingStream(b"data"), {"Content-Encoding": "gzip, gzip"})
        self.assertEqual(HTTP_UNSUPPORTED_MEDIA_TYPE, status)

    def test_corrupt_gzip_is_rejected_with_400(self):
        status, _ = handle_ingest(CountingStream(b"not gzip at all"), GZIP_HEADERS)
        self.assertEqual(HTTP_BAD_REQUEST, status)

    def test_truncated_gzip_is_rejected_with_400(self):
        wire = gzip.compress(b'{"a": 1}' * 100)
        status, _ = handle_ingest(CountingStream(wire[:-10]), GZIP_HEADERS)
        self.assertEqual(HTTP_BAD_REQUEST, status)

    def test_second_gzip_member_after_the_first_is_rejected_with_400(self):
        wire = gzip.compress(b"{}") + gzip.compress(b"{}")
        status, _ = handle_ingest(CountingStream(wire), GZIP_HEADERS)
        self.assertEqual(HTTP_BAD_REQUEST, status)

    def test_plain_body_without_encoding_still_works(self):
        status, accepted = handle_ingest(CountingStream(b'{"ok": true}'), {})
        self.assertEqual((HTTP_OK, 12), (status, accepted))

    def test_plain_body_over_limit_is_rejected_with_413(self):
        status, _ = handle_ingest(CountingStream(bytes(MAX_WIRE_BYTES + 1)), {})
        self.assertEqual(HTTP_PAYLOAD_TOO_LARGE, status)


if __name__ == "__main__":
    unittest.main()
