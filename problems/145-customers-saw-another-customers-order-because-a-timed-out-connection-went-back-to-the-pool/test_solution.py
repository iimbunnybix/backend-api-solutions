import unittest

from solution import (READ_TIMEOUT_SECONDS, ConnectionPool, FakeClock, FakeConnection,
                      FakeOrderApi, ReadTimeout, ResponseMismatch, Response,
                      check_response_matches, fixed_fetch, naive_fetch)

SLOW_SECONDS = 3.0  # the order API stalls for Alice's request


def make_pool() -> ConnectionPool:
    api = FakeOrderApi(slow_paths={"/orders/alice": SLOW_SECONDS})
    return ConnectionPool(FakeClock(), api)


def alice_times_out_then_bob_asks(fetch) -> tuple[ConnectionPool, str]:
    """Alice's request times out; one second later Bob's request runs."""
    pool = make_pool()
    try:
        fetch(pool, "req-alice", "/orders/alice")
        raise AssertionError("Alice's slow request should have timed out")
    except ReadTimeout:
        pass
    pool.clock.now += 1.0
    return pool, fetch(pool, "req-bob", "/orders/bob")


class ReproduceProblem(unittest.TestCase):
    def test_bob_is_shown_alices_orders_after_her_request_timed_out(self):
        _, body = alice_times_out_then_bob_asks(naive_fetch)
        self.assertEqual(body, "orders of alice")

    def test_timed_out_connection_is_put_back_in_the_pool(self):
        pool = make_pool()
        with self.assertRaises(ReadTimeout):
            naive_fetch(pool, "req-alice", "/orders/alice")
        self.assertEqual(len(pool.idle), 1)
        self.assertEqual(len(pool.idle[0].in_flight), 1)


class FixDiscardFailedConnections(unittest.TestCase):
    def test_bob_gets_his_own_orders_after_alices_timeout(self):
        _, body = alice_times_out_then_bob_asks(fixed_fetch)
        self.assertEqual(body, "orders of bob")

    def test_timed_out_connection_is_closed_and_a_new_one_opened(self):
        pool, _ = alice_times_out_then_bob_asks(fixed_fetch)
        self.assertEqual(pool.opened, 2)

    def test_healthy_connection_is_still_reused(self):
        pool = make_pool()
        fixed_fetch(pool, "req-1", "/orders/bob")
        fixed_fetch(pool, "req-2", "/orders/carol")
        self.assertEqual(pool.opened, 1)

    def test_fast_request_is_not_affected_by_the_timeout(self):
        pool = make_pool()
        self.assertEqual(fixed_fetch(pool, "req-1", "/orders/bob"), "orders of bob")

    def test_slow_request_within_the_timeout_succeeds(self):
        api = FakeOrderApi(slow_paths={"/orders/alice": READ_TIMEOUT_SECONDS})
        pool = ConnectionPool(FakeClock(), api)
        self.assertEqual(fixed_fetch(pool, "req-1", "/orders/alice"), "orders of alice")


class FixRequestIdCheck(unittest.TestCase):
    def test_response_for_another_request_is_rejected(self):
        with self.assertRaises(ResponseMismatch):
            check_response_matches(Response("req-alice", "orders of alice"), "req-bob")

    def test_mismatched_response_closes_the_connection(self):
        pool = make_pool()
        # A connection that already carries someone else's late answer.
        stale = FakeConnection(pool.clock, pool.api, connection_id=99)
        stale.send("req-alice", "/orders/carol")
        pool.idle.append(stale)
        with self.assertRaises(ResponseMismatch):
            fixed_fetch(pool, "req-bob", "/orders/bob")
        self.assertTrue(stale.closed)
        self.assertEqual(pool.idle, [])


if __name__ == "__main__":
    unittest.main()
