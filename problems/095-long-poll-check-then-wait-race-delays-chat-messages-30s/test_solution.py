import threading
import time
import unittest

from solution import HISTORY_LIMIT, MessageHub, NaiveMessageHub

# Short timeouts keep the suite fast; production uses 30 seconds.
SHORT_TIMEOUT = 0.3
GENEROUS_TIMEOUT = 5.0


def publish_later(publish, text: str, delay: float = 0.05) -> threading.Thread:
    """Publish from another thread after a short delay, like an agent replying."""
    def reply() -> None:
        time.sleep(delay)
        publish(text)

    thread = threading.Thread(target=reply)
    thread.start()
    return thread


class ReproduceProblem(unittest.TestCase):
    def test_message_published_between_check_and_wait_waits_full_timeout(self):
        hub = NaiveMessageHub()
        result = hub.poll(SHORT_TIMEOUT, race_window=lambda: hub.publish("Your refund is approved"))
        self.assertTrue(result.timed_out)
        self.assertEqual(["Your refund is approved"], [m.text for m in result.messages])

    def test_message_published_while_waiting_wakes_the_naive_poll(self):
        # The naive hub works most of the time, which is why the bug hid.
        hub = NaiveMessageHub()
        thread = publish_later(hub.publish, "hello")
        result = hub.poll(GENEROUS_TIMEOUT)
        thread.join()
        self.assertFalse(result.timed_out)


class FixWithAtomicCheckAndWait(unittest.TestCase):
    def test_message_published_before_poll_returns_immediately(self):
        hub = MessageHub()
        hub.publish("Your refund is approved")
        result = hub.poll(after_sequence=0, timeout=GENEROUS_TIMEOUT)
        self.assertFalse(result.timed_out)
        self.assertEqual(["Your refund is approved"], [m.text for m in result.messages])

    def test_message_published_while_waiting_wakes_the_poll(self):
        hub = MessageHub()
        thread = publish_later(hub.publish, "hello")
        started = time.monotonic()
        result = hub.poll(after_sequence=0, timeout=GENEROUS_TIMEOUT)
        thread.join()
        self.assertFalse(result.timed_out)
        self.assertLess(time.monotonic() - started, GENEROUS_TIMEOUT / 2)

    def test_message_published_between_two_polls_is_not_missed(self):
        hub = MessageHub()
        first = hub.publish("first")
        hub.poll(after_sequence=0, timeout=GENEROUS_TIMEOUT)
        hub.publish("second")  # the client is busy rendering, not polling
        result = hub.poll(after_sequence=first, timeout=GENEROUS_TIMEOUT)
        self.assertEqual(["second"], [m.text for m in result.messages])

    def test_poll_with_no_messages_times_out_empty(self):
        hub = MessageHub()
        result = hub.poll(after_sequence=0, timeout=SHORT_TIMEOUT)
        self.assertTrue(result.timed_out)
        self.assertEqual([], result.messages)

    def test_two_pollers_both_receive_the_same_message(self):
        hub = MessageHub()
        results = []

        def poll_and_record() -> None:
            results.append(hub.poll(after_sequence=0, timeout=GENEROUS_TIMEOUT))

        pollers = [threading.Thread(target=poll_and_record), threading.Thread(target=poll_and_record)]
        for poller in pollers:
            poller.start()
        time.sleep(0.05)
        hub.publish("broadcast")
        for poller in pollers:
            poller.join()
        self.assertEqual([["broadcast"], ["broadcast"]],
                         [[m.text for m in result.messages] for result in results])

    def test_sequence_numbers_increase_by_one(self):
        hub = MessageHub()
        self.assertEqual([1, 2, 3], [hub.publish(text) for text in "abc"])

    def test_history_keeps_only_the_most_recent_messages(self):
        hub = MessageHub()
        for number in range(HISTORY_LIMIT + 5):
            hub.publish(f"message {number}")
        result = hub.poll(after_sequence=0, timeout=SHORT_TIMEOUT)
        self.assertEqual(HISTORY_LIMIT, len(result.messages))
        self.assertEqual(6, result.messages[0].sequence)


if __name__ == "__main__":
    unittest.main()
