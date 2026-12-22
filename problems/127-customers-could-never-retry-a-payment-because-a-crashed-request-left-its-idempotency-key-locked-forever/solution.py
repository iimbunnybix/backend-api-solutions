"""Idempotency keys that recover when the request holding them dies.

The payment API saved an "in progress" record for each Idempotency-Key before
charging the card, so a duplicate request arriving meanwhile got 409 instead of
a second charge. When a worker was killed mid-request (deploy, OOM kill) the
record stayed "in progress" forever and every retry of that payment got 409.
This version gives each in-progress record a lease: after it expires, a retry
takes the key over, asks the payment provider whether the charge already
happened, and only charges if it did not. A late finish from the dead owner is
ignored, because ownership is checked with a token.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Callable

# Longer than the slowest normal charge (provider timeout is 10 s), so a slow
# but alive request is never taken over.
LEASE_SECONDS = 30.0

STATUS_IN_PROGRESS = "in_progress"
STATUS_DONE = "done"

HTTP_CREATED = 201
HTTP_CONFLICT = 409


@dataclass
class Response:
    status_code: int
    body: str


@dataclass
class KeyRecord:
    status: str
    owner_token: str
    lease_expires_at: float
    response: Response | None = None


class PaymentProvider:
    """Fake card processor that remembers charges by idempotency key."""

    def __init__(self) -> None:
        self.charges: dict[str, int] = {}

    def charge(self, idempotency_key: str, amount_cents: int) -> str:
        self.charges[idempotency_key] = amount_cents
        return f"charge-{idempotency_key}"

    def find_charge(self, idempotency_key: str) -> str | None:
        """Real providers offer this lookup, e.g. by a metadata or request id."""
        if idempotency_key in self.charges:
            return f"charge-{idempotency_key}"
        return None


def created_response(charge_id: str) -> Response:
    return Response(HTTP_CREATED, charge_id)


def conflict_response() -> Response:
    return Response(HTTP_CONFLICT, "a request with this key is in progress")


class NaiveIdempotentPayments:
    """Original code: an in-progress record never expires."""

    def __init__(self, provider: PaymentProvider) -> None:
        self.provider = provider
        self.records: dict[str, KeyRecord] = {}

    def start(self, key: str) -> Response | None:
        """Return a stored/blocking response, or None if the caller may charge."""
        record = self.records.get(key)
        if record is not None:
            if record.status == STATUS_DONE:
                return record.response
            return conflict_response()
        self.records[key] = KeyRecord(STATUS_IN_PROGRESS, "", float("inf"))
        return None

    def finish(self, key: str, response: Response) -> None:
        self.records[key].status = STATUS_DONE
        self.records[key].response = response

    def pay(self, key: str, amount_cents: int) -> Response:
        blocked = self.start(key)
        if blocked is not None:
            return blocked
        response = created_response(self.provider.charge(key, amount_cents))
        self.finish(key, response)
        return response


@dataclass
class Claim:
    """Permission to work on a key; only the holder of owner_token may finish it."""
    key: str
    owner_token: str
    is_takeover: bool


class LeasedIdempotentPayments:
    """Fixed code: in-progress records carry a lease that a retry can take over."""

    def __init__(self, provider: PaymentProvider, clock: Callable[[], float]) -> None:
        self.provider = provider
        self.clock = clock
        self.records: dict[str, KeyRecord] = {}

    def start(self, key: str) -> Response | Claim:
        """Return a stored/blocking response, or a Claim to do the work."""
        now = self.clock()
        record = self.records.get(key)
        if record is not None and record.status == STATUS_DONE:
            return record.response
        if record is not None and now < record.lease_expires_at:
            # The owner may still be alive and charging; do not race it.
            return conflict_response()
        is_takeover = record is not None
        # In a real database this is one conditional UPDATE/INSERT, so two
        # retries cannot both take over the same expired lease.
        token = uuid.uuid4().hex
        self.records[key] = KeyRecord(STATUS_IN_PROGRESS, token, now + LEASE_SECONDS)
        return Claim(key, token, is_takeover)

    def finish(self, claim: Claim, response: Response) -> bool:
        """Store the response if the claim still owns the key; report whether it did."""
        record = self.records.get(claim.key)
        if record is None or record.owner_token != claim.owner_token:
            # The lease expired and someone else took over; their result wins.
            return False
        record.status = STATUS_DONE
        record.response = response
        return True

    def release(self, claim: Claim) -> None:
        """Forget the key after a clean failure so the client can retry at once."""
        record = self.records.get(claim.key)
        if record is not None and record.owner_token == claim.owner_token:
            del self.records[claim.key]

    def charge_once(self, claim: Claim, amount_cents: int) -> str:
        """Charge, unless a dead previous owner already did."""
        if claim.is_takeover:
            existing_charge = self.provider.find_charge(claim.key)
            if existing_charge is not None:
                return existing_charge
        return self.provider.charge(claim.key, amount_cents)

    def pay(self, key: str, amount_cents: int) -> Response:
        outcome = self.start(key)
        if isinstance(outcome, Response):
            return outcome
        try:
            charge_id = self.charge_once(outcome, amount_cents)
        except Exception:
            self.release(outcome)
            raise
        response = created_response(charge_id)
        self.finish(outcome, response)
        return response
