import copy
import os
import unittest

from solution import DatabaseSocket, ForkSafeConnection, NaiveConnection

ORDERS_BY_CUSTOMER = {"asha": "asha: 1 laptop", "ben": "ben: 3 books"}
PARENT_PROCESS_ID = 100
WORKER_A_PROCESS_ID = 101
WORKER_B_PROCESS_ID = 102


class FakeDatabase:
    """Counts the connections it accepts."""

    def __init__(self) -> None:
        self.opened_sockets: list[DatabaseSocket] = []

    def connect(self) -> DatabaseSocket:
        socket = DatabaseSocket(ORDERS_BY_CUSTOMER)
        self.opened_sockets.append(socket)
        return socket


class FakeProcess:
    """Knows its own process id, like os.getpid does in a real process."""

    def __init__(self, process_id: int) -> None:
        self.process_id = process_id

    def get_id(self) -> int:
        return self.process_id


def fork_naive(parent: NaiveConnection) -> NaiveConnection:
    """After a fork the child has a copy of the object but the same socket."""
    return copy.copy(parent)


def fork_safe(parent: ForkSafeConnection, child_process_id: int) -> ForkSafeConnection:
    """The same copy, now running in a process with a different id."""
    child = copy.copy(parent)
    child.current_process_id = FakeProcess(child_process_id).get_id
    return child


def answers_when_b_reads_first(worker_a, worker_b) -> tuple[str, str]:
    """A asks for Asha, B asks for Ben, and B happens to read first."""
    worker_a.socket().send_query("asha")
    worker_b.socket().send_query("ben")
    answer_for_b = worker_b.socket().read_answer()
    answer_for_a = worker_a.socket().read_answer()
    return answer_for_a, answer_for_b


class ReproduceProblem(unittest.TestCase):
    def test_two_workers_receive_each_others_answers(self):
        parent = NaiveConnection(FakeDatabase().connect)
        answers = answers_when_b_reads_first(fork_naive(parent), fork_naive(parent))
        self.assertEqual(answers, ("ben: 3 books", "asha: 1 laptop"))

    def test_all_workers_share_one_database_connection(self):
        database = FakeDatabase()
        parent = NaiveConnection(database.connect)
        self.assertIs(fork_naive(parent).socket(), fork_naive(parent).socket())
        self.assertEqual(len(database.opened_sockets), 1)

    def test_a_single_worker_never_shows_the_bug(self):
        worker = NaiveConnection(FakeDatabase().connect)
        worker.socket().send_query("asha")
        self.assertEqual(worker.socket().read_answer(), "asha: 1 laptop")


class FixOneConnectionPerProcess(unittest.TestCase):
    def setUp(self):
        self.database = FakeDatabase()
        self.parent = ForkSafeConnection(self.database.connect, FakeProcess(PARENT_PROCESS_ID).get_id)

    def test_each_worker_receives_its_own_answer(self):
        worker_a = fork_safe(self.parent, WORKER_A_PROCESS_ID)
        worker_b = fork_safe(self.parent, WORKER_B_PROCESS_ID)
        answers = answers_when_b_reads_first(worker_a, worker_b)
        self.assertEqual(answers, ("asha: 1 laptop", "ben: 3 books"))

    def test_socket_opened_before_the_fork_is_not_reused_by_the_child(self):
        parent_socket = self.parent.socket()
        worker = fork_safe(self.parent, WORKER_A_PROCESS_ID)
        self.assertIsNot(worker.socket(), parent_socket)

    def test_child_leaves_the_parents_session_open(self):
        parent_socket = self.parent.socket()
        fork_safe(self.parent, WORKER_A_PROCESS_ID).socket()
        self.assertFalse(parent_socket.is_closed)
        self.assertIs(self.parent.socket(), parent_socket)

    def test_one_process_keeps_reusing_its_connection(self):
        worker = fork_safe(self.parent, WORKER_A_PROCESS_ID)
        self.assertIs(worker.socket(), worker.socket())
        self.assertEqual(len(self.database.opened_sockets), 1)

    def test_loading_the_app_does_not_connect(self):
        self.assertEqual(self.database.opened_sockets, [])

    @unittest.skipUnless(hasattr(os, "fork"), "needs a system with fork")
    def test_a_really_forked_child_opens_its_own_connection(self):
        connection = ForkSafeConnection(self.database.connect)
        parent_socket = connection.socket()
        child_process_id = os.fork()
        if child_process_id == 0:
            # Leave with os._exit so the child does not run the other tests.
            os._exit(0 if connection.socket() is not parent_socket else 1)
        _, wait_status = os.waitpid(child_process_id, 0)
        self.assertEqual(os.waitstatus_to_exitcode(wait_status), 0)


if __name__ == "__main__":
    unittest.main()
