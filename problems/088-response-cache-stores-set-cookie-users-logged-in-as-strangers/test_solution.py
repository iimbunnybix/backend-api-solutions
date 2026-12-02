import unittest

from solution import Request, Response, is_shareable, naive_gateway, safe_gateway


def session_value(user: str) -> str:
    """Build a fake session id at runtime (no secret-looking literals)."""
    return "sess-" + user


class FakeOrigin:
    """Backend that personalises /account and serves a public /catalog."""

    def __call__(self, request: Request) -> Response:
        if request.path == "/account":
            user = request.headers.get("Cookie", "anonymous").removeprefix("user=")
            return Response(200, f"Account page for {user}", {
                "Cache-Control": "private, max-age=0",
                "Set-Cookie": f"session={session_value(user)}; HttpOnly",
            })
        if request.path == "/catalog":
            return Response(200, "Catalog", {"Cache-Control": "public, max-age=60"})
        return Response(404, "Not found")


def visit(gateway, user: str, path: str) -> Response:
    return gateway.handle(Request(path, {"Cookie": f"user={user}"}))


class ReproduceProblem(unittest.TestCase):
    def test_second_user_receives_first_users_page(self):
        gateway = naive_gateway(FakeOrigin())
        visit(gateway, "alice", "/account")
        response = visit(gateway, "bob", "/account")
        self.assertEqual(response.body, "Account page for alice")

    def test_second_user_receives_first_users_session_cookie(self):
        gateway = naive_gateway(FakeOrigin())
        visit(gateway, "alice", "/account")
        response = visit(gateway, "bob", "/account")
        self.assertIn(session_value("alice"), response.headers["Set-Cookie"])


class FixCacheabilityCheck(unittest.TestCase):
    def test_each_user_gets_their_own_account_page(self):
        gateway = safe_gateway(FakeOrigin())
        visit(gateway, "alice", "/account")
        response = visit(gateway, "bob", "/account")
        self.assertEqual(response.body, "Account page for bob")
        self.assertIn(session_value("bob"), response.headers["Set-Cookie"])

    def test_public_catalog_is_still_cached_for_logged_in_users(self):
        gateway = safe_gateway(FakeOrigin())
        visit(gateway, "alice", "/catalog")
        visit(gateway, "bob", "/catalog")
        self.assertEqual(gateway.origin_calls, 1)

    def test_set_cookie_alone_prevents_storing(self):
        response = Response(200, "x", {"set-cookie": "a=1"})
        self.assertFalse(is_shareable(Request("/p"), response))

    def test_no_store_and_no_cache_prevent_storing(self):
        for directive in ["no-store", "No-Cache", "max-age=60, private"]:
            with self.subTest(directive=directive):
                response = Response(200, "x", {"Cache-Control": directive})
                self.assertFalse(is_shareable(Request("/p"), response))

    def test_authorized_request_without_public_is_not_stored(self):
        request = Request("/p", {"Authorization": "Bearer " + session_value("x")})
        response = Response(200, "x", {"Cache-Control": "max-age=60"})
        self.assertFalse(is_shareable(request, response))

    def test_anonymous_plain_response_is_stored(self):
        response = Response(200, "x", {"Cache-Control": "max-age=60"})
        self.assertTrue(is_shareable(Request("/p"), response))

    def test_non_200_and_non_get_are_not_stored(self):
        self.assertFalse(is_shareable(Request("/p"), Response(404, "x")))
        self.assertFalse(is_shareable(Request("/p", method="POST"), Response(200, "x")))


if __name__ == "__main__":
    unittest.main()
