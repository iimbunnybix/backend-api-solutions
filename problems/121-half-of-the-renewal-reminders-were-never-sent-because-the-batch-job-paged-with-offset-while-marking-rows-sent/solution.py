"""Send every pending reminder even though sending changes which rows are pending.

The nightly job selected `WHERE status = 'pending' ORDER BY id LIMIT 100 OFFSET n`,
sent each page and marked those rows 'sent', then moved OFFSET forward by 100.
Marking a page sent removes it from the filtered result, so the next OFFSET
skips a whole page of rows that are still pending: half the reminders were never
sent. The fix pages by the last id seen (keyset paging), which is unaffected by
rows leaving the filter, and keeps the original version for comparison.
"""
from __future__ import annotations

from dataclasses import dataclass

PENDING = "pending"
SENT = "sent"
PAGE_SIZE = 100


@dataclass
class Reminder:
    """One row of the reminders table."""
    reminder_id: int
    email: str
    status: str = PENDING


class ReminderTable:
    """In-memory stand-in for the reminders table with the two queries the job uses."""

    def __init__(self, reminders: list[Reminder]) -> None:
        self.rows = sorted(reminders, key=lambda row: row.reminder_id)
        self.queries_run = 0

    def pending_page_by_offset(self, offset: int, limit: int) -> list[Reminder]:
        """SELECT ... WHERE status='pending' ORDER BY id LIMIT :limit OFFSET :offset."""
        self.queries_run += 1
        pending = [row for row in self.rows if row.status == PENDING]
        return pending[offset:offset + limit]

    def pending_page_after_id(self, last_id: int, limit: int) -> list[Reminder]:
        """SELECT ... WHERE status='pending' AND id > :last_id ORDER BY id LIMIT :limit."""
        self.queries_run += 1
        page = []
        for row in self.rows:
            if row.status == PENDING and row.reminder_id > last_id:
                page.append(row)
                if len(page) == limit:
                    break
        return page

    def mark_sent(self, reminder_ids: list[int]) -> None:
        """UPDATE reminders SET status='sent' WHERE id IN (...)."""
        wanted = set(reminder_ids)
        for row in self.rows:
            if row.reminder_id in wanted:
                row.status = SENT


class FakeMailer:
    """Records every email it was asked to send."""

    def __init__(self) -> None:
        self.sent_to: list[str] = []

    def send(self, email: str) -> None:
        self.sent_to.append(email)


def send_page(table: ReminderTable, mailer: FakeMailer, page: list[Reminder]) -> None:
    """Send one page of reminders and mark exactly those rows as sent."""
    for reminder in page:
        mailer.send(reminder.email)
    table.mark_sent([reminder.reminder_id for reminder in page])


def original_send_reminders(table: ReminderTable, mailer: FakeMailer,
                            page_size: int = PAGE_SIZE) -> None:
    """Original job: OFFSET grows by one page each loop, but the pending set shrinks."""
    offset = 0
    while True:
        page = table.pending_page_by_offset(offset, page_size)
        if not page:
            return
        send_page(table, mailer, page)
        offset += page_size


def send_reminders(table: ReminderTable, mailer: FakeMailer,
                   page_size: int = PAGE_SIZE) -> None:
    """Fixed job: continue after the last id handled instead of counting rows.

    "id > last_id" names a position in the table that does not move when
    earlier rows change status, so no pending row can be jumped over. It also
    means a row that fails to send (and stays pending) is not retried in an
    endless loop within the same run.
    """
    last_id = 0
    while True:
        page = table.pending_page_after_id(last_id, page_size)
        if not page:
            return
        send_page(table, mailer, page)
        last_id = page[-1].reminder_id


def build_table(reminder_count: int) -> ReminderTable:
    """A table of `reminder_count` pending reminders with ids 1..reminder_count."""
    reminders = []
    for reminder_id in range(1, reminder_count + 1):
        reminders.append(Reminder(reminder_id, f"customer{reminder_id}@example.com"))
    return ReminderTable(reminders)
