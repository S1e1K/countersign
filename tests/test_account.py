import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"
sys.path.insert(0, str(HERE))
from account import audit  # noqa: E402


def sample():
    def record(a, b):
        return dict(input=100, cached=70, output=15, reasoning=5, spans=[[a, b]])

    def check(*who):
        return dict(before=False, after=True, lost_without=list(who))

    return dict(
        lead="lead",
        seconds=10,
        actors=dict(lead=record(0, 10), east=record(0, 6), west=record(6, 9)),
        messages={"assignment": 2, "return": 2, "repeat": 0},
        checks=dict(
            original=dict(before=True, after=True, lost_without=[]),
            left=check("east"),
            shared=check("east", "west"),
            unknown=check(),
            broken=dict(before=True, after=False, lost_without=[]),
        ),
    )


class Costs(unittest.TestCase):
    def test_cached_input_and_reasoning_are_subsets(self):
        result = audit(sample())
        self.assertEqual(result["usage"]["tokens"], 345)
        self.assertEqual(result["usage"]["uncached_plus_output"], 135)
        self.assertEqual(result["usage"]["reasoning"], 15)
        self.assertEqual(result["actors"]["east"]["token_share_pct"], 33.33)

    def test_no_double_credit_and_no_reward_for_existing_checks(self):
        out = audit(sample())
        self.assertEqual(out["checks"]["gained"], 3)
        self.assertEqual(out["checks"]["regressions"], ["broken"])
        self.assertEqual(out["checks"]["unattributed"], 1)
        self.assertEqual(out["actors"]["east"]["gain_share_pct"], 50)
        self.assertEqual(out["actors"]["west"]["credited_gains"], 0.5)
        self.assertEqual(out["actors"]["lead"]["gain_share_pct"], 0)

    def test_partial_observations_do_not_imply_zero(self):
        d = sample()
        d["actors"]["west"].update(input=None, cached=None, spans=None)
        d["messages"] = None
        out = audit(d)
        self.assertIsNone(out["usage"]["tokens"])
        self.assertIsNone(out["actors"]["lead"]["token_share_pct"])
        self.assertEqual(out["usage"]["output"], 45)
        self.assertIsNone(out["messages"])
        self.assertIsNone(out["peak_participants"])

    def test_overlap_is_time_union_and_touching_endpoints_do_not_raise_peak(self):
        out = audit(sample())
        self.assertEqual(out["overlap_seconds"], 9)
        self.assertEqual(out["peak_participants"], 2)
        d = sample()
        d["actors"]["west"]["spans"] = [[2, 4], [5, 7]]
        out = audit(d)
        self.assertEqual(out["overlap_seconds"], 7)
        self.assertEqual(out["peak_participants"], 3)

    def test_zero_denominator(self):
        d = sample()
        d["checks"] = {"one": d["checks"]["original"]}
        out = audit(d)
        self.assertIsNone(out["actors"]["lead"]["gain_share_pct"])
        self.assertIsNone(out["checks"]["unattributed_pct"])

    def test_invalid_usage_and_timings(self):
        for patch in [
            dict(cached=101),
            dict(input=True),
            dict(output=3),
            dict(reasoning=-1),
            dict(spans=[[0, 7], [6, 8]]),
            dict(spans=[[3, 12]]),
            dict(spans=[[1, float("nan")]]),
        ]:
            d = sample()
            d["actors"]["west"].update(patch)
            self.assertRaises(ValueError, audit, d)

    def test_invalid_credits(self):
        for missing in [["east", "east"], ["outsider"], "east"]:
            d = sample()
            d["checks"]["left"]["lost_without"] = missing
            self.assertRaises(ValueError, audit, d)
        d = sample()
        d["checks"]["broken"]["lost_without"] = ["west"]
        self.assertRaises(ValueError, audit, d)

    def test_cli_and_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "trial.json"
            cmd = [sys.executable, "-B", str(HERE / "account.py"), str(path)]
            path.write_text(json.dumps(sample()), encoding="utf8")
            p = subprocess.run(cmd, capture_output=True, check=True)
            self.assertEqual(json.loads(p.stdout), audit(sample()))
            path.write_text('{"lead":"east","lead":"west"}', encoding="utf8")
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
