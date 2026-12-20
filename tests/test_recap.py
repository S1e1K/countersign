"""The released measurements reproduce the headline aggregates without network access."""

import csv
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
from recap import continuation, summarize
from score import score, load_trials


class Recalculation(unittest.TestCase):
    def test_all_cohorts_and_omissions(self):
        runs = Path(__file__).resolve().parents[1] / "benchmarks" / "results.csv"
        with runs.open(encoding="utf8", newline="") as f:
            rows = list(csv.DictReader(f))
        groups = summarize(rows)
        self.assertEqual(len(groups), 19)
        self.assertTrue(all(s["n"] == 3 for s in groups.values()))
        for group, result in groups.items():
            if group.startswith("F/"):
                self.assertEqual(result["questions"], 54)
            else:
                self.assertEqual(
                    result["scored"] + result["omitted"],
                    54 if group[0] in ("A", "B") else 108,
                )
        self.assertEqual(groups["A/v3"]["median_tokens"], 253024)
        self.assertEqual(groups["C/vertical"]["omitted"], 18)
        self.assertEqual(groups["C/vertical"]["secondary_detected"], 107)
        with self.assertRaises(ValueError):
            summarize([rows[0], rows[0]])
        with self.assertRaises(ValueError):
            summarize([dict(rows[0], total_tokens="0")])

    def test_completed_turns_are_scored_separately(self):
        path = Path(__file__).resolve().parents[1] / "benchmarks" / "continuation.csv"
        with path.open(encoding="utf8", newline="") as f:
            rows = list(csv.DictReader(f))
        values = continuation(rows)
        self.assertEqual(len(values), 3)
        self.assertEqual(values["G/delta"]["median_fresh"], 4030)
        self.assertEqual(values["G/fresh"]["median_input"], 24349)
        self.assertEqual(values["G/resend"]["correct"], 30)
        with self.assertRaises(ValueError):
            continuation(rows[:-1])
        with self.assertRaises(ValueError):
            continuation([dict(rows[0], fresh_input="1"), *rows[1:]])

    def test_holdout_prefers_solo_for_cost(self):
        path = Path(__file__).resolve().parents[1] / "benchmarks" / "holdout.jsonl"
        report = score(load_trials(path))
        self.assertEqual(report["cases"], 3)
        self.assertEqual(report["optional_delegation"]["default"], "solo")
        self.assertIn("higher total tokens", report["optional_delegation"]["reasons"])


if __name__ == "__main__":
    unittest.main()
