"""A time win on one effort and a volume win on a different effort cannot be combined."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import cs
import experience
import route
from test_experience import series
from test_route import fixtures


class Joint(unittest.TestCase):
    def test_pairing_beats_independent_medians(self):
        separate = [(100, 60, 100, 102), (100, 100, 100, 70), (100, 75, 100, 80)]
        report = experience.joint(separate)
        self.assertEqual(report["wins"], 1)
        self.assertTrue(report["lower_medians"])
        self.assertTrue(report["lower_total_tokens"] and report["lower_total_time"])
        self.assertFalse(report["qualifies"])
        self.assertTrue(experience.joint([(100, 90, 100, 90), *separate[1:]])["qualifies"])

    def test_caps_unknowns_outliers_and_small_changes_block_automatic_teams(self):
        sample = (100, 75, 100, 75)
        for rows in (
            [],
            [sample] * 2,
            [sample, sample, (100, 40, 100, 151)],
            [sample, sample, (100, 151, 100, 40)],
            [sample, sample, (100, 60, 100, None)],
            [(100, 95, 100, 90)] * 3,
            [(100, 90, 100, 95)] * 3,
        ):
            with self.subTest(rows=rows):
                self.assertFalse(experience.joint(rows)["qualifies"])

    def test_both_receipt_formats_pick_the_same_width(self):
        direct = series()
        native = fixtures()
        for index, t in enumerate(native["trials"]):
            direct[index * 2].update(tokens=1000)
            direct[index * 2 + 1].update(tokens=700, ms=720)
            t["results"]["duo"].update(tokens=700)

        def choices():
            return (
                experience.compare(direct, 2, "both")["workers"],
                route.recommend(native, "both")["recommendation"],
            )

        self.assertEqual(choices(), (2, "duo"))
        # Additional setup or a lost meter is real work.
        native["trials"][0]["results"]["duo"]["setup_ms"] = 900
        direct[1].update(ms=1620)
        self.assertEqual(choices(), (1, "solo"))
        self.assertEqual(route.recommend(native, "both", ready=True)["recommendation"], "duo")
        native["trials"][0]["results"]["duo"].update(setup_ms=0, tokens=None)
        direct[1].update(tokens=None, ms=720)
        self.assertEqual(choices(), (1, "solo"))
        native["trials"][0]["results"]["duo"].update(tokens=700, accepted=False)
        direct[1].update(tokens=700, ok=False)
        self.assertEqual(choices(), (1, "solo"))

    def test_one_bad_pair_is_never_silently_realigned(self):
        native = fixtures()
        for t in native["trials"]:
            t["results"]["duo"]["tokens"] = 600
        native["trials"][1]["results"]["solo"]["tokens"] = None
        native["trials"][2]["results"]["duo"]["valid_clock"] = False
        result = route.recommend(native, "both")
        self.assertEqual(result["routes"]["duo"]["both"]["comparable"], 1)
        self.assertEqual(result["recommendation"], "solo")

    def test_same_wins_required_across_controls(self):
        # A pair of selective comparisons can pass even though the intersection fails.
        team = [(80, 80)] * 3
        controls = {
            "solo": [(100, 100), (100, 100), (84, 100)],
            "defer": [(100, 84), (100, 100), (100, 100)],
        }
        for k, group in controls.items():
            self.assertTrue(experience.against_controls(team, {k: group})["qualifies"])
        result = experience.against_controls(team, controls)
        self.assertFalse(result["qualifies"])
        self.assertEqual(
            [result[k] for k in ("wins", "time_only", "tokens_only", "neither")], [1, 1, 1, 0]
        )
        self.assertEqual(result["controls"], ["defer", "solo"])
        gate = experience.joint([(100, 95, 101, 108)] * 3)
        self.assertEqual(gate["median_ms_to_cut"], 1)
        self.assertEqual(gate["median_tokens_to_cut"], 13)
        self.assertEqual(gate["neither"], 3)
        self.assertRaises(ValueError, experience.against_controls, team, {"solo": []})

    def test_additional_solo_policies_are_checks_never_extra_candidates(self):
        data = fixtures()
        for row in data["trials"]:
            row["results"]["duo"].update(tokens=700)
        self.assertEqual(route.recommend(data, "both")["recommendation"], "duo")
        data["solo_controls"] = ["wait"]
        data["plans"]["wait"] = deepcopy(data["plans"]["solo"])
        for row in data["trials"]:
            row["results"]["wait"] = dict(
                row["results"]["solo"], receipt="wait-" + row["id"], tokens=690
            )
        result = route.recommend(data, "both")
        self.assertEqual(result["recommendation"], "solo")
        self.assertTrue(result["routes"]["wait"]["control"])
        self.assertEqual(result["routes"]["duo"]["both"]["time_only"], 3)
        self.assertEqual(result["routes"]["duo"]["both"]["median_tokens_to_cut"], 45)
        self.assertRaises(ValueError, route.recommend, data, "latency")
        self.assertRaises(ValueError, route.quote, data, 10000)
        for row in data["trials"]:
            row["results"]["wait"].update(tokens=800)
        self.assertEqual(route.recommend(data, "both")["recommendation"], "duo")
        for key in ("revisions", "interruptions"):
            sample = deepcopy(data)
            sample["trials"][0]["results"]["solo"][key] = 1
            sample["trials"][0]["results"]["duo"][key] = 1
            self.assertEqual(route.recommend(sample, "both")["recommendation"], "solo")
        data["trials"][0]["results"]["wait"]["valid_clock"] = False
        result = route.recommend(data, "both")
        self.assertEqual(result["recommendation"], "solo")
        self.assertIsNone(result["routes"]["duo"]["both"]["median_tokens_to_cut"])
        for broken in (
            ["wait", "wait"],
            ["solo", "wait"],
            ["wait", "unknown"],
            ["wait", "duo"],
            "wait",
            [],
        ):
            self.assertRaises(ValueError, route.recommend, dict(data, solo_controls=broken), "both")

    def test_options_are_reachable(self):
        parser = cs.parser()
        self.assertEqual(
            parser.parse_args(["work", "--inputs", "inputs", "--prefer", "both"]).prefer, "both"
        )
        self.assertEqual(
            parser.parse_args(["start", "--brief", "jobs.json", "--objective", "both"]).objective,
            "both",
        )


if __name__ == "__main__":
    unittest.main()
