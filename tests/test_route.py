"""Acceptance, ownership, timing, and incomplete accounting in measured routing."""

import copy
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
from route import recommend, quote

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"


def fixtures():
    def profile(name, *files):
        return {"profile": name, "owns": list(files)}

    plans = {
        "solo": {"owner": profile("local-high", "a.py", "b.py", "c.py")},
        "duo": {
            "owner": profile("local-high", "a.py"),
            "partner": profile("text-mid", "b.py", "c.py"),
        },
        "three": {
            "owner": profile("local-high", "a.py"),
            "partner": profile("text-mid", "b.py"),
            "other": profile("remote-chat", "c.py"),
        },
    }
    trials = []
    for index in range(3):
        results = {}
        for name, writers in plans.items():
            elapsed = {"solo": 1000, "duo": 720, "three": 700}[name]
            results[name] = dict(
                receipt=name + str(index),
                accepted=True,
                valid_clock=True,
                elapsed_ms=elapsed,
                setup_ms=0,
                arrivals_ms={k: elapsed - 10 for k in writers},
                tokens=1000,
                interruptions=0,
                revisions=0,
            )
        trials.append(dict(id=f"round-{index}", workload="module", checks="tests", results=results))
    return dict(lead="owner", plans=plans, trials=trials)


class BudgetPreference(unittest.TestCase):
    def test_cheaper_even_when_slower_only_under_tokens(self):
        data = fixtures()
        for pair in data["trials"]:
            pair["results"]["duo"].update(tokens=650, elapsed_ms=1250)
            pair["results"]["three"].update(tokens=2000)
        self.assertEqual(recommend(data, "tokens")["recommendation"], "duo")
        self.assertEqual(recommend(data, "latency")["recommendation"], "three")
        self.assertEqual(recommend(data)["recommendation"], "solo")
        data["trials"][0]["results"]["duo"]["tokens"] = None
        self.assertEqual(recommend(data, "tokens")["recommendation"], "solo")

    def test_outlier_cannot_hide_a_worse_total(self):
        data = fixtures()
        for pair, count in zip(data["trials"], [550, 600, 3000]):
            pair["results"]["duo"]["tokens"] = count
        self.assertEqual(recommend(data, "tokens")["recommendation"], "solo")


class Deadline(unittest.TestCase):
    def test_cheapest_complete_team_in_observed_window(self):
        data = fixtures()
        for trial in data["trials"]:
            trial["results"]["duo"]["tokens"] = 1300
            trial["results"]["three"]["tokens"] = 2000
        self.assertEqual(quote(data, 1010)["recommendation"], "solo")
        self.assertEqual(quote(data, 730)["recommendation"], "duo")
        self.assertEqual(quote(data, 710)["recommendation"], "three")
        self.assertIsNone(quote(data, 710, 1800)["recommendation"])
        self.assertIsNone(quote(data, 699)["recommendation"])

    def test_unmetered_or_interrupted_routes_are_not_sold_as_reliable(self):
        for change in (
            {"accepted": False},
            {"valid_clock": False},
            {"tokens": None},
            {"interruptions": 1},
            {"revisions": 1},
            {"setup_ms": 300},
        ):
            sample = fixtures()
            sample["trials"][0]["results"]["three"].update(change)
            self.assertIsNone(quote(sample, 710)["recommendation"])
        short = fixtures()
        short["trials"].pop()
        self.assertIsNone(quote(short, 1000)["recommendation"])

    def test_profile_matters_and_slow_run_is_not_hidden_by_median(self):
        sample = fixtures()
        sample["trials"][0]["results"]["three"]["elapsed_ms"] = 745
        self.assertEqual(quote(sample, 740)["recommendation"], "duo")
        self.assertIsNone(quote(sample, 740, profiles={"owner": "local-high"})["recommendation"])
        with self.assertRaises(ValueError):
            quote(sample, True)


