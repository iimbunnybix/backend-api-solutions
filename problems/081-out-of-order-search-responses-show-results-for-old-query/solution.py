"""Search-as-you-type showed results for an older query than the one typed.

The web client sent one /search request per keystroke and rendered every
response as it arrived. Short prefixes ("ip") match many more products and
are slower than long ones ("iphone 15"), so the response for the older,
shorter query often arrived *last* and replaced the correct results.

The fix tags every request with an increasing sequence number and renders a
response only if it belongs to the newest request sent. The server also
echoes the query it answered, so the client can check that the response
matches the query it is showing.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field

# Simulated server cost: a fixed base plus time per matching product.
BASE_LATENCY_MS = 20
LATENCY_PER_MATCH_MS = 10


@dataclass(frozen=True)
class SearchResponse:
    """What the server returns. ``query`` echoes the query it answered."""
    query: str
    request_id: int
    product_names: tuple[str, ...]


class FakeSearchServer:
    """Answers prefix searches; broader queries take longer, as in production."""

    def __init__(self, catalogue: list[str]) -> None:
        self.catalogue = catalogue

    def search(self, query: str, request_id: int) -> tuple[int, SearchResponse]:
        """Return (latency_ms, response) for one request."""
        matches = []
        for name in self.catalogue:
            if name.lower().startswith(query.lower()):
                matches.append(name)
        latency_ms = BASE_LATENCY_MS + LATENCY_PER_MATCH_MS * len(matches)
        return latency_ms, SearchResponse(query, request_id, tuple(matches))


@dataclass(order=True)
class _InFlight:
    """A request travelling over the network; ordered by arrival time."""
    arrives_at_ms: int
    request_id: int
    response: SearchResponse = field(compare=False)


class FakeNetwork:
    """Delivers responses in order of *arrival time*, not send order."""

    def __init__(self, server: FakeSearchServer) -> None:
        self.server = server
        self.now_ms = 0
        self._in_flight: list[_InFlight] = []

    def send(self, query: str, request_id: int) -> None:
        """Start a request now; its response arrives after the server latency."""
        latency_ms, response = self.server.search(query, request_id)
        heapq.heappush(self._in_flight, _InFlight(self.now_ms + latency_ms, request_id, response))

    def wait(self, milliseconds: int) -> None:
        """Let time pass between keystrokes (no deliveries happen here)."""
        self.now_ms += milliseconds

    def deliver_all(self) -> list[SearchResponse]:
        """Return every outstanding response in the order it reaches the client."""
        delivered = []
        while self._in_flight:
            delivered.append(heapq.heappop(self._in_flight).response)
        return delivered


class NaiveSearchBox:
    """Original client: renders whatever response arrives, last one wins."""

    def __init__(self, network: FakeNetwork) -> None:
        self.network = network
        self.typed_text = ""
        self.shown_query = ""
        self.shown_results: tuple[str, ...] = ()
        self._next_request_id = 1

    def type_text(self, text: str) -> None:
        """User's input changed: fire a request for the new text."""
        self.typed_text = text
        self.network.send(text, self._next_request_id)
        self._next_request_id += 1

    def on_response(self, response: SearchResponse) -> None:
        """Render unconditionally. This is the bug."""
        self.shown_query = response.query
        self.shown_results = response.product_names


class SequencedSearchBox(NaiveSearchBox):
    """Fixed client: only the newest request may update the screen."""

    def __init__(self, network: FakeNetwork) -> None:
        super().__init__(network)
        self.latest_request_id = 0
        self.ignored_stale_responses = 0

    def type_text(self, text: str) -> None:
        """Remember the id of the request we just sent as the newest one."""
        self.latest_request_id = self._next_request_id
        super().type_text(text)

    def on_response(self, response: SearchResponse) -> None:
        """Render only the response to the newest request for the current text."""
        # WHY: an older request can finish after a newer one; its results
        # describe text the user has already changed, so drop them.
        if response.request_id != self.latest_request_id:
            self.ignored_stale_responses += 1
            return
        # WHY: defence in depth: the server echoes the query it answered.
        if response.query != self.typed_text:
            self.ignored_stale_responses += 1
            return
        self.shown_query = response.query
        self.shown_results = response.product_names


def type_word_and_settle(box: NaiveSearchBox, network: FakeNetwork, word: str,
                         keystroke_gap_ms: int) -> None:
    """Type ``word`` one character at a time, then deliver every response."""
    for length in range(1, len(word) + 1):
        box.type_text(word[:length])
        network.wait(keystroke_gap_ms)
    for response in network.deliver_all():
        box.on_response(response)
