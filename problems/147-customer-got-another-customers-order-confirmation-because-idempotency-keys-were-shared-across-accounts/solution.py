"""Scope idempotency keys to the account that sent them.

The checkout API stored the response of every request under its
``Idempotency-Key`` header alone. A mobile SDK built keys from the cart
number ("cart-1042"), and cart numbers restart per store app, so two
customers sent the same key. The second customer was handed the first
customer's saved confirmation (name, address, order total) and their own
order was never placed.

The fix stores and looks up responses under (account id, key), so a key
only ever replays a response for the same account, and a reused key with a
different body from the same account is refused instead of replayed.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

STATUS_CREATED = 201
STATUS_KEY_REUSED_WITH_DIFFERENT_BODY = 422


@dataclass(frozen=True)
class CheckoutRequest:
    account_id: str
    idempotency_key: str
    body: dict


@dataclass(frozen=True)
class CheckoutResponse:
    status: int
    body: dict
    replayed: bool = False


@dataclass
class OrderBook:
    """Stands in for the orders table: records every order actually placed."""
    orders: list[dict] = field(default_factory=list)

    def place(self, account_id: str, body: dict) -> dict:
        order = {"order_id": len(self.orders) + 1, "account_id": account_id,
                 "items": body["items"], "ship_to": body["ship_to"]}
        self.orders.append(order)
        return order


def body_fingerprint(body: dict) -> str:
    """Stable hash of the request body (key order does not matter)."""
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# --- the original, buggy version ---------------------------------------------
class NaiveCheckoutService:
    """Original code: saved responses are keyed by the idempotency key alone."""

    def __init__(self, order_book: OrderBook) -> None:
        self.order_book = order_book
        self.saved_responses: dict[str, CheckoutResponse] = {}

    def checkout(self, request: CheckoutRequest) -> CheckoutResponse:
        saved = self.saved_responses.get(request.idempotency_key)
        if saved is not None:
            # Whoever sent this key first "owns" the response, for everyone.
            return CheckoutResponse(saved.status, saved.body, replayed=True)
        order = self.order_book.place(request.account_id, request.body)
        response = CheckoutResponse(STATUS_CREATED, order)
        self.saved_responses[request.idempotency_key] = response
        return response


# --- the fix -------------------------------------------------------------------
@dataclass(frozen=True)
class SavedResponse:
    fingerprint: str
    response: CheckoutResponse


class ScopedCheckoutService:
    """Saved responses are keyed by (account id, idempotency key)."""

    def __init__(self, order_book: OrderBook) -> None:
        self.order_book = order_book
        self.saved_responses: dict[tuple[str, str], SavedResponse] = {}

    @staticmethod
    def storage_key(request: CheckoutRequest) -> tuple[str, str]:
        """The account id comes from the authenticated session, never the body,
        so one customer cannot name another customer's key space."""
        return (request.account_id, request.idempotency_key)

    def checkout(self, request: CheckoutRequest) -> CheckoutResponse:
        key = self.storage_key(request)
        fingerprint = body_fingerprint(request.body)
        saved = self.saved_responses.get(key)
        if saved is not None:
            return self.replay_or_refuse(saved, fingerprint)
        order = self.order_book.place(request.account_id, request.body)
        response = CheckoutResponse(STATUS_CREATED, order)
        self.saved_responses[key] = SavedResponse(fingerprint, response)
        return response

    @staticmethod
    def replay_or_refuse(saved: SavedResponse, fingerprint: str) -> CheckoutResponse:
        """Replay a true retry; refuse a reused key that carries a different order.

        Replaying the old order for a new body would silently drop the new
        order, which is the same failure as the original bug, just per account.
        """
        if saved.fingerprint != fingerprint:
            error = {"error": "Idempotency-Key was already used for a different request"}
            return CheckoutResponse(STATUS_KEY_REUSED_WITH_DIFFERENT_BODY, error)
        return CheckoutResponse(saved.response.status, saved.response.body, replayed=True)
