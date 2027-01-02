import unittest

from solution import (FRESH_FOR_SECONDS, MAX_STALE_SECONDS, BoundedStaleCache, FakeClock,
                      NaiveStaleWhileRevalidateCache, StaleValueTooOld, UpstreamError)

SKU = "gpu-4080"
PRICE_BEFORE_OUTAGE = 1049.00
PRICE_AFTER_OUTAGE = 1199.00
HOUR = 3600.0
OUTAGE_HOURS = 72


class FakeSupplier:
    """The supplier price API; ``down`` makes every call fail."""

    def __init__(self) -> None:
        self.price = PRICE_BEFORE_OUTAGE
        self.down = False

    def fetch(self, sku: str) -> float:
        if self.down:
            raise UpstreamError("supplier API timed out")
        return self.price


def start_outage(supplier: FakeSupplier) -> None:
    """The supplier goes down and, meanwhile, raises its price."""
    supplier.down = True
    supplier.price = PRICE_AFTER_OUTAGE


class ReproduceProblem(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.supplier = FakeSupplier()
        self.cache = NaiveStaleWhileRevalidateCache(self.supplier.fetch, self.clock)
        self.cache.get(SKU)
        start_outage(self.supplier)
        self.served = []
        for _ in range(OUTAGE_HOURS):
            self.clock.advance(HOUR)
            self.served.append(self.cache.get(SKU))
            self.cache.run_background_refreshes()

    def test_three_day_old_price_is_still_served(self):
        self.assertEqual(self.served[-1], PRICE_BEFORE_OUTAGE)

    def test_no_request_ever_fails_during_the_outage(self):
        self.assertEqual(self.served, [PRICE_BEFORE_OUTAGE] * OUTAGE_HOURS)

    def test_every_refresh_failed_but_only_a_log_line_records_it(self):
        self.assertEqual(len(self.cache.log), OUTAGE_HOURS)


class FixServesStaleWithinTheLimit(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.supplier = FakeSupplier()
        self.cache = BoundedStaleCache(self.supplier.fetch, self.clock)
        self.cache.get(SKU)

    def test_fresh_value_is_not_marked_stale(self):
        self.clock.advance(FRESH_FOR_SECONDS - 1)
        self.assertFalse(self.cache.get(SKU).is_stale)

    def test_served_value_reports_its_age(self):
        self.clock.advance(120)
        self.assertEqual(self.cache.get(SKU).age_seconds, 120)

    def test_stale_value_is_served_while_refresh_fails_inside_the_window(self):
        start_outage(self.supplier)
        self.clock.advance(FRESH_FOR_SECONDS + MAX_STALE_SECONDS)
        served = self.cache.get(SKU)
        self.assertEqual((served.value, served.is_stale), (PRICE_BEFORE_OUTAGE, True))

    def test_successful_refresh_replaces_the_stale_value(self):
        self.clock.advance(FRESH_FOR_SECONDS)
        self.supplier.price = PRICE_AFTER_OUTAGE
        self.cache.get(SKU)
        self.cache.run_background_refreshes()
        self.assertEqual(self.cache.get(SKU).value, PRICE_AFTER_OUTAGE)


class FixFailsLoudlyPastTheLimit(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.supplier = FakeSupplier()
        self.cache = BoundedStaleCache(self.supplier.fetch, self.clock)
        self.cache.get(SKU)
        start_outage(self.supplier)

    def test_value_past_the_limit_raises_instead_of_being_served(self):
        self.clock.advance(FRESH_FOR_SECONDS + MAX_STALE_SECONDS + 1)
        with self.assertRaises(StaleValueTooOld):
            self.cache.get(SKU)

    def test_error_reports_how_old_the_refused_value_is(self):
        self.clock.advance(OUTAGE_HOURS * HOUR)
        with self.assertRaises(StaleValueTooOld) as caught:
            self.cache.get(SKU)
        self.assertEqual(caught.exception.age_seconds, OUTAGE_HOURS * HOUR)

    def test_each_failed_refresh_is_counted(self):
        for _ in range(3):
            self.clock.advance(FRESH_FOR_SECONDS)
            self.cache.get(SKU)
            self.cache.run_background_refreshes()
        self.assertEqual(self.cache.failed_refreshes, {SKU: 3})

    def test_requests_work_again_once_the_supplier_recovers(self):
        self.clock.advance(OUTAGE_HOURS * HOUR)
        with self.assertRaises(StaleValueTooOld):
            self.cache.get(SKU)
        self.supplier.down = False
        self.cache.run_background_refreshes()
        self.assertEqual(self.cache.get(SKU).value, PRICE_AFTER_OUTAGE)

    def test_recovery_clears_the_failure_count(self):
        self.clock.advance(FRESH_FOR_SECONDS)
        self.cache.get(SKU)
        self.cache.run_background_refreshes()
        self.supplier.down = False
        self.cache.get(SKU)
        self.cache.run_background_refreshes()
        self.assertEqual(self.cache.failed_refreshes, {})

    def test_first_load_failure_is_raised_not_hidden(self):
        with self.assertRaises(UpstreamError):
            self.cache.get("ssd-2tb")


if __name__ == "__main__":
    unittest.main()