class Selection(unittest.TestCase):
    def test_choose_smaller_within_band_under_all_writer_permutations(self):
        ref = fixtures()
        for perm in itertools.permutations(ref["plans"]["three"]):
            d = copy.deepcopy(ref)
            d["plans"]["three"] = {k: d["plans"]["three"][k] for k in perm}
            for t in d["trials"]:
                t["results"]["three"]["arrivals_ms"] = dict.fromkeys(perm, 690)
            self.assertEqual(recommend(d), recommend(ref))
            self.assertEqual(recommend(d)["recommendation"], "duo")
        self.assertEqual(recommend(ref)["distinct_workload_check_pairs"], 1)
        self.assertEqual(recommend(ref)["routes"]["three"]["last_to_return"]["partner"], 3)

    def test_add_writer_when_marginal_gain_is_large(self):
        d = fixtures()
        for t in d["trials"]:
            t["results"]["duo"]["elapsed_ms"] = 850
        self.assertEqual(recommend(d)["recommendation"], "three")

    def test_drop_writer_if_last_step_fails(self):
        d = fixtures()
        d["trials"][-1]["results"]["duo"]["accepted"] = False
        self.assertEqual(recommend(d)["recommendation"], "three")
        d["trials"][-1]["results"]["three"]["accepted"] = False
        self.assertEqual(recommend(d, "latency")["recommendation"], "solo")

    def test_time_goal_separate_from_budget_evidence(self):
        d = fixtures()
        for name in ["duo", "three"]:
            d["trials"][1]["results"][name]["tokens"] = None
        self.assertEqual(recommend(d)["recommendation"], "solo")
        speed = recommend(d, "latency")
        self.assertEqual(speed["recommendation"], "duo")
        self.assertFalse(speed["all_token_totals_known"])
        self.assertIsNone(speed["routes"]["duo"]["tokens"])

    def test_spare_effort_is_not_free(self):
        d = fixtures()
        for name in ("duo", "three"):
            d["trials"][0]["results"][name]["tokens"] = 1100
        self.assertEqual(recommend(d)["recommendation"], "solo")
        self.assertEqual(recommend(d, "latency")["recommendation"], "duo")

    def test_warm_only_when_clients_ready(self):
        for charge in (400, None):
            d = fixtures()
            for t in d["trials"]:
                for name in ("duo", "three"):
                    t["results"][name]["setup_ms"] = charge
            self.assertEqual(recommend(d)["recommendation"], "solo")
            self.assertEqual(recommend(d, ready=True)["recommendation"], "duo")

    def test_retries_and_questions_change_the_decision(self):
        for field in ["revisions", "interruptions"]:
            d = fixtures()
            for name in ("duo", "three"):
                d["trials"][0]["results"][name][field] = 1
            self.assertEqual(recommend(d, "latency")["recommendation"], "solo")

    def test_insufficient_or_bad_timing(self):
        d = fixtures()
        d["trials"].pop()
        self.assertEqual(recommend(d, "latency")["recommendation"], "solo")
        d = fixtures()
        d["trials"][0]["results"]["solo"]["valid_clock"] = False
        self.assertEqual(recommend(d)["recommendation"], "solo")

    def test_missing_duplicate_and_mismatched_work(self):
        for mutate in (
            lambda d: d["trials"][0]["results"].pop("duo"),
            lambda d: d["trials"].append(d["trials"][0]),
            lambda d: d["trials"][0]["results"]["three"].update(receipt="duo0"),
            lambda d: d["plans"]["duo"]["partner"]["owns"].append("A.py"),
            lambda d: d["plans"]["duo"]["partner"]["owns"].pop(),
            lambda d: d["plans"]["duo"]["partner"].update(profile="text-max"),
            lambda d: d["trials"][0]["results"]["three"]["arrivals_ms"].pop("other"),
            lambda d: d["trials"][0]["results"]["three"]["arrivals_ms"].update(other=2000),
            lambda d: d["trials"][0]["results"]["three"].update(tokens=True),
        ):
            data = fixtures()
            mutate(data)
            self.assertRaises(ValueError, recommend, data)

    def test_command_returns_json_and_rejects_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as root:
            f = Path(root) / "work.json"
            f.write_text(json.dumps(fixtures()), encoding="utf8")
            args = [sys.executable, "-B", str(SCRIPTS / "route.py"), str(f), "--goal", "latency"]
            response = subprocess.run(args, check=True, capture_output=True)
            self.assertEqual(json.loads(response.stdout)["recommendation"], "duo")
            f.write_text('{"lead":"one","lead":"two"}', encoding="utf8")
            self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
