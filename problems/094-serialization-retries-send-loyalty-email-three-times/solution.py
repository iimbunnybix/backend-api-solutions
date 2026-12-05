"""Retried database transactions that send the same email several times.

The checkout code runs under SERIALIZABLE isolation and retries the whole
transaction function when the database aborts it with a serialization
failure. The function also sends a "you earned points" email in the middle
of the transaction. Each failed attempt is rolled back, but the email has
already left, so a customer whose transaction needed three attempts got
three emails, two of them for points that were never written.

The fix registers side effects as after-commit callbacks. They are kept in
a list for the current attempt, thrown away on rollback, and run only once
the commit has succeeded, so each committed transaction sends exactly one
email and a rolled-back attempt sends none.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

MAX_ATTEMPTS = 5
POINTS_PER_RUPEE = 0.01  # 1 point for every 100 rupees spent


class SerializationFailure(Exception):
    """The database aborted the transaction; it is safe to retry it."""


class FakeDatabase:
    """A key-value store with transactions that fail to commit N times.

    ``conflicts_before_success`` simulates concurrent checkouts touching the
    same rows: each conflict makes one commit raise SerializationFailure.
    """

    def __init__(self, conflicts_before_success: int = 0) -> None:
        self.committed: dict[str, int] = {}
        self.conflicts_left = conflicts_before_success
        self.commits = 0
        self._pending: dict[str, int] | None = None

    def begin(self) -> None:
        """Start a transaction: writes go to a private copy."""
        self._pending = dict(self.committed)

    def read(self, key: str) -> int:
        """Read inside the transaction."""
        return self._pending.get(key, 0)

    def write(self, key: str, value: int) -> None:
        """Write inside the transaction (invisible until commit)."""
        self._pending[key] = value

    def commit(self) -> None:
        """Publish the writes, or abort with a serialization failure."""
        if self.conflicts_left > 0:
            self.conflicts_left -= 1
            self._pending = None
            raise SerializationFailure("could not serialize access")
        self.committed = self._pending
        self._pending = None
        self.commits += 1

    def rollback(self) -> None:
        """Throw away the transaction's writes."""
        self._pending = None


@dataclass
class EmailOutbox:
    """Fake email provider: records every email that was sent."""
    sent: list[str] = field(default_factory=list)

    def send(self, message: str) -> None:
        """Send an email immediately (cannot be taken back)."""
        self.sent.append(message)


def points_for(amount_rupees: int) -> int:
    """Loyalty points earned for an order amount."""
    return int(amount_rupees * POINTS_PER_RUPEE)


# --- Original: the email is sent inside the retried function -----------------

def naive_award_points(db: FakeDatabase, email: EmailOutbox,
                       customer_id: str, amount_rupees: int) -> None:
    """Add points and send the email straight away."""
    key = f"points:{customer_id}"
    earned = points_for(amount_rupees)
    db.write(key, db.read(key) + earned)
    email.send(f"{customer_id}: you earned {earned} points")


def naive_run_in_transaction(db: FakeDatabase,
                             work: Callable[[FakeDatabase], None]) -> None:
    """Retry the whole function on serialization failure."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        db.begin()
        try:
            work(db)
            db.commit()
            return
        except SerializationFailure:
            if attempt == MAX_ATTEMPTS:
                raise


# --- Fix: side effects wait for a successful commit --------------------------

class Transaction:
    """One attempt: database access plus a list of after-commit callbacks."""

    def __init__(self, db: FakeDatabase) -> None:
        self.db = db
        self._after_commit: list[Callable[[], None]] = []

    def on_commit(self, callback: Callable[[], None]) -> None:
        """Run ``callback`` only if this attempt commits."""
        self._after_commit.append(callback)

    def run_after_commit_callbacks(self) -> None:
        """Called once the commit succeeded."""
        for callback in self._after_commit:
            callback()


def award_points(tx: Transaction, email: EmailOutbox,
                 customer_id: str, amount_rupees: int) -> None:
    """Add points; the email is registered, not sent."""
    key = f"points:{customer_id}"
    earned = points_for(amount_rupees)
    tx.db.write(key, tx.db.read(key) + earned)
    message = f"{customer_id}: you earned {earned} points"
    tx.on_commit(lambda: email.send(message))


def run_in_transaction(db: FakeDatabase,
                       work: Callable[[Transaction], None]) -> None:
    """Retry on serialization failure; side effects run once, after commit."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        # A fresh Transaction per attempt, so callbacks registered by a
        # failed attempt are dropped together with its writes.
        tx = Transaction(db)
        db.begin()
        try:
            work(tx)
            db.commit()
        except SerializationFailure:
            if attempt == MAX_ATTEMPTS:
                raise
            continue
        except Exception:
            db.rollback()
            raise
        tx.run_after_commit_callbacks()
        return
