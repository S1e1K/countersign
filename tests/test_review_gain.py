"""Independent assessment, missing data, control failures and recurring blind spots."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
from review_gain import measure

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"


def record():
    cases = {
        "known": dict(truth="fault", group="first", baseline="flag"),
        "missed": dict(truth="fault", group="second", baseline="pass"),
        "control": dict(truth="valid", group="first", baseline="pass"),
    }

    def option(kind, actor, verdict):
        return dict(
            kind=kind,
            actor=actor,
            seconds=[0.3, 0.1],
            tokens=None,
            outcomes=dict(known="flag", missed=verdict, control="pass"),
        )

    return dict(
        author="writer",
        cases=cases,
        options={
            "suite": option("program", "runner", "pass"),
            "peer": option("reviewer", "second-reader", "flag"),
        },
    )


class ReviewGain(unittest.TestCase):
    def test_new_information_is_not_the_sum_of_all_findings(self):
        report = measure(record())
        self.assertEqual(report["baseline"]["escaped"], ["missed"])
        extra = report["options"]["peer"]
        self.assertEqual(extra["additional_detections"], ["missed"])
        self.assertEqual(extra["only_observed_here"], ["missed"])
        self.assertEqual(extra["redundant_detections"], 1)
        self.assertIsNone(extra["tokens"])
        self.assertEqual(extra["seconds"], dict(n=2, median=0.2, p90=0.3))
        self.assertEqual(report["options"]["suite"]["still_missed"], ["missed"])

    def test_shared_findings_are_not_unique(self):
        data = record()
        data["options"]["suite"]["outcomes"]["missed"] = "flag"
        report = measure(data)
        self.assertEqual(report["options"]["peer"]["only_observed_here"], [])
        self.assertEqual(report["no_option_detected"], [])

    def test_missing_never_means_pass(self):
        data = record()
        data["options"]["peer"]["outcomes"]["missed"] = "missing"
        data["cases"]["control"]["baseline"] = "missing"
        result = measure(data)
        self.assertEqual(result["baseline"]["missing"], ["control"])
        self.assertEqual(result["no_option_detected"], [])
        self.assertEqual(result["partial_comparisons"], ["missed"])
        peer = result["options"]["peer"]
        self.assertEqual(peer["unresolved"], ["control", "missed"])
        self.assertEqual(peer["still_missed"], [])
        self.assertIn("incomplete", peer["cautions"])

    def test_distinguish_new_and_preexisting_false_alarms(self):
        data = record()
        data["options"]["peer"]["outcomes"]["control"] = "flag"
        one = measure(data)["options"]["peer"]
        self.assertEqual(one["new_false_alarms"], ["control"])
        data["cases"]["control"]["baseline"] = "flag"
        two = measure(data)
        self.assertEqual(two["baseline"]["false_alarms"], ["control"])
        self.assertEqual(two["options"]["peer"]["new_false_alarms"], [])
        self.assertIn("check-baseline", two["options"]["peer"]["cautions"])

        self.assertEqual(two["options"]["peer"]["repeats_false_alarm"], ["control"])
        self.assertEqual(two["options"]["suite"]["disputes_false_alarm"], ["control"])

    def test_unique_needs_an_observed_alternative(self):
        data = record()
        data["options"]["suite"]["outcomes"]["missed"] = "missing"
        self.assertEqual(measure(data)["options"]["peer"]["only_observed_here"], [])
        data["options"]["peer"]["outcomes"]["missed"] = "missing"
        result = measure(data)
        self.assertEqual(result["all_options_missing"], ["missed"])
        self.assertEqual(result["no_option_detected"], [])
        self.assertEqual(result["partial_comparisons"], [])
        data = record()
        del data["options"]["suite"]
        self.assertEqual(measure(data)["options"]["peer"]["only_observed_here"], [])
        data["options"]["peer"]["outcomes"]["missed"] = "pass"
        self.assertEqual(measure(data)["no_option_detected"], ["missed"])

    def test_no_relabeling_self_review(self):
        data = record()
        data["options"]["peer"]["actor"] = "writer"
        self.assertRaises(ValueError, measure, data)
        data["options"]["peer"]["kind"] = "author"
        self.assertEqual(measure(data)["options"]["peer"]["kind"], "author")

    def test_no_cherry_picking_or_invalid_costs(self):
        data = record()
        del data["options"]["suite"]["outcomes"]["missed"]
        self.assertRaises(ValueError, measure, data)
        for field, value in (
            ("seconds", [True]),
            ("seconds", [-1]),
            ("tokens", [1.4]),
            ("seconds", [float("inf")]),
            ("tokens", []),
        ):
            data = record()
            data["options"]["peer"][field] = value
            self.assertRaises(ValueError, measure, data)
        data = record()
        data["options"]["peer"]["tokens"] = [0]
        self.assertEqual(measure(data)["options"]["peer"]["tokens"]["median"], 0)

    def test_single_family_warning_and_unconfirmed_control(self):
        data = record()
        for row in data["cases"].values():
            row.update(group="one", truth="fault")
        result = measure(data)
        self.assertEqual(result["groups"], 1)
        flags = result["options"]["peer"]["cautions"]
        self.assertIn("missing-control-class", flags)
        self.assertIn("one-task-group", flags)

    def test_cli_is_read_only_and_rejects_duplicate_labels(self):
        with TemporaryDirectory() as td:
            path = Path(td) / "data.json"
            data = json.dumps(record())
            path.write_text(data, encoding="utf8")
            argv = [sys.executable, "-B", str(SCRIPTS / "review_gain.py"), str(path)]
            p = subprocess.run(argv, capture_output=True, cwd=td, check=True)
            self.assertEqual(json.loads(p.stdout), measure(record()))
            self.assertEqual(path.read_text(encoding="utf8"), data)
            self.assertEqual(list(Path(td).iterdir()), [path])
            path.write_text('{"author":"writer",' + data[1:], encoding="utf8")
            self.assertNotEqual(subprocess.run(argv, capture_output=True, cwd=td).returncode, 0)


if __name__ == "__main__":
    unittest.main()
