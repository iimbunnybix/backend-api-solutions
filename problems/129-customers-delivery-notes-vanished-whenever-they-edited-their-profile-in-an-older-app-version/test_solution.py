import unittest

from solution import BadRequestError, get_profile, naive_put_profile, put_profile


def stored_profile() -> dict[str, str]:
    """A customer who set delivery notes in the new app version."""
    return {"name": "Asha", "email": "asha@example.com", "delivery_notes": "Leave at the back door"}


def old_app_edit() -> dict[str, str]:
    """What app version 1 sends after the customer changes her name."""
    return {"name": "Asha Rao", "email": "asha@example.com"}


class ReproduceProblem(unittest.TestCase):
    def test_old_app_edit_erases_delivery_notes(self):
        updated = naive_put_profile(stored_profile(), old_app_edit())
        self.assertEqual(updated["delivery_notes"], "")

    def test_old_app_edit_still_saves_the_name(self):
        updated = naive_put_profile(stored_profile(), old_app_edit())
        self.assertEqual(updated["name"], "Asha Rao")


class FixKeepsFieldsTheClientCannotKnow(unittest.TestCase):
    def test_old_app_edit_keeps_delivery_notes(self):
        updated = put_profile(stored_profile(), old_app_edit(), "1")
        self.assertEqual(updated["delivery_notes"], "Leave at the back door")
        self.assertEqual(updated["name"], "Asha Rao")

    def test_missing_header_is_treated_as_the_oldest_app(self):
        updated = put_profile(stored_profile(), old_app_edit(), None)
        self.assertEqual(updated["delivery_notes"], "Leave at the back door")

    def test_new_app_can_clear_delivery_notes(self):
        body = {**old_app_edit(), "delivery_notes": ""}
        self.assertEqual(put_profile(stored_profile(), body, "2")["delivery_notes"], "")

    def test_new_app_can_change_delivery_notes(self):
        body = {**old_app_edit(), "delivery_notes": "Ring twice"}
        self.assertEqual(put_profile(stored_profile(), body, "2")["delivery_notes"], "Ring twice")

    def test_profile_without_notes_gets_the_default(self):
        stored = {"name": "Ben", "email": "ben@example.com"}
        self.assertEqual(put_profile(stored, old_app_edit(), "1")["delivery_notes"], "")


class FixKeepsPutAFullReplace(unittest.TestCase):
    def test_new_app_omitting_a_field_it_knows_is_a_bad_request(self):
        with self.assertRaises(BadRequestError):
            put_profile(stored_profile(), old_app_edit(), "2")

    def test_old_app_sending_a_newer_field_is_a_bad_request(self):
        body = {**old_app_edit(), "delivery_notes": "x"}
        with self.assertRaises(BadRequestError):
            put_profile(stored_profile(), body, "1")

    def test_unknown_field_is_a_bad_request(self):
        body = {**old_app_edit(), "nickname": "A"}
        with self.assertRaises(BadRequestError):
            put_profile(stored_profile(), body, "1")

    def test_unsupported_or_malformed_versions_are_bad_requests(self):
        for header in ["0", "3", "two", "\u00b2"]:
            with self.subTest(header=header), self.assertRaises(BadRequestError):
                put_profile(stored_profile(), old_app_edit(), header)


class FixGetMatchesTheClientVersion(unittest.TestCase):
    def test_old_app_does_not_see_the_new_field(self):
        self.assertEqual(sorted(get_profile(stored_profile(), "1")), ["email", "name"])

    def test_new_app_sees_every_field(self):
        self.assertEqual(get_profile(stored_profile(), "2")["delivery_notes"], "Leave at the back door")


if __name__ == "__main__":
    unittest.main()
