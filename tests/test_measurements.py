import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from revisions import compare
from score import score


def group(case):
    return [
        dict(
            case=case,
            arm=arm,
            passed=True,
            seconds=t,
            tokens=100,
            interruptions=0,
            revisions=0,
            handoff_bytes=0,
        )
        for arm, t in (("solo", 45), ("reference", 50), ("countersign", 40))
    ]


class Measurements(unittest.TestCase):
    def test_refuses_missing_arm_and_duplicates(self):
        rows = group("one")
        for invalid in [[], rows[1:], rows + rows, rows[:-1] + [dict(rows[-1], tokens=0)]]:
            self.assertRaises(ValueError, score, invalid)

    def test_failed_run_cost_is_counted(self):
        rows = group("one") + group("two")
        rows[-1].update(passed=False, seconds=99)
        report = score(rows)
        self.assertEqual(report["totals_including_failures"]["countersign"]["seconds"], 139)
        versus = report["paired_vs"]["solo"]
        self.assertEqual(versus["quality_regressions"], ["two"])
        self.assertEqual(versus["median_delta_on_paired_passes"]["seconds"], -5)
        self.assertEqual(versus["faster_without_extra_tokens_or_interruptions"], 1)

    def test_interruptions_are_not_free(self):
        rows = group("one")
        rows[-1]["interruptions"] = 1
        self.assertEqual(
            score(rows)["paired_vs"]["reference"]["faster_without_extra_tokens_or_interruptions"],
            0,
        )

    def test_parity_and_negative_controls(self):
        rows = compare()
        self.assertTrue(all(x["same_output"] for x in rows))
        self.assertEqual(
            [x["whole_job_saving_pct"] for x in rows if x["files"] == x["changed"]], [0, 0]
        )
        self.assertTrue(
            all(x["revision_saving_pct"] > 0 for x in rows if x["files"] > x["changed"])
        )
