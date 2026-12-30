"""Keep checkout progress when the session no longer fits in a cookie.

The checkout wizard kept all its state (cart, address, delivery choice) in a
signed cookie. Browsers silently ignore a ``Set-Cookie`` whose name plus value
is longer than 4096 bytes and keep sending the OLD cookie, so shoppers with
big carts were bounced back to an earlier step with no error anywhere.

The fix keeps the state on the server and puts only a random session id in
the cookie, and ``checked_set_cookie`` refuses to emit an oversized cookie so
the failure is loud instead of silent.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass, field

# Browsers enforce at least 4096 bytes for name + value (RFC 6265, section 6.1)
# and in practice drop anything larger without telling the server.
COOKIE_LIMIT_BYTES = 4096
SESSION_COOKIE = "checkout"
SESSION_ID_BYTES = 32


class CookieTooLarge(ValueError):
    """Raised instead of sending a cookie the browser would silently drop."""


@dataclass
class FakeBrowser:
    """Stores cookies the way browsers do, including the silent size limit."""
    cookies: dict[str, str] = field(default_factory=dict)
    dropped: int = 0

    def receive(self, name: str, value: str) -> None:
        """Apply a Set-Cookie; an oversized one is ignored and the old one kept."""
        if len((name + value).encode()) > COOKIE_LIMIT_BYTES:
            self.dropped += 1
            return
        self.cookies[name] = value


def sign(payload: bytes, key: bytes) -> str:
    """base64(payload) + "." + base64(HMAC) so the client cannot edit it."""
    tag = hmac.new(key, payload, hashlib.sha256).digest()
    return (base64.urlsafe_b64encode(payload).decode() + "."
            + base64.urlsafe_b64encode(tag).decode())


def unsign(value: str, key: bytes) -> bytes | None:
    """The payload if the signature is valid, otherwise None."""
    encoded_payload, _, encoded_tag = value.partition(".")
    try:
        payload = base64.urlsafe_b64decode(encoded_payload)
        tag = base64.urlsafe_b64decode(encoded_tag)
    except ValueError:
        return None
    expected = hmac.new(key, payload, hashlib.sha256).digest()
    return payload if hmac.compare_digest(tag, expected) else None


class NaiveCookieSessions:
    """Original: the whole checkout state lives in the signed cookie."""

    def __init__(self) -> None:
        self.key = secrets.token_bytes(32)

    def load(self, browser: FakeBrowser) -> dict:
        """Read the state back from the cookie the browser sent."""
        payload = unsign(browser.cookies.get(SESSION_COOKIE, ""), self.key)
        return json.loads(payload) if payload else {}

    def save(self, browser: FakeBrowser, state: dict) -> None:
        """Send the whole state back; nothing checks how big it got."""
        payload = json.dumps(state, separators=(",", ":")).encode()
        browser.receive(SESSION_COOKIE, sign(payload, self.key))


def checked_set_cookie(browser: FakeBrowser, name: str, value: str) -> None:
    """Send a cookie, but fail loudly if the browser would drop it."""
    size = len((name + value).encode())
    if size > COOKIE_LIMIT_BYTES:
        raise CookieTooLarge(f"cookie {name!r} is {size} bytes, limit {COOKIE_LIMIT_BYTES}")
    browser.receive(name, value)


class ServerSideSessions:
    """Fix: state stays on the server; the cookie holds only a random id."""

    def __init__(self) -> None:
        self.store: dict[str, dict] = {}

    def load(self, browser: FakeBrowser) -> dict:
        """Look the state up by the id in the cookie (empty if unknown)."""
        session_id = browser.cookies.get(SESSION_COOKIE, "")
        return dict(self.store.get(session_id, {}))

    def save(self, browser: FakeBrowser, state: dict) -> None:
        """Store the state; issue an id only the first time."""
        session_id = browser.cookies.get(SESSION_COOKIE)
        if session_id not in self.store:
            session_id = secrets.token_urlsafe(SESSION_ID_BYTES)
            checked_set_cookie(browser, SESSION_COOKIE, session_id)
        self.store[session_id] = dict(state)


def cart_items(count: int) -> list[dict]:
    """A realistic cart line: SKU, product name, options, quantity, price."""
    items = []
    for index in range(count):
        items.append({"sku": f"SKU-{index:05d}", "name": "Organic cotton crew-neck t-shirt",
                      "size": "M", "colour": "navy", "qty": 1, "price_cents": 1999})
    return items


def run_checkout(sessions: NaiveCookieSessions | ServerSideSessions,
                 browser: FakeBrowser, item_count: int) -> dict:
    """Walk cart -> address -> delivery; return the state the payment page sees."""
    steps = [
        ("cart", {"items": cart_items(item_count)}),
        ("address", {"address": {"name": "Asha Rao", "line1": "12 Park Street",
                                 "city": "Pune", "postcode": "411001"}}),
        ("delivery", {"delivery": "next-day"}),
    ]
    for step_name, data in steps:
        state = sessions.load(browser)
        state.update(data)
        state["step"] = step_name
        sessions.save(browser, state)
    return sessions.load(browser)
