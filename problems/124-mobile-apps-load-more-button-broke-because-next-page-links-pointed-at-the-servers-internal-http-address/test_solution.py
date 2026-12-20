import unittest
from urllib.parse import parse_qsl, urlsplit

from solution import (PUBLIC_BASE_URL, IncomingRequest, Order, cursor_from_query,
                      limit_from_query, list_orders_page, naive_next_link, next_link,
                      origin_of)

APP_SERVER_ADDRESS = "10.0.0.5:8080"
TOTAL_ORDERS = 45
PAGE_SIZE = 20
ORDERS = [Order(order_id) for order_id in range(1, TOTAL_ORDERS + 1)]


class Unreachable(Exception):
    """The phone cannot open this URL (private address / plain HTTP)."""


class FakeLoadBalancer:
    """Terminates TLS for the public origin and forwards plain HTTP to the app.

    Like real proxies it rewrites Host to the backend address and adds
    X-Forwarded-* headers. Any URL outside the public origin is unreachable
    from the internet, which is what the phone experienced.
    """

    def __init__(self, link_builder):
        self.link_builder = link_builder

    def fetch(self, url: str) -> dict:
        if origin_of(url) != PUBLIC_BASE_URL:
            raise Unreachable(url)
        parts = urlsplit(url)
        forwarded = IncomingRequest(
            scheme="http", host=APP_SERVER_ADDRESS, path=parts.path, query=parts.query,
            headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": parts.netloc},
        )
        return orders_endpoint(forwarded, self.link_builder)


def orders_endpoint(request: IncomingRequest, link_builder) -> dict:
    limit = limit_from_query(request.query, default=PAGE_SIZE)
    page, cursor = list_orders_page(ORDERS, cursor_from_query(request.query), limit)
    body = {"orders": [order.order_id for order in page], "next": None}
    if cursor is not None:
        body["next"] = link_builder(request, cursor)
    return body


def load_all_orders(balancer: FakeLoadBalancer) -> list[int]:
    """What the app's "load more" does: follow next links until there are none."""
    collected: list[int] = []
    url = f"{PUBLIC_BASE_URL}/v1/orders?limit={PAGE_SIZE}"
    while url is not None:
        body = balancer.fetch(url)
        collected.extend(body["orders"])
        url = body["next"]
    return collected


def behind_proxy(query: str = "", headers: dict | None = None) -> IncomingRequest:
    return IncomingRequest("http", APP_SERVER_ADDRESS, "/v1/orders", query, headers or {})


class ReproduceProblem(unittest.TestCase):
    def test_next_link_points_at_the_internal_http_address(self):
        link = naive_next_link(behind_proxy("limit=20"), "20")
        self.assertEqual(link, "http://10.0.0.5:8080/v1/orders?limit=20&cursor=20")

    def test_load_more_fails_after_the_first_page(self):
        balancer = FakeLoadBalancer(naive_next_link)
        first_page = balancer.fetch(f"{PUBLIC_BASE_URL}/v1/orders?limit={PAGE_SIZE}")
        self.assertEqual(len(first_page["orders"]), PAGE_SIZE)
        with self.assertRaises(Unreachable):
            load_all_orders(balancer)


class FixLinksUsePublicBaseUrl(unittest.TestCase):
    def test_next_link_uses_the_public_https_origin(self):
        link = next_link(behind_proxy("limit=20"), "20")
        self.assertEqual(link, "https://api.shop.example/v1/orders?limit=20&cursor=20")

    def test_load_more_reaches_every_order(self):
        self.assertEqual(load_all_orders(FakeLoadBalancer(next_link)), list(range(1, TOTAL_ORDERS + 1)))

    def test_filters_are_kept_on_the_next_page(self):
        link = next_link(behind_proxy("status=shipped&limit=20"), "20")
        self.assertEqual(parse_qsl(urlsplit(link).query),
                         [("status", "shipped"), ("limit", "20"), ("cursor", "20")])

    def test_old_cursor_is_replaced_not_duplicated(self):
        link = next_link(behind_proxy("limit=20&cursor=20"), "40")
        self.assertEqual(urlsplit(link).query, "limit=20&cursor=40")

    def test_spoofed_forwarded_host_does_not_reach_the_link(self):
        request = behind_proxy("limit=20", {"X-Forwarded-Host": "evil.example",
                                            "X-Forwarded-Proto": "http"})
        self.assertEqual(origin_of(next_link(request, "20")), PUBLIC_BASE_URL)


class EdgeCases(unittest.TestCase):
    def test_trailing_slash_in_base_url_does_not_double_the_slash(self):
        link = next_link(behind_proxy(), "5", public_base_url="https://api.shop.example/")
        self.assertEqual(link, "https://api.shop.example/v1/orders?cursor=5")

    def test_special_characters_in_filters_are_encoded(self):
        link = next_link(behind_proxy("q=tea+%26+cakes"), "5")
        self.assertEqual(dict(parse_qsl(urlsplit(link).query))["q"], "tea & cakes")

    def test_last_page_has_no_next_link(self):
        body = orders_endpoint(behind_proxy("limit=20&cursor=40"), next_link)
        self.assertEqual(body["orders"], [41, 42, 43, 44, 45])
        self.assertIsNone(body["next"])

    def test_exact_multiple_of_page_size_ends_without_empty_page(self):
        page, cursor = list_orders_page(ORDERS[:40], after_id=20, limit=20)
        self.assertEqual(len(page), 20)
        self.assertIsNone(cursor)

    def test_empty_order_list_returns_empty_page_and_no_cursor(self):
        self.assertEqual(list_orders_page([], after_id=0, limit=20), ([], None))


if __name__ == "__main__":
    unittest.main()
