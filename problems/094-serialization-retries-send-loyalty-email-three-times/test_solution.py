import random
import unittest

from solution import (MAX_ATTEMPTS, EmailOutbox, FakeDatabase, SerializationFailure,
                      award_points, naive_award_points, naive_run_in_transaction,
                      run_in_transaction)

ORDER_AMOUNT_RUPEES = 2_500     # earns 25 points
CHECKOUTS_DURING_SALE = 1_000
SEED = 94


def conflicts_during_sale() -> list[int]:
    """Serialization failures each checkout hits before committing (0-2)."""
    rng = random.Random(SEED)
    conflicts = []
    for _ in range(CHECKOUTS_DURING_SALE):
        roll = rng.random()
        if roll < 0.05:
            conflicts.append(2)
        elif roll < 0.20:
            conflicts.append(1)
        else:
            conflicts.append(0)
    return conflicts


def naive_checkout(db: FakeDatabase, email: EmailOutbox, customer: str = "cust-7") -> None:
    naive_run_in_transaction(
        db, lambda tx_db: naive_award_points(tx_db, email, customer, ORDER_AMOUNT_RUPEES))


def fixed_checkout(db: FakeDatabase, email: EmailOutbox, customer: str = "cust-7") -> None:
    run_in_transaction(
        db, lambda tx: award_points(tx, email, customer, ORDER_AMOUNT_RUPEES))


def emails_sent_during_sale(checkout) -> tuple[int, int]:
    """Run every checkout of the sale; return (emails sent, transactions committed)."""
    emails, commits = 0, 0
    for number, conflicts in enumerate(conflicts_during_sale()):
        db = FakeDatabase(conflicts_before_success=conflicts)
        outbox = EmailOutbox()
        checkout(db, outbox, f"cust-{number}")
        emails += len(outbox.sent)
        commits += db.commits
    return emails, commits


class ReproduceProblem(unittest.TestCase):
    def test_three_attempts_send_three_emails(self):
        db, outbox = FakeDatabase(conflicts_before_success=2), EmailOutbox()
        naive_checkout(db, outbox)
        self.assertEqual(len(outbox.sent), 3)

    def test_points_are_still_written_only_once(self):
        db, outbox = FakeDatabase(conflicts_before_success=2), EmailOutbox()
        naive_checkout(db, outbox)
        self.assertEqual(db.committed, {"points:cust-7": 25})

    def test_a_sale_sends_more_emails_than_committed_checkouts(self):
        self.assertEqual(emails_sent_during_sale(naive_checkout), (1_238, 1_000))


class FixAfterCommitCallbacks(unittest.TestCase):
    def test_three_attempts_send_one_email(self):
        db, outbox = FakeDatabase(conflicts_before_success=2), EmailOutbox()
        fixed_checkout(db, outbox)
        self.assertEqual(outbox.sent, ["cust-7: you earned 25 points"])
        self.assertEqual(db.committed, {"points:cust-7": 25})

    def test_a_sale_sends_one_email_per_committed_checkout(self):
        self.assertEqual(emails_sent_during_sale(fixed_checkout), (1_000, 1_000))

    def test_first_try_commit_sends_one_email(self):
        db, outbox = FakeDatabase(), EmailOutbox()
        fixed_checkout(db, outbox)
        self.assertEqual(len(outbox.sent), 1)


class EdgeCases(unittest.TestCase):
    def test_giving_up_after_max_attempts_sends_no_email(self):
        db, outbox = FakeDatabase(conflicts_before_success=MAX_ATTEMPTS), EmailOutbox()
        with self.assertRaises(SerializationFailure):
            fixed_checkout(db, outbox)
        self.assertEqual(outbox.sent, [])
        self.assertEqual(db.committed, {})

    def test_application_error_rolls_back_and_sends_no_email(self):
        db, outbox = FakeDatabase(), EmailOutbox()

        def work(tx):
            award_points(tx, outbox, "cust-7", ORDER_AMOUNT_RUPEES)
            raise ValueError("coupon expired")

        with self.assertRaises(ValueError):
            run_in_transaction(db, work)
        self.assertEqual(outbox.sent, [])
        self.assertEqual(db.committed, {})

    def test_callbacks_run_in_registration_order(self):
        db, outbox = FakeDatabase(conflicts_before_success=1), EmailOutbox()

        def work(tx):
            tx.on_commit(lambda: outbox.send("first"))
            tx.on_commit(lambda: outbox.send("second"))

        run_in_transaction(db, work)
        self.assertEqual(outbox.sent, ["first", "second"])


if __name__ == "__main__":
    unittest.main()
