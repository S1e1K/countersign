"""Routing must depend only on comparable, authorized, first-pass deliveries."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import clients
import experience
import quick
import test_quick


def series(count=3):
    return [
        {
            "run": f"r{n}-{k}",
            "workers": k,
            "ms": 1000 if k == 1 else 640,
            "tokens": 1100 if k == 1 else 2000,
            "input": str(n),
            "ok": True,
        }
        for n in range(count)
        for k in (1, 2)
    ]


class Compare(unittest.TestCase):
    def test_goal_and_ceiling(self):
        rows = series()
        self.assertEqual(experience.compare(rows, 2, "latency")["workers"], 2)
        self.assertEqual(experience.compare(rows, 1, "latency")["workers"], 1)
        for pref in ("tokens", "balanced"):
            self.assertEqual(experience.compare(rows, 2, pref)["workers"], 1)
        for row in rows[1::2]:
            row.update(tokens=750, ms=1200)
        self.assertEqual(experience.compare(rows, 2, "tokens")["workers"], 2)
        self.assertEqual(experience.compare(rows, 2, "balanced")["workers"], 1)

    def test_incomparable_incomplete_or_failed_cannot_win(self):
        self.assertEqual(experience.compare(series(2), 2, "latency")["workers"], 1)
        for change in ({"input": "different"}, {"tokens": None}, {"ok": False}):
            rows = series()
            rows[1].update(change)
            self.assertEqual(experience.compare(rows, 2, "latency")["workers"], 1)
        rows = series()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            experience.compare(rows + rows, 2, "latency")

    def test_pairs_cannot_reuse_one_fast_result(self):
        rows = series()
        for i in (0, 2, 4):
            rows[i]["input"] = "0"
        self.assertEqual(experience.compare(rows, 2, "latency")["workers"], 1)


class Integrated(unittest.TestCase):
    setUp = test_quick.Direct.setUp
    approve = test_quick.Direct.approve
    run_with = test_quick.Direct.run_with
    deliver = test_quick.Direct.deliver
    model = test_quick.Direct.model

    def test_selection_is_local_and_never_creates_extra_calibration(self):
        with patch.object(clients, "login") as login:
            row, _ = self.run_with("--client", "codex", "--preview", "--prefer", "latency")
            self.assertEqual(row["planned_calls"], 1)
            login.assert_not_called()
        for i in range(3):
            for count in (1, 2):
                # Deterministic elapsed observations across the same simulated deliveries.
                seconds = 1 if count == 1 else 0.55
                with patch.object(quick, "monotonic", side_effect=[0, seconds, seconds]):
                    prior = self.deliver(f"out{i}-{count}", "--workers", str(count))
                if i == 2 and count == 2:
                    row, _ = self.run_with("--prefer", "latency")
                    self.assertEqual(row["planned_calls"], 1)
                self.approve(prior)
        result, _ = self.run_with("--prefer", "latency")
        self.assertEqual(result["planned_calls"], 2)
        self.assertEqual(result["selection"]["alternatives"]["2"]["pairs"], 3)
        for flags in (
            ["--cohort", "different"],
            ["--effort", "low"],
            ["--workers", "1"],
            ["--client", "claude", "--preview"],
        ):
            with patch.object(clients, "login") as login:
                row, _ = self.run_with("--prefer", "latency", *flags)
                self.assertEqual(row["planned_calls"], 1)
                login.assert_not_called()
        budget, _ = self.run_with("--prefer", "tokens")
        self.assertEqual(budget["planned_calls"], 1)
        fresh = self.deliver("adaptive", "--prefer", "latency")
        self.assertEqual(fresh["usage"]["calls"], 2)
        self.assertEqual(len(self.views), 2)
        for path in (self.root / "records").rglob("outcome.json"):
            data = path.read_text(encoding="utf8")
            self.assertNotIn("notice.txt", data)
            self.assertNotIn("common v1", data)
            self.assertNotIn(self.request, data)

    def test_paid_call_cap_beats_the_historical_choice(self):
        eligible = series()
        for row in eligible[1::2]:
            row["tokens"] = 600
        with (
            patch.object(experience, "collect", return_value=eligible),
            patch.object(clients, "login") as login,
        ):
            free, _ = self.run_with("--prefer", "both")
            limited, _ = self.run_with("--prefer", "both", "--max-calls", "1")
            self.assertEqual(free["planned_calls"], 2)
            self.assertEqual(limited["planned_calls"], 1)
            self.assertEqual(limited["selection"]["workers"], 1)
            login.assert_not_called()

    def test_reuse_does_not_train_a_three_writer_first_pass(self):
        first = self.deliver("initial")
        self.approve(first)
        self.approve(self.deliver("reuse", "--reuse", "latest"))
        self.assertEqual(len(list((self.root / "records").rglob("outcome.json"))), 1)
        (self.inputs / "east.txt").write_bytes(b"new!")
        self.approve(self.deliver("partial", "--reuse", "latest"))
        preview, _ = self.run_with("--prefer", "latency")
        self.assertEqual(preview["selection"]["observations"], 1)
