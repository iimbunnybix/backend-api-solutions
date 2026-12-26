import asyncio
import unittest

from solution import (BulkSendReport, PermanentSendError, SmsProvider, TransientSendError,
                      naive_send_bulk, send_bulk)

TEXT = "Your order has shipped"
CUSTOMER_COUNT = 2000


def customer_phones(count: int) -> list[str]:
    """Build fake phone numbers like +15550000000, +15550000001, ..."""
    return [f"+1555{index:07d}" for index in range(count)]


class ThrottlingProvider(SmsProvider):
    """Rejects every third call of the first burst with a 429, then recovers.

    This models a gateway whose per-second limit is exceeded by the first
    burst of sends; by the time retries arrive, its window has reset.
    """

    def __init__(self, invalid_phones: set[str] | None = None,
                 burst_size: int = CUSTOMER_COUNT) -> None:
        self.call_count = 0
        self.burst_size = burst_size
        self.delivered: list[str] = []
        self.invalid_phones = invalid_phones or set()

    async def send(self, phone: str, text: str) -> None:
        await asyncio.sleep(0)
        self.call_count += 1
        if phone in self.invalid_phones:
            raise PermanentSendError("invalid number")
        if self.call_count <= self.burst_size and self.call_count % 3 == 0:
            raise TransientSendError("429 too many requests")
        self.delivered.append(phone)


class AlwaysThrottledProvider(SmsProvider):
    """The gateway is down: every call is throttled."""

    async def send(self, phone: str, text: str) -> None:
        raise TransientSendError("503 service unavailable")


class BuggyProvider(SmsProvider):
    """A client-library bug raises something that is neither of our error types."""

    async def send(self, phone: str, text: str) -> None:
        raise KeyError("message_id")


def run(coroutine):
    return asyncio.run(coroutine)


class ReproduceProblem(unittest.TestCase):
    def test_naive_endpoint_reports_every_customer_as_sent(self):
        provider = ThrottlingProvider()
        response = run(naive_send_bulk(provider, customer_phones(CUSTOMER_COUNT), TEXT))
        self.assertEqual(response, {"sent": 2000})

    def test_a_third_of_the_customers_never_got_the_text(self):
        provider = ThrottlingProvider()
        run(naive_send_bulk(provider, customer_phones(CUSTOMER_COUNT), TEXT))
        self.assertEqual(len(provider.delivered), 1334)

    def test_naive_endpoint_counts_even_a_total_outage_as_success(self):
        response = run(naive_send_bulk(AlwaysThrottledProvider(), customer_phones(5), TEXT))
        self.assertEqual(response, {"sent": 5})


class FixCountsOnlyRealSuccesses(unittest.TestCase):
    def test_throttled_messages_are_retried_until_everyone_gets_one(self):
        provider = ThrottlingProvider()
        report = run(send_bulk(provider, customer_phones(CUSTOMER_COUNT), TEXT))
        self.assertEqual(len(report.sent), CUSTOMER_COUNT)
        self.assertEqual(report.failed, {})
        self.assertEqual(sorted(provider.delivered), customer_phones(CUSTOMER_COUNT))

    def test_retries_need_far_fewer_calls_than_resending_to_everyone(self):
        provider = ThrottlingProvider()
        run(send_bulk(provider, customer_phones(CUSTOMER_COUNT), TEXT))
        # 2000 first sends + 666 retries of the throttled ones, not 4000.
        self.assertEqual(provider.call_count, 2666)

    def test_permanent_failures_are_reported_and_not_retried(self):
        bad_phone = customer_phones(1)[0]
        provider = ThrottlingProvider(invalid_phones={bad_phone})
        report = run(send_bulk(provider, [bad_phone], TEXT))
        self.assertEqual(report.sent, [])
        self.assertEqual(report.failed, {bad_phone: "PermanentSendError: invalid number"})
        self.assertEqual(provider.call_count, 1)

    def test_total_outage_reports_every_customer_as_failed(self):
        phones = customer_phones(5)
        report = run(send_bulk(AlwaysThrottledProvider(), phones, TEXT))
        self.assertEqual(report.sent, [])
        self.assertEqual(sorted(report.failed), phones)
        self.assertTrue(all(reason.startswith("transient") for reason in report.failed.values()))

    def test_unexpected_exceptions_are_reported_not_hidden(self):
        report = run(send_bulk(BuggyProvider(), customer_phones(1), TEXT))
        self.assertIn("KeyError", report.failed[customer_phones(1)[0]])

    def test_empty_recipient_list_sends_nothing(self):
        self.assertEqual(run(send_bulk(ThrottlingProvider(), [], TEXT)), BulkSendReport())

    def test_still_throttled_after_all_attempts_is_reported_as_failed(self):
        # The gateway keeps throttling one call in three for longer than our retries.
        provider = ThrottlingProvider(burst_size=10_000)
        report = run(send_bulk(provider, customer_phones(CUSTOMER_COUNT), TEXT))
        self.assertEqual(len(report.failed), 74)
        self.assertEqual(len(report.sent) + len(report.failed), CUSTOMER_COUNT)

    def test_no_phone_is_both_sent_and_failed(self):
        report = run(send_bulk(ThrottlingProvider(), customer_phones(30), TEXT))
        self.assertEqual(set(report.sent) & set(report.failed), set())


if __name__ == "__main__":
    unittest.main()
