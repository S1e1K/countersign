"""Sanity checks on released data and on the independent offline calculators."""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / "benchmarks"


def load(name, filename="report.py"):
    path = ROOT / name / filename
    spec = importlib.util.spec_from_file_location(f"{name}_trial", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rewrite(source, dest, mutate):
    with source.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    mutate(rows)
    with dest.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


class Trials(unittest.TestCase):
    def test_published_totals_include_all_runs(self):
        for study in ("packing", "repairs", "closing", "release"):
            module = load(study)
            rows = module.read(ROOT / study / "measurements.csv")
            report = module.report(rows)
            if study == "packing":
                rows = [row for row in rows if row["interface"] == "single-load"]
                report = report["single_load"]
            for arm, summary in report.items():
                cohort = [row for row in rows if row["arm"] == arm]
                self.assertEqual(summary["sum_tokens"], sum(row["tokens"] for row in cohort))
                self.assertEqual(summary["sum_ms"], sum(row["ms"] for row in cohort))
                self.assertEqual(summary["passed"], sum(row["passed"] for row in cohort))

    def test_duplicate_positions_or_inconsistent_usage_stop_scoring(self):
        for study in ("packing", "repairs", "closing", "release"):
            read = load(study).read
            for mutate in (
                lambda rows: rows.__setitem__(0, rows[1]),
                lambda rows: rows[0].update(cached=rows[0]["tokens"]),
                lambda rows: rows[0].update(tokens="1"),
                lambda rows: rows.pop(),
            ):
                with self.subTest(study=study), tempfile.TemporaryDirectory() as tmp:
                    dest = Path(tmp) / "copy.csv"
                    rewrite(ROOT / study / "measurements.csv", dest, mutate)
                    if study in ("closing", "release"):
                        other = "calls.csv" if study == "closing" else "timing.csv"
                        self.assertRaises(ValueError, read, dest, ROOT / study / other)
                    else:
                        self.assertRaises(ValueError, read, dest)

    def test_overlap_claims_require_real_intersecting_calls(self):
        module = load("closing")
        base = ROOT / "closing"
        rows = module.read(base / "measurements.csv")
        report = module.report(rows)
        self.assertEqual(report["first"]["median_overlap_ms"], 7844)
        self.assertEqual(report["barrier"]["median_overlap_ms"], 0)
        for edit in (
            lambda rs: rs[2].update(overlap_ms="7000"),
            lambda rs: rs[2].update(closing_by="lead"),
            lambda rs: rs[1].update(closing_at_ms="1"),
        ):
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "rows.csv"
                rewrite(base / "measurements.csv", dest, edit)
                self.assertRaises(ValueError, module.read, dest, base / "calls.csv")
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "calls.csv"
            rewrite(base / "calls.csv", dest, lambda rs: rs[-1].update(tokens="100"))
            self.assertRaises(ValueError, module.read, base / "measurements.csv", dest)

    def test_shared_mistakes_fail_the_closing_grader(self):
        result = json.loads(
            subprocess.check_output(
                [sys.executable, "-I", "-B", str(ROOT / "closing/judge.py"), "--self-test"],
                timeout=15,
            )
        )
        self.assertTrue(result["valid"])
        self.assertEqual(result["negative"], 5)

    def test_timing_ledger_matches_both_workloads(self):
        release = load("release")
        repairs = load("repairs").read(ROOT / "repairs/measurements.csv")
        times = list(release.records(ROOT / "release/timing.csv", ("arm", "trial", "series")))
        for r in repairs:
            tag = "P" + str(r["pair"]) + str(r["position"])
            t = next(t for t in times if t["trial"] == tag)
            self.assertEqual((t["series"], release.CODES[t["arm"]]), ("repairs", r["arm"]))
            self.assertEqual((t["total"], t["scored_ms"]), (r["tokens"], r["ms"]))

    def test_refresh_counts_discarded_calls_and_requires_outstanding_work(self):
        study = load("packing")
        path = ROOT / "packing" / "refresh.csv"
        original = study.live(path)
        self.assertEqual(original["refresh"]["stale_ignored"], 1)
        self.assertEqual(original["refresh"]["calls"], 4)
        for change in ({"calls": "3"}, {"inflight": "1"}, {"cached": "-2"}):
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "copy.csv"
                rewrite(path, dest, lambda rows: rows[0].update(change))
                self.assertRaises(ValueError, study.live, dest)

    def test_cost_and_quality_must_hold_in_the_same_trial(self):
        paired = load("", "paired.py")
        change = ROOT / "confirmation"
        files = ROOT / "release"
        v = paired.read(change / "measurements.csv", change / "calls.csv", "VUL")
        g = paired.read(files / "returns.csv", files / "calls.csv", "QGH")
        summary = paired.report(v | g)
        details = summary["measurements"]
        self.assertIsNone(details["L/serial"]["median_ms"])
        self.assertEqual(details["L/serial"]["all_tokens"], 33011 + 32941 + 32939)
        self.assertEqual(details["Q/1"]["passed"], 2)
        self.assertEqual(details["Q/1"]["all_tokens"], 13886 + 13857 + 13997)
        self.assertEqual(details["G/2"]["median_tokens"], 24051)
        tests = summary["same_batch"]
        self.assertEqual([k for k, v in tests.items() if v["qualifies"]], ["V/parallel vs bundled"])
        self.assertEqual(tests["L/confirm vs serial"]["comparable"], 2)
        self.assertEqual(tests["Q/2 vs 1"]["comparable"], 2)
        self.assertFalse(summary["all_controls"]["V"]["qualifies"])
        self.assertEqual(summary["all_controls"]["L"]["comparable"], 2)

    def test_ledger_cannot_drop_a_call_or_hide_an_interrupted_clock(self):
        paired = load("", "paired.py")
        for study, filename, series in (
            ("confirmation", "measurements.csv", "VUL"),
            ("release", "returns.csv", "QGH"),
        ):
            table = ROOT / study / filename
            ledger = table.with_name("calls.csv")
            with self.subTest(study=study), tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "copy.csv"
                for mutate in (
                    lambda rows: rows.pop(),
                    lambda rows: rows[0].update(tokens="1"),
                    lambda rows: rows.__setitem__(1, rows[0]),
                ):
                    rewrite(ledger, dest, mutate)
                    self.assertRaises(ValueError, paired.read, table, dest, series)
                rewrite(table, dest, lambda rows: rows.__setitem__(1, rows[0]))
                self.assertRaises(ValueError, paired.read, dest, ledger, series)
                if series == "VUL":
                    for trial, changes in (
                        ("L21", {"valid_clock": "1"}),
                        ("V12", {"superseded_tokens": "0"}),
                    ):
                        rewrite(
                            table,
                            dest,
                            lambda rows: next(r for r in rows if r["trial"] == trial).update(
                                changes
                            ),
                        )
                        self.assertRaises(ValueError, paired.read, dest, ledger, series)
                else:
                    rewrite(
                        table,
                        dest,
                        lambda rows: next(r for r in rows if r["trial"] == "Q23").update(
                            passed="1",
                            discovery="1",
                            hits="50",
                            mutants_unscored="0",
                            mutants_caught="18",
                        ),
                    )
                    self.assertRaises(ValueError, paired.read, dest, ledger, series)

    def test_confirmation_grade_checks_sources_keys_and_the_new_limit(self):
        fixture = load("confirmation", "fixture.py")
        original = fixture.read("request.json")
        selected = fixture.read("library.json")
        for job in selected["jobs"]:
            self.assertTrue(all(s["view"] == "python-library" for s in job["sources"]))
            job["sources"] = [s["file"] for s in job["sources"]]
        self.assertEqual(
            selected["rules"].pop(),
            "Read the library logic. Use the original filename in evidence, without the #library marker.",
        )
        self.assertEqual(original, selected)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name, data in fixture.read("answers.json").items():
                values = {k: "|".join(v) for k, v in data.items()}
                (folder / name).write_text(json.dumps(values), encoding="utf-8")
            self.assertTrue(fixture.score(folder, 32)["ok"])
            self.assertEqual(fixture.score(folder, 24)["missed"], ["cap"])
            path = folder / "planning.json"
            wrong = path.read_text(encoding="utf-8").replace("32|current-team", "24|current-score")
            path.write_text(wrong, encoding="utf-8")
            self.assertEqual(fixture.score(folder, 24)["missed"], ["cap"])
            path.write_text(wrong.replace("24|current-score", "24|current-team"), encoding="utf-8")
            self.assertTrue(fixture.score(folder, 24)["ok"])
            (folder / "extra").touch()
            self.assertFalse(fixture.score(folder, 24)["ok"])

    def test_replay_uses_the_stated_objective(self):
        output = subprocess.check_output(
            [sys.executable, "-B", str(ROOT / "packing" / "replay.py")], timeout=15
        )
        choices = json.loads(output)
        self.assertEqual(choices["latency"], dict(A=3, B=1, C=3))
        self.assertEqual(choices["tokens"], dict(A=1, B=1, C=1))
        self.assertEqual(choices["balanced"], choices["tokens"])
        self.assertEqual(choices["both"], choices["tokens"])


if __name__ == "__main__":
    unittest.main()
