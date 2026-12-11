import unittest

from solution import (AccountStore, InvalidPhoneNumber, find_duplicate_accounts,
                      normalize_phone)

SAME_PERSON_SPELLINGS = [
    "98765 43210",
    "+91 98765 43210",
    "098765-43210",
    "0091 9876543210",
    "(+91) 98765.43210",
]


class ReproduceProblem(unittest.TestCase):
    def test_each_spelling_of_one_number_creates_a_new_account(self):
        store = AccountStore()
        account_ids = {store.naive_login_or_signup(phone) for phone in SAME_PERSON_SPELLINGS}
        self.assertEqual(len(account_ids), 5)


class FixNormalization(unittest.TestCase):
    def test_every_spelling_normalizes_to_the_same_e164_number(self):
        for phone in SAME_PERSON_SPELLINGS:
            with self.subTest(phone=phone):
                self.assertEqual(normalize_phone(phone), "+919876543210")

    def test_every_spelling_logs_into_one_account(self):
        store = AccountStore()
        account_ids = {store.login_or_signup(phone) for phone in SAME_PERSON_SPELLINGS}
        self.assertEqual(account_ids, {1})

    def test_foreign_number_keeps_its_own_country_code(self):
        self.assertEqual(normalize_phone("+44 7700 900123"), "+447700900123")

    def test_different_people_still_get_different_accounts(self):
        store = AccountStore()
        first = store.login_or_signup("98765 43210")
        second = store.login_or_signup("98765 43211")
        self.assertNotEqual(first, second)

    def test_too_short_number_is_rejected(self):
        with self.assertRaises(InvalidPhoneNumber):
            normalize_phone("98765 4321")

    def test_letters_are_rejected(self):
        with self.assertRaises(InvalidPhoneNumber):
            normalize_phone("98765 4321O")

    def test_unsupported_country_code_is_rejected(self):
        with self.assertRaises(InvalidPhoneNumber):
            normalize_phone("+86 138 0013 8000")


class FixExistingDuplicates(unittest.TestCase):
    def test_legacy_rows_are_grouped_by_canonical_number(self):
        legacy = {
            "98765 43210": 1,
            "+919876543210": 7,
            "0091 9876543210": 9,
            "+44 7700 900123": 3,
            "not a phone": 4,
        }
        self.assertEqual(find_duplicate_accounts(legacy), {"+919876543210": [1, 7, 9]})


if __name__ == "__main__":
    unittest.main()
