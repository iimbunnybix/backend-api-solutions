import unittest

from solution import (assignee_condition, create_database, naive_assignee_condition,
                      naive_not_assignee_condition, not_assignee_condition, parse_assignee,
                      run_filter)

# ids 1..6 in insertion order; tickets 2, 4 and 6 are unassigned.
TICKETS = [
    ("Card declined abroad", "priya"),
    ("Cannot reset password", None),
    ("Refund not received", "arjun"),
    ("Statement shows wrong address", None),
    ("App crashes on login", "priya"),
    ("Close my account", None),
]
UNASSIGNED_IDS = [2, 4, 6]
ASSIGNED_IDS = [1, 3, 5]


def make_database():
    return create_database(TICKETS)


class ReproduceProblem(unittest.TestCase):
    def test_unassigned_queue_is_always_empty(self):
        ids = run_filter(make_database(), naive_assignee_condition("none"))
        self.assertEqual([], ids)

    def test_not_assigned_to_priya_leaves_out_unassigned_tickets(self):
        ids = run_filter(make_database(), naive_not_assignee_condition("priya"))
        self.assertEqual([3], ids)

    def test_assigned_queue_is_also_empty(self):
        ids = run_filter(make_database(), naive_not_assignee_condition("none"))
        self.assertEqual([], ids)


class FixWithExplicitNullConditions(unittest.TestCase):
    def test_unassigned_queue_lists_every_unassigned_ticket(self):
        ids = run_filter(make_database(), assignee_condition("none"))
        self.assertEqual(UNASSIGNED_IDS, ids)

    def test_none_keyword_ignores_case_and_spaces(self):
        ids = run_filter(make_database(), assignee_condition(" None "))
        self.assertEqual(UNASSIGNED_IDS, ids)

    def test_filter_by_person_still_uses_equality(self):
        ids = run_filter(make_database(), assignee_condition("priya"))
        self.assertEqual([1, 5], ids)

    def test_not_assigned_to_priya_includes_unassigned_tickets(self):
        ids = run_filter(make_database(), not_assignee_condition("priya"))
        self.assertEqual([2, 3, 4, 6], ids)

    def test_not_unassigned_lists_every_assigned_ticket(self):
        ids = run_filter(make_database(), not_assignee_condition("none"))
        self.assertEqual(ASSIGNED_IDS, ids)

    def test_filter_and_its_negation_cover_every_ticket_exactly_once(self):
        database = make_database()
        for value in ["none", "priya", "arjun", "nobody-by-that-name"]:
            matching = run_filter(database, assignee_condition(value))
            not_matching = run_filter(database, not_assignee_condition(value))
            self.assertEqual(list(range(1, len(TICKETS) + 1)), sorted(matching + not_matching))
            self.assertFalse(set(matching) & set(not_matching))

    def test_username_value_is_bound_as_a_parameter(self):
        where_sql, parameters = assignee_condition("o'brien")
        self.assertNotIn("o'brien", where_sql)
        self.assertEqual(["o'brien"], parameters)

    def test_parse_keeps_real_usernames(self):
        self.assertEqual("nonesuch", parse_assignee("nonesuch"))
        self.assertIsNone(parse_assignee("NONE"))


if __name__ == "__main__":
    unittest.main()
