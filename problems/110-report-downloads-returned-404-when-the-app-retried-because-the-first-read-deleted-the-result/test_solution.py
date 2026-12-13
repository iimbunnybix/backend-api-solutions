import unittest

from solution import (HTTP_NO_CONTENT, HTTP_NOT_FOUND, HTTP_OK, RESULT_TTL_SECONDS, FakeClock,
                      FlakyNetwork, ResultStore, acknowledge_result, download_with_retries,
                      failed_downloads, get_result, naive_get_result, sweep_expired)

REPORTS = 1000
LOSS_RATE = 0.1
SEED = 7
BODY = b"pdf bytes"


def store_with_report() -> ResultStore:
    """A store holding one finished report, completed at t=0."""
    store = ResultStore(FakeClock())
    store.complete("report-1", BODY)
    return store


class AlwaysLoseFirstResponse(FlakyNetwork):
    """Loses exactly the first response, then delivers everything."""

    def __init__(self):
        super().__init__(loss_rate=0.0, seed=0)
        self.calls = 0

    def response_arrives(self) -> bool:
        self.calls += 1
        return self.calls > 1


class ReproduceProblem(unittest.TestCase):
    def test_second_read_of_a_result_returns_404(self):
        store = store_with_report()
        naive_get_result(store, "report-1")
        self.assertEqual(naive_get_result(store, "report-1")[0], HTTP_NOT_FOUND)

    def test_retry_after_a_lost_response_shows_the_user_an_error(self):
        store = store_with_report()
        result = download_with_retries(naive_get_result, store, "report-1", AlwaysLoseFirstResponse())
        self.assertIsNone(result)

    def test_ten_percent_lost_responses_lose_103_of_1000_reports(self):
        self.assertEqual(failed_downloads(naive_get_result, REPORTS, LOSS_RATE, SEED), 103)


class FixRepeatableRead(unittest.TestCase):
    def test_result_can_be_read_more_than_once(self):
        store = store_with_report()
        get_result(store, "report-1")
        self.assertEqual(get_result(store, "report-1"), (HTTP_OK, BODY))

    def test_retry_after_a_lost_response_gets_the_file(self):
        store = store_with_report()
        result = download_with_retries(get_result, store, "report-1", AlwaysLoseFirstResponse())
        self.assertEqual(result, BODY)

    def test_only_reports_with_every_attempt_lost_fail(self):
        self.assertEqual(failed_downloads(get_result, REPORTS, LOSS_RATE, SEED), 1)

    def test_acknowledged_result_is_deleted(self):
        store = store_with_report()
        acknowledge_result(store, "report-1")
        self.assertEqual(get_result(store, "report-1")[0], HTTP_NOT_FOUND)

    def test_repeated_acknowledgement_still_succeeds(self):
        store = store_with_report()
        acknowledge_result(store, "report-1")
        self.assertEqual(acknowledge_result(store, "report-1"), HTTP_NO_CONTENT)


class FixExpiry(unittest.TestCase):
    def test_result_is_available_just_before_the_ttl(self):
        store = store_with_report()
        store.clock.now = RESULT_TTL_SECONDS - 1
        self.assertEqual(get_result(store, "report-1")[0], HTTP_OK)

    def test_result_is_gone_once_the_ttl_has_passed(self):
        store = store_with_report()
        store.clock.now = RESULT_TTL_SECONDS
        self.assertEqual(get_result(store, "report-1")[0], HTTP_NOT_FOUND)

    def test_sweeper_removes_only_expired_results(self):
        store = store_with_report()
        store.clock.now = RESULT_TTL_SECONDS
        store.complete("report-2", BODY)
        self.assertEqual(sweep_expired(store), 1)
        self.assertEqual(list(store.results), ["report-2"])

    def test_unknown_job_is_not_found(self):
        self.assertEqual(get_result(store_with_report(), "nope")[0], HTTP_NOT_FOUND)


if __name__ == "__main__":
    unittest.main()
