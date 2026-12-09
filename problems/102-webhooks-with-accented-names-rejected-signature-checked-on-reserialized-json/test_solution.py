import unittest

from solution import (SIGNATURE_HEADER, InvalidSignature, WebhookRequest, handle_webhook,
                      naive_handle_webhook, provider_send, sign)

# Built at runtime so no real-looking secret is stored in the repository.
SECRET = ("test-" + "webhook-" + "secret").encode()

PLAIN_EVENT = '{"id": "evt_1", "type": "charge.succeeded", "customer": "John Smith", "amount": 2500}'
ACCENTED_EVENT = '{"id": "evt_2", "type": "charge.succeeded", "customer": "José Müller", "amount": 2500}'
DECIMAL_EVENT = '{"id": "evt_3", "type": "charge.succeeded", "customer": "Ann Lee", "fx_rate": 10.10}'
COMPACT_EVENT = '{"id":"evt_4","type":"charge.succeeded","customer":"Ann Lee","amount":2500}'


def tampered(request: WebhookRequest) -> WebhookRequest:
    """Same signature, but the amount in the body was changed."""
    body = request.raw_body.replace(b"2500", b"9999")
    return WebhookRequest(body, request.headers)


class ReproduceProblem(unittest.TestCase):
    def test_plain_ascii_event_happens_to_pass(self):
        event = naive_handle_webhook(SECRET, provider_send(SECRET, PLAIN_EVENT))
        self.assertEqual(event["id"], "evt_1")

    def test_genuine_event_with_accented_name_is_rejected(self):
        with self.assertRaises(InvalidSignature):
            naive_handle_webhook(SECRET, provider_send(SECRET, ACCENTED_EVENT))

    def test_genuine_event_with_trailing_zero_decimal_is_rejected(self):
        with self.assertRaises(InvalidSignature):
            naive_handle_webhook(SECRET, provider_send(SECRET, DECIMAL_EVENT))

    def test_genuine_event_in_compact_format_is_rejected(self):
        with self.assertRaises(InvalidSignature):
            naive_handle_webhook(SECRET, provider_send(SECRET, COMPACT_EVENT))


class FixVerifyRawBody(unittest.TestCase):
    def test_every_genuine_event_is_accepted(self):
        for text in [PLAIN_EVENT, ACCENTED_EVENT, DECIMAL_EVENT, COMPACT_EVENT]:
            with self.subTest(event=text):
                handle_webhook(SECRET, provider_send(SECRET, text))

    def test_accented_name_survives_parsing(self):
        event = handle_webhook(SECRET, provider_send(SECRET, ACCENTED_EVENT))
        self.assertEqual(event["customer"], "José Müller")

    def test_tampered_body_is_rejected(self):
        with self.assertRaises(InvalidSignature):
            handle_webhook(SECRET, tampered(provider_send(SECRET, PLAIN_EVENT)))

    def test_wrong_secret_is_rejected(self):
        request = provider_send(b"some-other-" + b"secret", PLAIN_EVENT)
        with self.assertRaises(InvalidSignature):
            handle_webhook(SECRET, request)

    def test_missing_signature_header_is_rejected(self):
        request = WebhookRequest(PLAIN_EVENT.encode(), {})
        with self.assertRaises(InvalidSignature):
            handle_webhook(SECRET, request)

    def test_signature_of_reencoded_json_is_not_accepted_for_raw_body(self):
        raw = ACCENTED_EVENT.encode("utf-8")
        reencoded_signature = sign(SECRET, b'{"id": "evt_2"}')
        with self.assertRaises(InvalidSignature):
            handle_webhook(SECRET, WebhookRequest(raw, {SIGNATURE_HEADER: reencoded_signature}))


if __name__ == "__main__":
    unittest.main()
