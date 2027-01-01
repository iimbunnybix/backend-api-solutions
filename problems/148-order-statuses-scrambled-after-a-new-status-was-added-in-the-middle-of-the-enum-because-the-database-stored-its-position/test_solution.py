import sqlite3
import unittest

from solution import (STATUSES_AFTER_RELEASE, STATUSES_BEFORE_RELEASE, NamedOrderStore,
                      PositionalOrderStore, UnknownStatusCode, decode_status, migrate_positional_rows)

ORDERS_BEFORE_RELEASE = {1: "created", 2: "paid", 3: "shipped", 4: "delivered", 5: "cancelled"}


def database_written_before_release() -> sqlite3.Connection:
    """A database whose rows were written by the old code with the old status list."""
    connection = sqlite3.connect(":memory:")
    old_store = PositionalOrderStore(connection, STATUSES_BEFORE_RELEASE)
    for order_id, status in ORDERS_BEFORE_RELEASE.items():
        old_store.save(order_id, status)
    return connection


class ReproduceProblem(unittest.TestCase):
    def setUp(self):
        self.new_code = PositionalOrderStore(database_written_before_release(), STATUSES_AFTER_RELEASE)

    def test_paid_order_reads_as_payment_pending_after_release(self):
        self.assertEqual(self.new_code.status_of(2), "payment_pending")

    def test_shipped_order_reads_as_paid_and_would_ship_again(self):
        self.assertEqual(self.new_code.status_of(3), "paid")

    def test_cancelled_order_reads_as_delivered(self):
        self.assertEqual(self.new_code.status_of(5), "delivered")

    def test_only_the_first_status_survives(self):
        changed = [order_id for order_id, status in ORDERS_BEFORE_RELEASE.items()
                   if self.new_code.status_of(order_id) != status]
        self.assertEqual(changed, [2, 3, 4, 5])


class FixStoresStableCodes(unittest.TestCase):
    def setUp(self):
        self.store = NamedOrderStore(sqlite3.connect(":memory:"))

    def test_status_round_trips_by_name(self):
        self.store.save(7, "shipped")
        self.assertEqual(self.store.status_of(7), "shipped")

    def test_new_status_can_be_added_without_changing_old_rows(self):
        self.store.save(1, "paid")
        self.store.save(2, "payment_pending")
        self.assertEqual(self.store.status_of(1), "paid")

    def test_saving_unknown_status_is_refused(self):
        with self.assertRaises(UnknownStatusCode):
            self.store.save(1, "shiped")

    def test_database_check_constraint_blocks_bad_codes_written_directly(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.connection.execute("INSERT INTO orders_v2 VALUES (9, 'lost')")

    def test_reading_unknown_code_fails_instead_of_guessing(self):
        with self.assertRaises(UnknownStatusCode):
            decode_status("returned")


class FixMigratesOldRows(unittest.TestCase):
    def setUp(self):
        self.connection = database_written_before_release()
        self.store = NamedOrderStore(self.connection)

    def test_migration_with_old_list_keeps_every_status(self):
        migrate_positional_rows(self.connection, STATUSES_BEFORE_RELEASE)
        for order_id, status in ORDERS_BEFORE_RELEASE.items():
            self.assertEqual(self.store.status_of(order_id), status)

    def test_migration_reports_how_many_rows_it_copied(self):
        self.assertEqual(migrate_positional_rows(self.connection, STATUSES_BEFORE_RELEASE), 5)

    def test_position_outside_old_list_stops_the_migration(self):
        self.connection.execute("INSERT INTO orders VALUES (99, 12)")
        with self.assertRaises(UnknownStatusCode):
            migrate_positional_rows(self.connection, STATUSES_BEFORE_RELEASE)


if __name__ == "__main__":
    unittest.main()
