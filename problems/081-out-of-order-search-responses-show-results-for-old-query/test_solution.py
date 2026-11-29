import unittest

from solution import (FakeNetwork, FakeSearchServer, NaiveSearchBox, SearchResponse,
                      SequencedSearchBox, type_word_and_settle)

KEYSTROKE_GAP_MS = 60


def build_catalogue() -> list[str]:
    """Many products start with "i", few with "iphone 15"."""
    catalogue = [f"iPad case {number}" for number in range(40)]
    catalogue += [f"iPhone 14 cover {number}" for number in range(10)]
    catalogue += ["iPhone 15", "iPhone 15 Pro"]
    catalogue += [f"Kettle {number}" for number in range(20)]
    return catalogue


def setup(box_class):
    network = FakeNetwork(FakeSearchServer(build_catalogue()))
    return network, box_class(network)


class ReproduceProblem(unittest.TestCase):
    def test_slow_response_for_a_short_prefix_arrives_last(self):
        network, box = setup(NaiveSearchBox)
        for text in ["i", "iphone 15"]:
            box.type_text(text)
            network.wait(KEYSTROKE_GAP_MS)
        arrival_order = [response.query for response in network.deliver_all()]
        self.assertEqual(arrival_order, ["iphone 15", "i"])

    def test_screen_shows_results_for_an_older_query(self):
        network, box = setup(NaiveSearchBox)
        type_word_and_settle(box, network, "iphone 15", KEYSTROKE_GAP_MS)
        self.assertEqual(box.typed_text, "iphone 15")
        self.assertEqual(box.shown_query, "ip")
        self.assertEqual(len(box.shown_results), 52)


class FixSequencedResponses(unittest.TestCase):
    def test_screen_shows_results_for_what_was_typed(self):
        network, box = setup(SequencedSearchBox)
        type_word_and_settle(box, network, "iphone 15", KEYSTROKE_GAP_MS)
        self.assertEqual(box.shown_query, "iphone 15")
        self.assertEqual(box.shown_results, ("iPhone 15", "iPhone 15 Pro"))

    def test_every_older_response_is_ignored(self):
        network, box = setup(SequencedSearchBox)
        type_word_and_settle(box, network, "iphone 15", KEYSTROKE_GAP_MS)
        self.assertEqual(box.ignored_stale_responses, len("iphone 15") - 1)

    def test_single_request_is_rendered(self):
        network, box = setup(SequencedSearchBox)
        type_word_and_settle(box, network, "k", KEYSTROKE_GAP_MS)
        self.assertEqual(len(box.shown_results), 20)

    def test_response_whose_echoed_query_differs_is_ignored(self):
        network, box = setup(SequencedSearchBox)
        box.type_text("kettle")
        mismatched = SearchResponse("ipad", box.latest_request_id, ("iPad case 0",))
        box.on_response(mismatched)
        self.assertEqual(box.shown_results, ())
        self.assertEqual(box.ignored_stale_responses, 1)

    def test_retyping_the_same_text_still_uses_newest_request_only(self):
        network, box = setup(SequencedSearchBox)
        box.type_text("i")
        box.type_text("ip")
        box.type_text("i")
        responses = network.deliver_all()
        for response in responses:
            box.on_response(response)
        self.assertEqual(box.ignored_stale_responses, 2)
        self.assertEqual(box.shown_query, "i")


if __name__ == "__main__":
    unittest.main()
