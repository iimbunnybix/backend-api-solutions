import unittest

from solution import (PENDING, FakeMailer, Reminder, ReminderTable, build_table,
                      original_send_reminders, send_reminders)

REMINDERS = 1_000


def still_pending(table: ReminderTable) -> int:
    return sum(1 for row in table.rows if row.status == PENDING)


class ReproduceProblem(unittest.TestCase):
    def test_offset_paging_sends_only_half_of_the_reminders(self):
        table = build_table(REMINDERS)
        mailer = FakeMailer()
        original_send_reminders(table, mailer)
        self.assertEqual(len(mailer.sent_to), 500)
        self.assertEqual(still_pending(table), 500)

    def test_the_skipped_rows_are_every_second_page(self):
        table = build_table(400)
        mailer = FakeMailer()
        original_send_reminders(table, mailer)
        self.assertIn("customer1@example.com", mailer.sent_to)
        self.assertNotIn("customer101@example.com", mailer.sent_to)
        self.assertIn("customer201@example.com", mailer.sent_to)


class FixKeysetPaging(unittest.TestCase):
    def test_every_reminder_is_sent_exactly_once(self):
        table = build_table(REMINDERS)
        mailer = FakeMailer()
        send_reminders(table, mailer)
        self.assertEqual(len(mailer.sent_to), REMINDERS)
        self.assertEqual(len(set(mailer.sent_to)), REMINDERS)
        self.assertEqual(still_pending(table), 0)

    def test_count_that_is_not_a_multiple_of_the_page_size(self):
        table = build_table(250)
        mailer = FakeMailer()
        send_reminders(table, mailer)
        self.assertEqual(len(mailer.sent_to), 250)

    def test_rows_already_sent_are_skipped(self):
        table = ReminderTable([Reminder(1, "a@example.com", "sent"),
                               Reminder(2, "b@example.com"),
                               Reminder(5, "c@example.com")])
        mailer = FakeMailer()
        send_reminders(table, mailer, page_size=1)
        self.assertEqual(mailer.sent_to, ["b@example.com", "c@example.com"])

    def test_gaps_in_ids_do_not_skip_rows(self):
        table = ReminderTable([Reminder(reminder_id, f"u{reminder_id}@example.com")
                               for reminder_id in (3, 50, 51, 900)])
        mailer = FakeMailer()
        send_reminders(table, mailer, page_size=2)
        self.assertEqual(len(mailer.sent_to), 4)

    def test_empty_table_runs_one_query_and_sends_nothing(self):
        table = build_table(0)
        mailer = FakeMailer()
        send_reminders(table, mailer)
        self.assertEqual(mailer.sent_to, [])
        self.assertEqual(table.queries_run, 1)

    def test_query_count_is_pages_plus_one(self):
        table = build_table(REMINDERS)
        send_reminders(table, FakeMailer())
        self.assertEqual(table.queries_run, 11)


if __name__ == "__main__":
    unittest.main()
