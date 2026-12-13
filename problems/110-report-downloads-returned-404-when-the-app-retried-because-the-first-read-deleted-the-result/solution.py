"""Read-once job results that vanished when a client retried the download.

Finance users generate reports asynchronously and the app downloads the
finished file with GET /reports/{id}/result. To save storage, the handler
deleted the result as it served it. When the response was lost on a flaky
mobile connection the app retried, got 404, and told the user the report
"expired". The fix makes GET a safe, repeatable read: results live until a
TTL passes or the client explicitly acknowledges them with DELETE.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

HTTP_OK = 200
HTTP_NO_CONTENT = 204
HTTP_NOT_FOUND = 404
RESULT_TTL_SECONDS = 24 * 60 * 60
MAX_ATTEMPTS = 3


class FakeClock:
    """Controllable time in seconds."""

    def __init__(self, now: float = 0.0):
        self.now = now


@dataclass
class StoredResult:
    body: bytes
    completed_at: float


class ResultStore:
    """Finished report files, keyed by job id."""

    def __init__(self, clock: FakeClock):
        self.clock = clock
        self.results: dict[str, StoredResult] = {}

    def complete(self, job_id: str, body: bytes) -> None:
        """Called by the worker when a report is ready."""
        self.results[job_id] = StoredResult(body, self.clock.now)


def naive_get_result(store: ResultStore, job_id: str) -> tuple[int, bytes]:
    """Original handler: serve the file and delete it in the same step."""
    # Bug: the delete happens before we know the client received anything.
    stored = store.results.pop(job_id, None)
    if stored is None:
        return HTTP_NOT_FOUND, b""
    return HTTP_OK, stored.body


def is_expired(stored: StoredResult, now: float) -> bool:
    """A result is kept for RESULT_TTL_SECONDS after it was completed."""
    return now - stored.completed_at >= RESULT_TTL_SECONDS


def get_result(store: ResultStore, job_id: str) -> tuple[int, bytes]:
    """Fixed handler: a plain read with no side effects, so retries are safe."""
    stored = store.results.get(job_id)
    if stored is None or is_expired(stored, store.clock.now):
        return HTTP_NOT_FOUND, b""
    return HTTP_OK, stored.body


def acknowledge_result(store: ResultStore, job_id: str) -> int:
    """DELETE /reports/{id}/result: the client confirms it saved the file.

    Deleting something already gone is still a success, because the client
    may be retrying an acknowledgement whose response was lost.
    """
    store.results.pop(job_id, None)
    return HTTP_NO_CONTENT


def sweep_expired(store: ResultStore) -> int:
    """Background job: remove results past their TTL. Returns how many were removed."""
    expired_ids = []
    for job_id, stored in store.results.items():
        if is_expired(stored, store.clock.now):
            expired_ids.append(job_id)
    for job_id in expired_ids:
        del store.results[job_id]
    return len(expired_ids)


class FlakyNetwork:
    """Loses a response on the way back to the phone with a fixed probability."""

    def __init__(self, loss_rate: float, seed: int):
        self.loss_rate = loss_rate
        self.rng = random.Random(seed)

    def response_arrives(self) -> bool:
        return self.rng.random() >= self.loss_rate


def download_with_retries(handler, store: ResultStore, job_id: str,
                          network: FlakyNetwork) -> bytes | None:
    """The app: retry the GET up to MAX_ATTEMPTS times; None means the user saw an error."""
    for _ in range(MAX_ATTEMPTS):
        status, body = handler(store, job_id)
        if not network.response_arrives():
            continue
        if status == HTTP_OK:
            return body
        # A 404 that arrives is final: the app shows "report expired".
        return None
    return None


def failed_downloads(handler, report_count: int, loss_rate: float, seed: int) -> int:
    """How many of `report_count` finished reports the users never received."""
    store = ResultStore(FakeClock())
    network = FlakyNetwork(loss_rate, seed)
    failures = 0
    for index in range(report_count):
        job_id = f"report-{index}"
        store.complete(job_id, f"pdf bytes {index}".encode())
        if download_with_retries(handler, store, job_id, network) is None:
            failures += 1
    return failures
