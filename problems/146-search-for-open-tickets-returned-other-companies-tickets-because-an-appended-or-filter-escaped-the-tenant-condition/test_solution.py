import unittest

from solution import (CrossTenantRowError, TicketSearch, add_ticket, check_rows_belong_to_tenant,
                      create_database, fixed_build_query, naive_build_query, naive_search,
                      run_search)


def seeded_database():
    """Acme has 3 tickets, Globex has 4 (two of them pending)."""
    connection = create_database()
    add_ticket(connection, "acme", "open", "Printer offline")
    add_ticket(connection, "acme", "pending", "Refund for order 17")
    add_ticket(connection, "acme", "solved", "Password reset")
    add_ticket(connection, "globex", "open", "VPN drops")
    add_ticket(connection, "globex", "pending", "Contract renewal terms")
    add_ticket(connection, "globex", "pending", "Payroll export wrong")
    add_ticket(connection, "globex", "closed", "Old laptop return")
    return connection


def tenants_of(rows):
    return {row[1] for row in rows}


OPEN_OR_PENDING = TicketSearch(statuses=["open", "pending"])


class ReproduceProblem(unittest.TestCase):
    def test_two_statuses_return_another_companys_pending_tickets(self):
        rows = naive_search(seeded_database(), "acme", OPEN_OR_PENDING)
        self.assertEqual(tenants_of(rows), {"acme", "globex"})
        self.assertEqual(len(rows), 4)  # 2 of Acme's + 2 of Globex's

    def test_naive_query_text_shows_the_unparenthesised_or(self):
        sql, _ = naive_build_query("acme", OPEN_OR_PENDING)
        self.assertIn("tenant_id = ? AND status = ? OR status = ?", sql)

    def test_single_status_hides_the_bug(self):
        rows = naive_search(seeded_database(), "acme", TicketSearch(statuses=["pending"]))
        self.assertEqual(tenants_of(rows), {"acme"})


class FixParenthesisedConditions(unittest.TestCase):
    def test_two_statuses_return_only_own_tickets(self):
        rows = run_search(seeded_database(), "acme", OPEN_OR_PENDING)
        self.assertEqual([row[3] for row in rows], ["Printer offline", "Refund for order 17"])

    def test_text_and_statuses_combine_with_and(self):
        search = TicketSearch(statuses=["open", "pending"], text="order")
        rows = run_search(seeded_database(), "acme", search)
        self.assertEqual([row[3] for row in rows], ["Refund for order 17"])

    def test_no_filters_returns_all_own_tickets(self):
        rows = run_search(seeded_database(), "globex", TicketSearch())
        self.assertEqual(len(rows), 4)
        self.assertEqual(tenants_of(rows), {"globex"})

    def test_every_condition_is_wrapped_in_parentheses(self):
        sql, params = fixed_build_query("acme", OPEN_OR_PENDING)
        self.assertIn("WHERE (tenant_id = ?) AND (status IN (?, ?))", sql)
        self.assertEqual(params, ["acme", "open", "pending"])

    def test_unknown_status_is_rejected(self):
        with self.assertRaises(ValueError):
            fixed_build_query("acme", TicketSearch(statuses=["open", "anything"]))


class FixCrossTenantGuard(unittest.TestCase):
    def test_guard_stops_a_buggy_query_from_leaking_rows(self):
        with self.assertRaises(CrossTenantRowError):
            run_search(seeded_database(), "acme", OPEN_OR_PENDING, build_query=naive_build_query)

    def test_guard_accepts_rows_of_the_right_tenant(self):
        check_rows_belong_to_tenant([(1, "acme", "open", "x")], "acme")


if __name__ == "__main__":
    unittest.main()
