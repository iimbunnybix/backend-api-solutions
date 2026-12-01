import asyncio
import gc
import unittest

from solution import (BackgroundTaskSupervisor, FakeMailer, SmtpError, SupervisorClosedError,
                      naive_shutdown, naive_signup_handler, signup_handler)

TINY_TIMEOUT = 0.01            # seconds; only used where a task must not finish
USERS = ["ana@example.test", "bo@example.test", "cy@example.test"]


async def let_tasks_run() -> None:
    """Yield to the loop a few times so started tasks can make progress."""
    for _ in range(5):
        await asyncio.sleep(0)


class ReproduceProblem(unittest.TestCase):
    def test_emails_started_just_before_a_deploy_are_never_sent(self):
        async def scenario() -> tuple[list[str], int]:
            mailer = FakeMailer()
            for address in USERS:
                await naive_signup_handler(address, mailer)
            cancelled = await naive_shutdown()   # the deploy stops the pod
            return mailer.sent, cancelled

        sent, cancelled = asyncio.run(scenario())
        self.assertEqual(sent, [])
        self.assertEqual(cancelled, len(USERS))

    def test_failed_email_still_returns_201_and_only_a_generic_message_remains(self):
        async def scenario() -> tuple[dict, list[dict]]:
            loop_messages: list[dict] = []
            asyncio.get_running_loop().set_exception_handler(
                lambda _loop, context: loop_messages.append(context))
            mailer = FakeMailer(failing_addresses={USERS[0]})
            response = await naive_signup_handler(USERS[0], mailer)
            await let_tasks_run()
            gc.collect()
            return response, loop_messages

        response, loop_messages = asyncio.run(scenario())
        self.assertEqual(response["status"], 201)
        # The only trace: asyncio's "never retrieved" note, emitted whenever
        # the task happens to be garbage collected, with no user context.
        self.assertEqual([context["message"] for context in loop_messages],
                         ["Task exception was never retrieved"])


class FixSupervisor(unittest.TestCase):
    def test_shutdown_waits_for_in_flight_emails(self):
        async def scenario() -> tuple[list[str], object]:
            mailer = FakeMailer()
            supervisor = BackgroundTaskSupervisor()
            for address in USERS:
                await signup_handler(address, mailer, supervisor)
            report = await supervisor.shutdown()
            return mailer.sent, report

        sent, report = asyncio.run(scenario())
        self.assertEqual(sent, USERS)
        self.assertEqual(report.finished, len(USERS))
        self.assertEqual(report.unfinished, [])

    def test_failure_is_recorded_and_logged_with_the_task_name(self):
        async def scenario() -> BackgroundTaskSupervisor:
            supervisor = BackgroundTaskSupervisor()
            mailer = FakeMailer(failing_addresses={USERS[1]})
            await signup_handler(USERS[1], mailer, supervisor)
            await let_tasks_run()
            return supervisor

        with self.assertLogs("background_tasks", level="ERROR") as logs:
            supervisor = asyncio.run(scenario())
        self.assertEqual(len(supervisor.failures), 1)
        self.assertEqual(supervisor.failures[0].task_name, f"welcome-email:{USERS[1]}")
        self.assertIsInstance(supervisor.failures[0].error, SmtpError)
        self.assertIn(f"welcome-email:{USERS[1]}", logs.output[0])

    def test_one_failure_does_not_stop_the_other_emails(self):
        async def scenario() -> list[str]:
            supervisor = BackgroundTaskSupervisor()
            mailer = FakeMailer(failing_addresses={USERS[0]})
            for address in USERS:
                await signup_handler(address, mailer, supervisor)
            await supervisor.shutdown()
            return mailer.sent

        with self.assertLogs("background_tasks", level="ERROR"):
            sent = asyncio.run(scenario())
        self.assertEqual(sent, USERS[1:])

    def test_shutdown_reports_tasks_still_running_after_the_timeout(self):
        async def scenario() -> tuple[object, int]:
            supervisor = BackgroundTaskSupervisor()
            mailer = FakeMailer()
            mailer.gate.clear()                 # SMTP server hangs
            await signup_handler(USERS[2], mailer, supervisor)
            report = await supervisor.shutdown(timeout_seconds=TINY_TIMEOUT)
            return report, supervisor.pending_count

        with self.assertLogs("background_tasks", level="WARNING"):
            report, pending = asyncio.run(scenario())
        self.assertEqual(report.unfinished, [f"welcome-email:{USERS[2]}"])
        self.assertEqual(report.finished, 0)
        self.assertEqual(pending, 0)

    def test_finished_tasks_are_not_kept_forever(self):
        async def scenario() -> int:
            supervisor = BackgroundTaskSupervisor()
            await signup_handler(USERS[0], FakeMailer(), supervisor)
            await let_tasks_run()
            return supervisor.pending_count

        self.assertEqual(asyncio.run(scenario()), 0)

    def test_shutdown_with_no_tasks_returns_an_empty_report(self):
        report = asyncio.run(BackgroundTaskSupervisor().shutdown())
        self.assertEqual((report.finished, report.unfinished), (0, []))

    def test_spawning_after_shutdown_is_refused(self):
        async def scenario() -> None:
            supervisor = BackgroundTaskSupervisor()
            await supervisor.shutdown()
            await signup_handler(USERS[0], FakeMailer(), supervisor)

        with self.assertRaises(SupervisorClosedError):
            asyncio.run(scenario())

    def test_spawning_a_function_instead_of_a_coroutine_is_rejected(self):
        async def scenario() -> None:
            BackgroundTaskSupervisor().spawn(FakeMailer().send_welcome, name="oops")

        with self.assertRaises(TypeError):
            asyncio.run(scenario())

    def test_invalid_timeouts_are_rejected(self):
        supervisor = BackgroundTaskSupervisor()
        for bad_timeout in (-1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                asyncio.run(supervisor.shutdown(timeout_seconds=bad_timeout))
        for bad_timeout in ("5", None, True):
            with self.assertRaises(TypeError):
                asyncio.run(supervisor.shutdown(timeout_seconds=bad_timeout))


if __name__ == "__main__":
    unittest.main()
