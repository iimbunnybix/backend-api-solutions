import unittest

from solution import (FakeConnectionPool, FakeOrdersTable, OrderRow, PoolExhaustedError,
                      export_orders_csv, naive_export_orders_csv, simulate_slow_downloads)

POOL_SIZE = 4
SLOW_CLIENTS = 3
SMALL_CHUNK = 10


def make_table(order_count: int) -> FakeOrdersTable:
    """A table with order ids 1..order_count."""
    table = FakeOrdersTable()
    for order_id in range(1, order_count + 1):
        table.insert(OrderRow(order_id, f"customer {order_id}", order_id * 100))
    return table


def small_chunk_export(pool: FakeConnectionPool):
    return export_orders_csv(pool, chunk_size=SMALL_CHUNK)


def connections_held_after_each_line(pool: FakeConnectionPool, lines) -> list[int]:
    """Read a whole export, recording pool.in_use while the 'client' holds each line."""
    held = []
    for _line in lines:
        held.append(pool.in_use)
    return held


class ReproduceProblem(unittest.TestCase):
    def test_connection_stays_checked_out_between_client_reads(self):
        pool = FakeConnectionPool(make_table(50), POOL_SIZE)
        held = connections_held_after_each_line(pool, naive_export_orders_csv(pool))
        self.assertTrue(all(count == 1 for count in held))

    def test_a_few_slow_downloads_starve_other_requests(self):
        pool = FakeConnectionPool(make_table(1000), size=SLOW_CLIENTS)
        result = simulate_slow_downloads(naive_export_orders_csv, pool, SLOW_CLIENTS, ticks=100)
        self.assertEqual(result.peak_held_while_clients_wait, SLOW_CLIENTS)
        self.assertEqual(result.failed_checkouts, 100)


class FixChunkedKeysetExport(unittest.TestCase):
    def test_no_connection_is_held_while_the_client_reads(self):
        pool = FakeConnectionPool(make_table(50), POOL_SIZE)
        held = connections_held_after_each_line(
            pool, export_orders_csv(pool, chunk_size=SMALL_CHUNK))
        self.assertTrue(all(count == 0 for count in held))

    def test_slow_downloads_leave_the_pool_free_for_other_requests(self):
        pool = FakeConnectionPool(make_table(1000), size=SLOW_CLIENTS)
        result = simulate_slow_downloads(small_chunk_export, pool, SLOW_CLIENTS, ticks=100)
        self.assertEqual(result.peak_held_while_clients_wait, 0)
        self.assertEqual(result.failed_checkouts, 0)

    def test_output_matches_the_original_export_byte_for_byte(self):
        table = make_table(95)
        table.insert(OrderRow(500, 'Smith, "Jo"', 1))  # needs CSV quoting
        expected = "".join(naive_export_orders_csv(FakeConnectionPool(table, 1)))
        actual = "".join(export_orders_csv(FakeConnectionPool(table, 1), chunk_size=SMALL_CHUNK))
        self.assertEqual(actual, expected)

    def test_exact_multiple_of_chunk_size_exports_every_row_once(self):
        pool = FakeConnectionPool(make_table(SMALL_CHUNK * 3), 1)
        lines = list(export_orders_csv(pool, chunk_size=SMALL_CHUNK))
        self.assertEqual(len(lines), 1 + SMALL_CHUNK * 3)

    def test_empty_table_exports_only_the_header(self):
        pool = FakeConnectionPool(FakeOrdersTable(), 1)
        self.assertEqual(list(export_orders_csv(pool)), ["order_id,customer,total_cents\r\n"])
        self.assertEqual(pool.in_use, 0)

    def test_deleting_an_already_sent_row_does_not_skip_later_rows(self):
        table = make_table(30)
        pool = FakeConnectionPool(table, 1)
        export = export_orders_csv(pool, chunk_size=SMALL_CHUNK)
        first_lines = [next(export) for _ in range(1 + SMALL_CHUNK)]
        # Order 3 was already sent; with OFFSET paging this would shift
        # order 11 into the "already read" range and lose it.
        table.delete(3)
        rest = list(export)
        sent_ids = [int(line.split(",")[0]) for line in first_lines[1:] + rest]
        self.assertEqual(sent_ids, list(range(1, 31)))

    def test_client_disconnect_leaves_nothing_checked_out(self):
        pool = FakeConnectionPool(make_table(50), 1)
        export = export_orders_csv(pool, chunk_size=SMALL_CHUNK)
        next(export)
        next(export)
        export.close()
        self.assertEqual(pool.in_use, 0)

    def test_failed_query_still_returns_the_connection(self):
        pool = FakeConnectionPool(BrokenTable(), 1)
        with self.assertRaises(RuntimeError):
            list(export_orders_csv(pool))
        self.assertEqual(pool.in_use, 0)

    def test_zero_or_negative_chunk_size_is_rejected_immediately(self):
        pool = FakeConnectionPool(make_table(1), 1)
        for bad_size in (0, -5):
            with self.assertRaises(ValueError):
                export_orders_csv(pool, chunk_size=bad_size)

    def test_non_integer_chunk_size_is_rejected(self):
        pool = FakeConnectionPool(make_table(1), 1)
        for bad_size in (2.5, "10", True, None):
            with self.assertRaises(TypeError):
                export_orders_csv(pool, chunk_size=bad_size)


class BrokenTable(FakeOrdersTable):
    """A table whose query fails, like a dropped DB connection mid-export."""

    def rows_in_order(self):
        raise RuntimeError("connection reset by peer")


class FakePoolBehaviour(unittest.TestCase):
    def test_empty_pool_refuses_checkout(self):
        pool = FakeConnectionPool(make_table(1), 1)
        pool.checkout()
        with self.assertRaises(PoolExhaustedError):
            pool.checkout()

    def test_duplicate_order_id_is_refused(self):
        table = make_table(1)
        with self.assertRaises(ValueError):
            table.insert(OrderRow(1, "dup", 0))


if __name__ == "__main__":
    unittest.main()
