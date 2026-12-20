import threading
import time
import unittest

from solution import (DEFAULT_WAIT_TIMEOUT_SECONDS, NaiveSingleFlight, SingleFlight,
                      WaitTimeout)

PRODUCT_KEY = "product:42"
WAITING_REQUESTS = 5
# Short stand-in for the incident's 30-second timeout so tests stay fast.
SHORT_TIMEOUT_SECONDS = 0.2
# Generous upper bound for "should finish right away" checks.
JOIN_TIMEOUT_SECONDS = 2.0


class ProductServiceDown(Exception):
    pass


class GatedLoader:
    """A fake product-service call that blocks until the test opens the gate.

    Holding the leader inside the loader lets the test line up waiters first,
    so the race happens the same way on every run.
    """

    def __init__(self, fail: bool) -> None:
        self.fail = fail
        self.started = threading.Event()
        self.gate = threading.Event()
        self.calls = 0

    def __call__(self) -> dict:
        self.calls += 1
        self.started.set()
        self.gate.wait(JOIN_TIMEOUT_SECONDS)
        if self.fail:
            raise ProductServiceDown("product service returned 503")
        return {"id": 42, "name": "Kettle"}


class Outcome:
    """What one simulated request got back, and how long it took."""

    def __init__(self) -> None:
        self.value = None
        self.error: BaseException | None = None
        self.seconds = 0.0


def run_request(flight, loader, timeout: float) -> tuple[threading.Thread, Outcome]:
    outcome = Outcome()

    def target() -> None:
        started = time.monotonic()
        try:
            outcome.value = flight.get(PRODUCT_KEY, loader, timeout)
        except BaseException as error:
            outcome.error = error
        outcome.seconds = time.monotonic() - started

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    return thread, outcome


def wait_until(condition, deadline_seconds: float = JOIN_TIMEOUT_SECONDS) -> None:
    deadline = time.monotonic() + deadline_seconds
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("condition never became true")
        time.sleep(0.001)


def leader_plus_waiters(flight, loader, timeout: float):
    """Start one leader, wait until it is inside the loader, then add waiters."""
    leader = run_request(flight, loader, timeout)
    loader.started.wait(JOIN_TIMEOUT_SECONDS)
    waiters = [run_request(flight, loader, timeout) for _ in range(WAITING_REQUESTS)]
    wait_until(lambda: flight.waiting_count(PRODUCT_KEY) == WAITING_REQUESTS)
    loader.gate.set()
    for thread, _outcome in [leader] + waiters:
        thread.join(JOIN_TIMEOUT_SECONDS)
    return leader[1], [outcome for _thread, outcome in waiters]


class ReproduceProblem(unittest.TestCase):
    def test_waiters_hang_until_timeout_when_the_leader_fails(self):
        loader = GatedLoader(fail=True)
        leader, waiters = leader_plus_waiters(NaiveSingleFlight(), loader, SHORT_TIMEOUT_SECONDS)
        self.assertIsInstance(leader.error, ProductServiceDown)
        for waiter in waiters:
            self.assertIsInstance(waiter.error, WaitTimeout)
            self.assertGreaterEqual(waiter.seconds, SHORT_TIMEOUT_SECONDS)

    def test_later_requests_also_hang_because_the_entry_is_never_removed(self):
        flight = NaiveSingleFlight()
        loader = GatedLoader(fail=True)
        leader_plus_waiters(flight, loader, SHORT_TIMEOUT_SECONDS)
        loader.fail = False
        with self.assertRaises(WaitTimeout):
            flight.get(PRODUCT_KEY, loader, timeout=0.05)
        # The product service is healthy again but is never even called.
        self.assertEqual(loader.calls, 1)

    def test_incident_timeout_is_thirty_seconds(self):
        self.assertEqual(DEFAULT_WAIT_TIMEOUT_SECONDS, 30.0)


class FixWaitersGetTheLeadersOutcome(unittest.TestCase):
    def test_waiters_get_the_leaders_error_immediately(self):
        loader = GatedLoader(fail=True)
        # A long timeout: if waiters were not woken, the test would take 30 s.
        leader, waiters = leader_plus_waiters(SingleFlight(), loader, DEFAULT_WAIT_TIMEOUT_SECONDS)
        self.assertIsInstance(leader.error, ProductServiceDown)
        for waiter in waiters:
            self.assertIsInstance(waiter.error, ProductServiceDown)
            self.assertLess(waiter.seconds, JOIN_TIMEOUT_SECONDS)

    def test_one_failure_calls_the_service_once_not_once_per_request(self):
        loader = GatedLoader(fail=True)
        leader_plus_waiters(SingleFlight(), loader, DEFAULT_WAIT_TIMEOUT_SECONDS)
        self.assertEqual(loader.calls, 1)

    def test_next_request_after_a_failure_retries_the_service(self):
        flight = SingleFlight()
        loader = GatedLoader(fail=True)
        leader_plus_waiters(flight, loader, SHORT_TIMEOUT_SECONDS)
        loader.fail = False
        self.assertEqual(flight.get(PRODUCT_KEY, loader, timeout=0.05)["name"], "Kettle")
        self.assertEqual(loader.calls, 2)

    def test_success_is_shared_with_all_waiters(self):
        loader = GatedLoader(fail=False)
        leader, waiters = leader_plus_waiters(SingleFlight(), loader, SHORT_TIMEOUT_SECONDS)
        self.assertEqual(leader.value["name"], "Kettle")
        for waiter in waiters:
            self.assertIs(waiter.value, leader.value)
        self.assertEqual(loader.calls, 1)

    def test_no_in_flight_entry_is_left_behind(self):
        flight = SingleFlight()
        leader_plus_waiters(flight, GatedLoader(fail=True), SHORT_TIMEOUT_SECONDS)
        self.assertEqual(flight.waiting_count(PRODUCT_KEY), 0)
        self.assertEqual(flight._calls, {})


class EdgeCases(unittest.TestCase):
    def test_single_request_error_is_raised_to_the_caller(self):
        loader = GatedLoader(fail=True)
        loader.gate.set()
        with self.assertRaises(ProductServiceDown):
            SingleFlight().get(PRODUCT_KEY, loader)

    def test_waiter_still_times_out_if_the_leader_is_truly_stuck(self):
        flight = SingleFlight()
        loader = GatedLoader(fail=False)
        leader = run_request(flight, loader, SHORT_TIMEOUT_SECONDS)
        loader.started.wait(JOIN_TIMEOUT_SECONDS)
        with self.assertRaises(WaitTimeout):
            flight.get(PRODUCT_KEY, loader, timeout=0.05)
        loader.gate.set()
        leader[0].join(JOIN_TIMEOUT_SECONDS)

    def test_different_keys_do_not_share_a_call(self):
        flight = SingleFlight()
        self.assertEqual(flight.get("a", lambda: 1), 1)
        self.assertEqual(flight.get("b", lambda: 2), 2)


if __name__ == "__main__":
    unittest.main()
