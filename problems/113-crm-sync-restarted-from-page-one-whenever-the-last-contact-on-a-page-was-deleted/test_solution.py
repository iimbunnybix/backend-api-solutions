import unittest
from typing import Callable

from solution import (Contact, ContactTable, InvalidCursor, Page, decode_cursor, encode_cursor,
                      list_contacts, naive_list_contacts)

CONTACT_COUNT = 1_000
PAGE_SIZE = 100
ListFunction = Callable[[ContactTable, str | None, int], Page]


def make_table(count: int = CONTACT_COUNT) -> ContactTable:
    """Contacts 1..count; every two neighbours share a created_at to exercise tie-breaking."""
    table = ContactTable()
    for contact_id in range(1, count + 1):
        table.add(Contact(contact_id, created_at=contact_id // 2))
    return table


def sync_all(table: ContactTable, list_page: ListFunction, delete_after_page: int) -> list[int]:
    """Read every page; delete the last contact of one page before asking for the next."""
    received = []
    cursor = None
    page_number = 0
    while True:
        page = list_page(table, cursor, PAGE_SIZE)
        page_number += 1
        for contact in page.contacts:
            received.append(contact.contact_id)
        if page.next_cursor is None:
            return received
        if page_number == delete_after_page:
            table.delete(page.contacts[-1].contact_id)
        cursor = page.next_cursor


class ReproduceProblem(unittest.TestCase):
    def test_deleting_the_cursor_row_returns_page_one_again(self):
        table = make_table()
        first = naive_list_contacts(table, None, PAGE_SIZE)
        table.delete(first.contacts[-1].contact_id)
        second = naive_list_contacts(table, first.next_cursor, PAGE_SIZE)
        self.assertEqual(second.contacts[0].contact_id, 1)

    def test_one_deletion_after_page_nine_makes_the_sync_read_1899_contacts(self):
        received = sync_all(make_table(), naive_list_contacts, delete_after_page=9)
        self.assertEqual(len(received), 1_899)
        self.assertEqual(len(set(received)), 1_000)


class FixPositionCursor(unittest.TestCase):
    def test_sync_reads_every_contact_once_despite_the_deletion(self):
        received = sync_all(make_table(), list_contacts, delete_after_page=9)
        self.assertEqual(received, list(range(1, CONTACT_COUNT + 1)))

    def test_page_continues_after_the_deleted_row(self):
        table = make_table()
        first = list_contacts(table, None, PAGE_SIZE)
        table.delete(first.contacts[-1].contact_id)
        second = list_contacts(table, first.next_cursor, PAGE_SIZE)
        self.assertEqual(second.contacts[0].contact_id, PAGE_SIZE + 1)

    def test_deleting_all_remaining_rows_gives_an_empty_last_page(self):
        table = make_table(count=3)
        first = list_contacts(table, None, 2)
        table.delete(3)
        self.assertEqual(list_contacts(table, first.next_cursor, 2), Page([], None))

    def test_exactly_full_last_page_has_no_next_cursor(self):
        self.assertIsNone(list_contacts(make_table(count=5), None, 5).next_cursor)

    def test_empty_table_returns_an_empty_page(self):
        self.assertEqual(list_contacts(ContactTable(), None, PAGE_SIZE), Page([], None))


class FixInvalidCursor(unittest.TestCase):
    def test_cursor_round_trips(self):
        self.assertEqual(decode_cursor(encode_cursor(Contact(7, 99))), (99, 7))

    def test_unreadable_cursors_are_rejected_instead_of_returning_page_one(self):
        wrong_type = encode_cursor(Contact("seven", 99))
        for bad_cursor in ("", "not-a-cursor", "é", "MTIz", wrong_type):
            with self.subTest(cursor=bad_cursor), self.assertRaises(InvalidCursor):
                list_contacts(make_table(count=5), bad_cursor, 2)


if __name__ == "__main__":
    unittest.main()
