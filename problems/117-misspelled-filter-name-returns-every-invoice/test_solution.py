import unittest

from solution import HTTP_BAD_REQUEST, HTTP_OK, Invoice, list_invoices, naive_list_invoices

PAID_COUNT = 47
UNPAID_COUNT = 3
MISSPELLED_QUERY = {"statsu": "unpaid"}


def fifty_invoices() -> list[Invoice]:
    """47 paid invoices and 3 unpaid ones, each from a different customer."""
    invoices = []
    for number in range(PAID_COUNT + UNPAID_COUNT):
        status = "paid" if number < PAID_COUNT else "unpaid"
        invoices.append(Invoice(f"INV-{number}", f"customer-{number}", status))
    return invoices


class ReproduceProblem(unittest.TestCase):
    def test_misspelled_filter_returns_every_invoice(self):
        response = naive_list_invoices(fifty_invoices(), MISSPELLED_QUERY)
        self.assertEqual(response.status, HTTP_OK)
        self.assertEqual(len(response.invoices), 50)

    def test_correct_filter_would_have_returned_three(self):
        response = naive_list_invoices(fifty_invoices(), {"status": "unpaid"})
        self.assertEqual(len(response.invoices), UNPAID_COUNT)


class FixUnknownFilters(unittest.TestCase):
    def test_misspelled_filter_is_rejected_without_any_invoices(self):
        response = list_invoices(fifty_invoices(), MISSPELLED_QUERY)
        self.assertEqual(response.status, HTTP_BAD_REQUEST)
        self.assertEqual(response.invoices, [])

    def test_error_suggests_the_correct_name(self):
        response = list_invoices(fifty_invoices(), MISSPELLED_QUERY)
        self.assertEqual(response.errors, ["unknown filter 'statsu', did you mean 'status'?"])

    def test_wrong_upper_case_is_rejected_with_a_suggestion(self):
        response = list_invoices(fifty_invoices(), {"Status": "unpaid"})
        self.assertEqual(response.errors, ["unknown filter 'Status', did you mean 'status'?"])

    def test_name_similar_to_nothing_gets_no_suggestion(self):
        response = list_invoices(fifty_invoices(), {"zzz": "1"})
        self.assertEqual(response.errors, ["unknown filter 'zzz'"])

    def test_unknown_status_is_rejected_instead_of_returning_nothing(self):
        response = list_invoices(fifty_invoices(), {"status": "open"})
        self.assertEqual(response.status, HTTP_BAD_REQUEST)

    def test_all_mistakes_are_reported_together(self):
        response = list_invoices(fifty_invoices(), {"custmer_id": "customer-1", "status": "open"})
        self.assertEqual(len(response.errors), 2)


class FixKeepsCorrectQueriesWorking(unittest.TestCase):
    def test_status_filter_works(self):
        response = list_invoices(fifty_invoices(), {"status": "unpaid"})
        self.assertEqual(len(response.invoices), UNPAID_COUNT)

    def test_two_filters_are_combined(self):
        response = list_invoices(fifty_invoices(), {"status": "unpaid", "customer_id": "customer-49"})
        self.assertEqual([invoice.number for invoice in response.invoices], ["INV-49"])

    def test_no_filter_still_returns_everything(self):
        self.assertEqual(len(list_invoices(fifty_invoices(), {}).invoices), 50)


if __name__ == "__main__":
    unittest.main()
