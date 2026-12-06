"""Long-poll endpoint that checks for messages, then starts waiting.

The support-chat API answers ``GET /poll`` by returning queued messages, or,
when there are none, by waiting up to 30 seconds for one. The original code
checked the queue, released the lock and only then registered itself as a
waiter. A message published in that gap woke nobody, so the poll slept the
whole timeout and the customer saw the agent's reply 30 seconds late.

The fix checks and waits under one ``threading.Condition``: ``wait_for``
tests "is there a message after my cursor?" while holding the lock and only
releases it as part of going to sleep, so a publish either happens before the
check (and is seen) or wakes the sleeper. Clients pass the sequence number of
the last message they saw, so a message published between two polls is never
missed either.
"""
from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

DEFAULT_POLL_TIMEOUT_SECONDS = 30.0
# How many recent messages the fixed hub keeps for clients catching up.
HISTORY_LIMIT = 1_000


@dataclass(frozen=True)
class Message:
    """One chat message with its position in the conversation."""

    sequence: int
    text: str


@dataclass(frozen=True)
class PollResult:
    """What one long-poll returned and whether it gave up waiting."""

    messages: list[Message]
    timed_out: bool


class NaiveMessageHub:
    """Original hub: a pending queue plus a list of sleeping pollers."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: list[Message] = []
        self._waiters: list[threading.Event] = []
        self._next_sequence = 1

    def publish(self, text: str) -> None:
        """Queue a message and wake every poller registered right now."""
        with self._lock:
            self._pending.append(Message(self._next_sequence, text))
            self._next_sequence += 1
            waiters_to_wake = self._waiters
            self._waiters = []
        for waiter in waiters_to_wake:
            waiter.set()

    def poll(self, timeout: float = DEFAULT_POLL_TIMEOUT_SECONDS,
             race_window: Callable[[], None] | None = None) -> PollResult:
        """Return pending messages, waiting up to ``timeout`` if there are none.

        ``race_window`` runs in the gap between the check and the wait; tests
        use it to publish at exactly the unlucky moment.
        """
        with self._lock:
            if self._pending:
                return PollResult(self._take_pending(), timed_out=False)
        # BUG: the lock is released here. A publish now sees no waiters.
        if race_window is not None:
            race_window()
        waiter = threading.Event()
        with self._lock:
            self._waiters.append(waiter)
        woken = waiter.wait(timeout)
        with self._lock:
            return PollResult(self._take_pending(), timed_out=not woken)

    def _take_pending(self) -> list[Message]:
        """Remove and return every queued message (caller holds the lock)."""
        messages = self._pending
        self._pending = []
        return messages


class MessageHub:
    """Fixed hub: cursor-based polls that check and wait atomically."""

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._history: deque[Message] = deque(maxlen=HISTORY_LIMIT)
        self._latest_sequence = 0

    def publish(self, text: str) -> int:
        """Append a message, wake all pollers and return its sequence number."""
        with self._condition:
            self._latest_sequence += 1
            self._history.append(Message(self._latest_sequence, text))
            self._condition.notify_all()
            return self._latest_sequence

    def poll(self, after_sequence: int,
             timeout: float = DEFAULT_POLL_TIMEOUT_SECONDS) -> PollResult:
        """Return messages newer than ``after_sequence``, waiting if none yet.

        ``wait_for`` evaluates the condition while holding the lock and
        re-checks it after every wake-up, so there is no gap in which a
        publish can slip past unseen.
        """
        with self._condition:
            has_new = self._condition.wait_for(
                lambda: self._latest_sequence > after_sequence, timeout)
            return PollResult(self._messages_after(after_sequence), timed_out=not has_new)

    def _messages_after(self, after_sequence: int) -> list[Message]:
        """Messages with a sequence number above the cursor, oldest first."""
        newer = []
        for message in self._history:
            if message.sequence > after_sequence:
                newer.append(message)
        return newer
