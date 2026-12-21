import unittest

from solution import (
    STATUS_NOT_FOUND,
    STATUS_OK,
    ProfileTable,
    naive_save_profile,
    save_profile,
)

CUSTOMER_ID = 7
UNKNOWN_CUSTOMER_ID = 99
SAVED_PROFILE = {"name": "Asha Rao", "city": "Pune"}


def make_table(count_matched_rows: bool = False) -> ProfileTable:
    """A table with one customer."""
    return ProfileTable({CUSTOMER_ID: dict(SAVED_PROFILE)}, count_matched_rows)


class ReproduceProblem(unittest.TestCase):
    def test_saving_an_unchanged_profile_returns_404(self):
        response = naive_save_profile(make_table(), CUSTOMER_ID, SAVED_PROFILE)
        self.assertEqual(response.status, STATUS_NOT_FOUND)

    def test_retry_of_a_successful_save_returns_404(self):
        table = make_table()
        first = naive_save_profile(table, CUSTOMER_ID, {"city": "Mumbai"})
        retry = naive_save_profile(table, CUSTOMER_ID, {"city": "Mumbai"})
        self.assertEqual((first.status, retry.status), (STATUS_OK, STATUS_NOT_FOUND))

    def test_same_code_works_when_the_connection_counts_matched_rows(self):
        table = make_table(count_matched_rows=True)
        response = naive_save_profile(table, CUSTOMER_ID, SAVED_PROFILE)
        self.assertEqual(response.status, STATUS_OK)


class FixLooksUpTheRow(unittest.TestCase):
    def test_saving_an_unchanged_profile_succeeds(self):
        response = save_profile(make_table(), CUSTOMER_ID, SAVED_PROFILE)
        self.assertEqual(response.status, STATUS_OK)

    def test_retry_gets_the_same_answer_as_the_first_save(self):
        table = make_table()
        first = save_profile(table, CUSTOMER_ID, {"city": "Mumbai"})
        retry = save_profile(table, CUSTOMER_ID, {"city": "Mumbai"})
        self.assertEqual(first, retry)

    def test_changed_value_is_stored_and_other_fields_are_kept(self):
        table = make_table()
        response = save_profile(table, CUSTOMER_ID, {"city": "Mumbai"})
        self.assertEqual(response.body, {"name": "Asha Rao", "city": "Mumbai"})
        self.assertEqual(table.select(CUSTOMER_ID), response.body)

    def test_unknown_customer_still_gets_404(self):
        table = make_table()
        response = save_profile(table, UNKNOWN_CUSTOMER_ID, SAVED_PROFILE)
        self.assertEqual(response.status, STATUS_NOT_FOUND)
        self.assertIsNone(table.select(UNKNOWN_CUSTOMER_ID))

    def test_answer_does_not_depend_on_how_the_connection_counts_rows(self):
        for count_matched_rows in (False, True):
            with self.subTest(count_matched_rows=count_matched_rows):
                response = save_profile(make_table(count_matched_rows), CUSTOMER_ID, SAVED_PROFILE)
                self.assertEqual(response.status, STATUS_OK)


if __name__ == "__main__":
    unittest.main()
