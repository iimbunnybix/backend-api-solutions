import unittest
from typing import Iterator

from solution import (DatabaseConnectionLost, IncompleteExportError, export_ndjson,
                      naive_export_csv, naive_save_download, serve_through_proxy,
                      verify_export)

TOTAL_ROWS = 10_000
FAILS_AFTER_ROWS = 6_000
HTTP_OK = 200


def order_rows(total: int, fail_after: int | None = None) -> Iterator[dict]:
    """Rows from the export query; optionally the connection drops mid-way."""
    for order_id in range(1, total + 1):
        if fail_after is not None and order_id > fail_after:
            raise DatabaseConnectionLost("server closed the connection unexpectedly")
        yield {"order_id": order_id, "total_cents": order_id * 100}


def naive_download(fail_after: int | None) -> str:
    """Run the original endpoint and client end to end."""
    chunks = serve_through_proxy(naive_export_csv(order_rows(TOTAL_ROWS, fail_after)))
    return naive_save_download(HTTP_OK, chunks)


def fixed_chunks(total: int = TOTAL_ROWS, fail_after: int | None = None) -> list[str]:
    """What a client receives from the fixed endpoint."""
    return serve_through_proxy(export_ndjson(order_rows(total, fail_after)))


class ReproduceProblem(unittest.TestCase):
    def test_failed_export_is_saved_as_a_successful_file(self):
        saved = naive_download(fail_after=FAILS_AFTER_ROWS)
        data_lines = saved.splitlines()[1:]   # skip the CSV header
        self.assertEqual(len(data_lines), FAILS_AFTER_ROWS)

    def test_truncated_file_ends_on_a_clean_row_so_nothing_looks_wrong(self):
        saved = naive_download(fail_after=FAILS_AFTER_ROWS)
        self.assertTrue(saved.endswith("6000,600000\r\n"))


class FixCompletionTrailer(unittest.TestCase):
    def test_complete_export_is_accepted_with_every_row(self):
        rows = verify_export(HTTP_OK, fixed_chunks())
        self.assertEqual(len(rows), TOTAL_ROWS)
        self.assertEqual(rows[-1], {"order_id": TOTAL_ROWS, "total_cents": TOTAL_ROWS * 100})

    def test_database_failure_is_reported_in_the_body(self):
        chunks = fixed_chunks(fail_after=FAILS_AFTER_ROWS)
        self.assertIn('"type":"error"', chunks[-1])
        with self.assertRaises(IncompleteExportError):
            verify_export(HTTP_OK, chunks)

    def test_stream_cut_between_lines_is_rejected_for_missing_trailer(self):
        chunks = fixed_chunks()[:FAILS_AFTER_ROWS]
        with self.assertRaisesRegex(IncompleteExportError, "no end record after 6000 rows"):
            verify_export(HTTP_OK, chunks)

    def test_stream_cut_inside_a_line_is_rejected(self):
        chunks = fixed_chunks()
        cut_body = "".join(chunks)[:-10]
        with self.assertRaises(IncompleteExportError):
            verify_export(HTTP_OK, [cut_body])

    def test_lost_row_is_caught_by_the_row_count(self):
        chunks = fixed_chunks()
        del chunks[1234]
        with self.assertRaisesRegex(IncompleteExportError, "says 10000 rows, received 9999"):
            verify_export(HTTP_OK, chunks)

    def test_altered_row_is_caught_by_the_checksum(self):
        chunks = fixed_chunks()
        chunks[5] = chunks[5].replace('"total_cents":600', '"total_cents":601')
        with self.assertRaisesRegex(IncompleteExportError, "checksum"):
            verify_export(HTTP_OK, chunks)

    def test_empty_export_still_has_a_trailer(self):
        rows = verify_export(HTTP_OK, fixed_chunks(total=0))
        self.assertEqual(rows, [])

    def test_failure_before_the_first_row_is_reported(self):
        chunks = fixed_chunks(fail_after=0)
        self.assertEqual(len(chunks), 1)
        with self.assertRaisesRegex(IncompleteExportError, "server reported"):
            verify_export(HTTP_OK, chunks)

    def test_non_200_status_is_rejected(self):
        with self.assertRaises(IncompleteExportError):
            verify_export(503, [])


if __name__ == "__main__":
    unittest.main()
