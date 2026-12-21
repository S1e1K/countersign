"""Cross-check the context consumed by successive model calls."""
from copy import deepcopy
import unittest

from test_account import audit, sample


def item():
    d = sample()
    for actor in d["actors"].values():
        actor["calls"] = [dict(input=27, cached=10, output=4),
                          dict(input=73, cached=60, output=11)]
    return d


class ContextCost(unittest.TestCase):
    def test_first_and_later_do_not_double_count_cache(self):
        a = audit(item())
        self.assertEqual(a["context_cost"], {
            "calls": 6, "first_input": 81, "first_uncached_input": 51,
            "later_input": 219, "later_cached": 180,
            "later_uncached_input": 39, "output": 45,
            "later_input_pct_of_tokens": 63.48,
        })
        self.assertEqual(a["actors"]["west"]["context_cost"]["calls"], 2)
        self.assertEqual(a["usage"], audit(sample())["usage"])

    def test_partial_counts_are_not_extrapolated(self):
        self.assertNotIn("context_cost", audit(sample()))
        d = item()
        del d["actors"]["lead"]["calls"]
        result = audit(d)
        self.assertIsNone(result["context_cost"])
        self.assertNotIn("context_cost", result["actors"]["lead"])
        self.assertEqual(result["actors"]["east"]["context_cost"]["later_input"], 73)

    def test_single_call_zero_later_context(self):
        d = sample()
        d["actors"]["east"]["calls"] = [dict(input=100, cached=70, output=15)]
        c = audit(d)["actors"]["east"]["context_cost"]
        self.assertEqual(c["later_uncached_input"] + c["later_cached"], 0)

    def test_model_with_no_counted_tokens(self):
        d = item()
        for actor in d["actors"].values():
            actor.update(input=0, cached=0, output=0, reasoning=0,
                         calls=[dict(input=0,cached=0,output=0)])
        self.assertIsNone(audit(d)["context_cost"]["later_input_pct_of_tokens"])

    def test_no_transcripts_or_inconsistent_steps(self):
        d = item()
        for kind,value in (("input",-1),("input",26),("output",5),("cached",28),
                           ("output",False),("cached",None),("notes","private text")):
            bad = deepcopy(d)
            bad["actors"]["lead"]["calls"][0][kind] = value
            with self.assertRaises(ValueError):
                audit(bad)
        for value in (None, [], "message", [None], [5], [{}]):
            d["actors"]["lead"]["calls"] = value
            with self.assertRaises(ValueError):
                audit(d)

    def test_unknown_totals_cannot_have_complete_calls(self):
        d = item()
        d["actors"]["west"]["cached"] = None
        with self.assertRaises(ValueError):
            audit(d)
