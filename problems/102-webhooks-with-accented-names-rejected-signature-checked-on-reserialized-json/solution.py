"""Verify webhook signatures over the raw request bytes, not re-encoded JSON.

A payment provider signs each webhook with HMAC-SHA256 over the exact bytes
it sends. Our receiver parsed the JSON first and then signed json.dumps() of
the parsed object. Re-encoding changes bytes whenever the provider's encoding
differs from Python's (UTF-8 "é" becomes "\\u00e9", 10.10 becomes 10.1), so
those genuine webhooks were rejected as forged. The fix computes the HMAC on
the raw body exactly as received, compares in constant time, then parses.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass

SIGNATURE_HEADER = "X-Signature"


class InvalidSignature(Exception):
    """The webhook was not signed by the provider (respond 400/401)."""


@dataclass(frozen=True)
class WebhookRequest:
    """What the web framework hands the handler: raw body plus headers."""

    raw_body: bytes
    headers: dict[str, str]


def sign(secret: bytes, body: bytes) -> str:
    """Hex HMAC-SHA256 of the body, as the provider computes it."""
    return hmac.new(secret, body, hashlib.sha256).hexdigest()


def provider_send(secret: bytes, event_json_text: str) -> WebhookRequest:
    """Simulate the provider: encode its JSON text as UTF-8 and sign the bytes."""
    body = event_json_text.encode("utf-8")
    return WebhookRequest(body, {SIGNATURE_HEADER: sign(secret, body)})


def naive_handle_webhook(secret: bytes, request: WebhookRequest) -> dict:
    """Original handler: parse, re-serialize, and sign the re-serialized text."""
    event = json.loads(request.raw_body)
    # BUG: json.dumps output is not the bytes the provider signed.
    reencoded = json.dumps(event).encode("utf-8")
    expected = sign(secret, reencoded)
    if not hmac.compare_digest(expected, request.headers.get(SIGNATURE_HEADER, "")):
        raise InvalidSignature("signature mismatch")
    return event


def verify_signature(secret: bytes, raw_body: bytes, received_signature: str) -> None:
    """Raise unless ``received_signature`` is the HMAC of the exact raw bytes."""
    expected = sign(secret, raw_body)
    # compare_digest takes the same time wherever the strings differ, so an
    # attacker cannot discover the signature one character at a time.
    if not hmac.compare_digest(expected, received_signature):
        raise InvalidSignature("signature mismatch")


def handle_webhook(secret: bytes, request: WebhookRequest) -> dict:
    """Fixed handler: verify the untouched body first, only then parse it."""
    received = request.headers.get(SIGNATURE_HEADER)
    if not received:
        raise InvalidSignature(f"missing {SIGNATURE_HEADER} header")
    verify_signature(secret, request.raw_body, received)
    return json.loads(request.raw_body)
