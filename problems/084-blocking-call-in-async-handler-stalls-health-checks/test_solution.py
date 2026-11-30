import asyncio
import unittest

from solution import (RENDER_SECONDS, REPORT_WORKER_THREADS, health_latency_during_reports,
                      make_invoice_handler, make_report_executor, naive_invoice_handler,
                      total_time_for_reports)

# Generous margins so the tests stay reliable on a slow CI machine.
RESPONSIVE_SECONDS = 0.05


class ExecutorTestCase(unittest.TestCase):
    def setUp(self):
        self.executor = make_report_executor()
        self.handler = make_invoice_handler(self.executor)

    def tearDown(self):
        self.executor.shutdown(wait=True)


class ReproduceProblem(unittest.TestCase):
    def test_health_check_waits_for_every_blocking_render(self):
        latency = asyncio.run(health_latency_during_reports(naive_invoice_handler, 3))
        # Three renders ran back to back on the loop thread before the
        # health check could answer.
        self.assertGreaterEqual(latency, 2 * RENDER_SECONDS)

    def test_blocking_renders_run_one_after_another(self):
        elapsed = asyncio.run(total_time_for_reports(naive_invoice_handler, 4))
        self.assertGreaterEqual(elapsed, 4 * RENDER_SECONDS * 0.95)


class FixRunInExecutor(ExecutorTestCase):
    def test_health_check_answers_while_reports_render(self):
        latency = asyncio.run(health_latency_during_reports(self.handler, 3))
        self.assertLess(latency, RESPONSIVE_SECONDS)

    def test_report_content_is_unchanged(self):
        pdf = asyncio.run(self.handler(42))
        self.assertEqual(pdf, b"%PDF invoice 42")

    def test_renders_run_in_parallel_up_to_the_pool_size(self):
        elapsed = asyncio.run(total_time_for_reports(self.handler, REPORT_WORKER_THREADS))
        self.assertLess(elapsed, 2 * RENDER_SECONDS)

    def test_requests_beyond_the_pool_size_queue_but_still_finish(self):
        burst = REPORT_WORKER_THREADS * 2
        elapsed = asyncio.run(total_time_for_reports(self.handler, burst))
        # Two waves of renders, not eight in a row and not eight at once.
        self.assertGreaterEqual(elapsed, 2 * RENDER_SECONDS * 0.95)
        self.assertLess(elapsed, 4 * RENDER_SECONDS)

    def test_health_stays_fast_even_when_the_pool_is_full(self):
        latency = asyncio.run(health_latency_during_reports(self.handler,
                                                            REPORT_WORKER_THREADS * 2))
        self.assertLess(latency, RESPONSIVE_SECONDS)


class PoolConfiguration(unittest.TestCase):
    def test_zero_threads_is_rejected(self):
        with self.assertRaises(ValueError):
            make_report_executor(0)


if __name__ == "__main__":
    unittest.main()
