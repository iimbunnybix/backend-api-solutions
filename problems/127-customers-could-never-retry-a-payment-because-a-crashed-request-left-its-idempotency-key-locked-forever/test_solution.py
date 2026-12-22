import unittest

from solution import (
    HTTP_CONFLICT,
    HTTP_CREATED,
    LEASE_SECONDS,
    LeasedIdempotentPayments,
    NaiveIdempotentPayments,
    PaymentProvider,
    Response,
)

KEY = "order-1001-attempt"
AMOUNT_CENTS = 4999
ONE_DAY_SECONDS = 24 * 60 * 60


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class DecliningProvider(PaymentProvider):
    """Raises on the first charge, like a provider timeout, then works."""

    def __init__(self) -> None:
        super().__init__()
        self.failures_left = 1

    def charge(self, idempotency_key: str, amount_cents: int) -> str:
        if self.failures_left > 0:
            self.failures_left -= 1
            raise TimeoutError("provider timed out")
        return super().charge(idempotency_key, amount_cents)


def leased_payments() -> tuple[LeasedIdempotentPayments, PaymentProvider, FakeClock]:
    provider = PaymentProvider()
    clock = FakeClock()
    return LeasedIdempotentPayments(provider, clock), provider, clock


class ReproduceProblem(unittest.TestCase):
    def test_retry_after_a_crash_is_refused_forever(self):
        payments = NaiveIdempotentPayments(PaymentProvider())
        # The worker claimed the key and was killed before charging.
        payments.start(KEY)
        # Retries a second later and a day later both get 409.
        self.assertEqual(payments.pay(KEY, AMOUNT_CENTS).status_code, HTTP_CONFLICT)
        self.assertEqual(payments.pay(KEY, AMOUNT_CENTS).status_code, HTTP_CONFLICT)
        self.assertEqual(payments.provider.charges, {})


class FixLeaseExpiry(unittest.TestCase):
    def test_duplicate_during_the_lease_still_gets_conflict(self):
        payments, provider, clock = leased_payments()
        payments.start(KEY)
        clock.advance(LEASE_SECONDS - 1)
        self.assertEqual(payments.pay(KEY, AMOUNT_CENTS).status_code, HTTP_CONFLICT)
        self.assertEqual(provider.charges, {})

    def test_retry_after_a_crash_before_charging_charges_once(self):
        payments, provider, clock = leased_payments()
        payments.start(KEY)
        clock.advance(LEASE_SECONDS)
        response = payments.pay(KEY, AMOUNT_CENTS)
        self.assertEqual(response.status_code, HTTP_CREATED)
        self.assertEqual(provider.charges, {KEY: AMOUNT_CENTS})

    def test_retry_after_a_crash_after_charging_reuses_the_charge(self):
        payments, provider, clock = leased_payments()
        payments.start(KEY)
        # The dead worker charged the card but died before saving the response.
        provider.charge(KEY, AMOUNT_CENTS)
        clock.advance(ONE_DAY_SECONDS)
        response = payments.pay(KEY, AMOUNT_CENTS)
        self.assertEqual(response, Response(HTTP_CREATED, f"charge-{KEY}"))
        self.assertEqual(len(provider.charges), 1)

    def test_completed_request_replays_the_stored_response(self):
        payments, provider, clock = leased_payments()
        first = payments.pay(KEY, AMOUNT_CENTS)
        clock.advance(ONE_DAY_SECONDS)
        self.assertEqual(payments.pay(KEY, AMOUNT_CENTS), first)


class FixOwnership(unittest.TestCase):
    def test_late_finish_from_the_old_owner_is_ignored(self):
        payments, provider, clock = leased_payments()
        stale_claim = payments.start(KEY)
        clock.advance(LEASE_SECONDS)
        new_response = payments.pay(KEY, AMOUNT_CENTS)

        accepted = payments.finish(stale_claim, Response(HTTP_CREATED, "stale"))

        self.assertFalse(accepted)
        self.assertEqual(payments.pay(KEY, AMOUNT_CENTS), new_response)

    def test_provider_error_releases_the_key_for_an_immediate_retry(self):
        provider = DecliningProvider()
        payments = LeasedIdempotentPayments(provider, FakeClock())
        with self.assertRaises(TimeoutError):
            payments.pay(KEY, AMOUNT_CENTS)
        self.assertEqual(payments.pay(KEY, AMOUNT_CENTS).status_code, HTTP_CREATED)
        self.assertEqual(provider.charges, {KEY: AMOUNT_CENTS})


if __name__ == "__main__":
    unittest.main()
