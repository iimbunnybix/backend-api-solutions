"""Count only real successes when sending notifications concurrently.

The bulk "your order has shipped" endpoint sends one SMS per customer with
``asyncio.gather(..., return_exceptions=True)`` so one failure does not cancel
the rest. That flag makes gather *return* exceptions as ordinary list items,
and the original code reported ``len(results)`` as "sent". Every throttled or
rejected message was counted as delivered and never retried. This module
inspects each result, retries transient failures a bounded number of times,
and reports exactly which recipients failed and why.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

# A second and third attempt clears most provider throttling; more attempts
# would only delay the response while the provider is still overloaded.
MAX_ATTEMPTS = 3


class TransientSendError(Exception):
    """The provider asked us to try again later (e.g. HTTP 429 or 503)."""


class PermanentSendError(Exception):
    """The provider will never accept this message (e.g. invalid number)."""


@dataclass
class BulkSendReport:
    """What the endpoint returns: who got the message and who did not."""
    sent: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)


class SmsProvider:
    """Interface of the SMS gateway client; tests use a fake subclass."""

    async def send(self, phone: str, text: str) -> None:
        raise NotImplementedError


async def naive_send_bulk(provider: SmsProvider, phones: list[str], text: str) -> dict:
    """Original endpoint: every gathered item, exceptions included, counted as sent."""
    tasks = [provider.send(phone, text) for phone in phones]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    # BUG: an exception object in `results` is still an item in the list.
    return {"sent": len(results)}


async def send_one_attempt(provider: SmsProvider, phones: list[str],
                           text: str) -> list[object]:
    """Send to every phone at once; return one result (None or exception) per phone.

    ``return_exceptions=True`` is still the right tool: one failure must not
    cancel the other sends. The fix is in how the results are read.
    """
    tasks = [provider.send(phone, text) for phone in phones]
    return await asyncio.gather(*tasks, return_exceptions=True)


def sort_results(phones: list[str], results: list[object],
                 report: BulkSendReport) -> list[str]:
    """Record successes and permanent failures; return phones worth retrying.

    gather keeps results in the same order as the tasks, so zipping them
    with ``phones`` pairs each outcome with the right recipient.
    """
    retry_phones: list[str] = []
    for phone, result in zip(phones, results):
        if result is None:
            report.sent.append(phone)
            # A retry that succeeds clears the failure recorded on an earlier try.
            report.failed.pop(phone, None)
        elif isinstance(result, TransientSendError):
            retry_phones.append(phone)
            report.failed[phone] = f"transient: {result}"
        elif isinstance(result, BaseException):
            # Permanent errors and unexpected bugs alike: retrying will not help,
            # and hiding an unexpected error would repeat the original incident.
            report.failed[phone] = f"{type(result).__name__}: {result}"
    return retry_phones


async def send_bulk(provider: SmsProvider, phones: list[str], text: str,
                    max_attempts: int = MAX_ATTEMPTS) -> BulkSendReport:
    """Fixed endpoint: inspect every result and retry only transient failures."""
    report = BulkSendReport()
    pending = list(phones)
    for _attempt in range(max_attempts):
        if not pending:
            break
        results = await send_one_attempt(provider, pending, text)
        pending = sort_results(pending, results, report)
    return report
