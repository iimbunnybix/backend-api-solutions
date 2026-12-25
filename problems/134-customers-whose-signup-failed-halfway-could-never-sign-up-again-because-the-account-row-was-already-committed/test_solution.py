import unittest

from solution import (Database, EmailTaken, ProfileError, find_orphan_accounts, naive_signup,
                      signup)

EMAIL = "asha@example.com"


class FlakyProfileStore:
    """Times out on the first N calls, then works: a realistic transient failure."""

    def __init__(self, failures: int) -> None:
        self.failures_left = failures

    def __call__(self, email: str, display_name: str) -> dict:
        if self.failures_left > 0:
            self.failures_left -= 1
            raise ProfileError("profile store timed out")
        return {"display_name": display_name}


class ReproduceProblem(unittest.TestCase):
    def test_failed_profile_step_leaves_an_account_row(self):
        database = Database()
        with self.assertRaises(ProfileError):
            naive_signup(database, EMAIL, "Asha", FlakyProfileStore(failures=1))
        self.assertIn(EMAIL, database.accounts)
        self.assertNotIn(EMAIL, database.profiles)

    def test_retry_after_a_transient_failure_says_email_taken(self):
        database = Database()
        flaky = FlakyProfileStore(failures=1)
        with self.assertRaises(ProfileError):
            naive_signup(database, EMAIL, "Asha", flaky)
        with self.assertRaises(EmailTaken):
            naive_signup(database, EMAIL, "Asha", flaky)

    def test_fixing_a_rejected_display_name_does_not_help(self):
        database = Database()
        with self.assertRaises(ProfileError):
            naive_signup(database, EMAIL, "   ")
        with self.assertRaises(EmailTaken):
            naive_signup(database, EMAIL, "Asha")


class FixAtomicSignup(unittest.TestCase):
    def test_failed_signup_leaves_nothing_behind(self):
        database = Database()
        with self.assertRaises(ProfileError):
            signup(database, EMAIL, "Asha", FlakyProfileStore(failures=1))
        self.assertEqual(database.accounts, {})
        self.assertEqual(database.profiles, {})

    def test_retry_after_a_transient_failure_succeeds(self):
        database = Database()
        flaky = FlakyProfileStore(failures=1)
        with self.assertRaises(ProfileError):
            signup(database, EMAIL, "Asha", flaky)
        signup(database, EMAIL, "Asha", flaky)
        self.assertEqual(database.profiles[EMAIL], {"display_name": "Asha"})

    def test_corrected_display_name_can_be_resubmitted(self):
        database = Database()
        with self.assertRaises(ProfileError):
            signup(database, EMAIL, "   ")
        signup(database, EMAIL, "Asha")
        self.assertIn(EMAIL, database.accounts)

    def test_real_duplicate_email_is_still_rejected(self):
        database = Database()
        signup(database, EMAIL, "Asha")
        with self.assertRaises(EmailTaken):
            signup(database, EMAIL, "Someone Else")
        self.assertEqual(database.profiles[EMAIL], {"display_name": "Asha"})

    def test_rejected_duplicate_leaves_no_pending_writes(self):
        database = Database()
        signup(database, EMAIL, "Asha")
        with self.assertRaises(EmailTaken):
            signup(database, EMAIL, "Asha")
        self.assertEqual(database.pending_accounts, {})


class FixCleanupOfStuckCustomers(unittest.TestCase):
    def test_orphans_left_by_the_old_code_are_found(self):
        database = Database()
        with self.assertRaises(ProfileError):
            naive_signup(database, EMAIL, "  ")
        signup(database, "ravi@example.com", "Ravi")
        self.assertEqual(find_orphan_accounts(database), [EMAIL])


if __name__ == "__main__":
    unittest.main()
