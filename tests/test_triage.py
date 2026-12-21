"""Independent evidence, dependency changes and exact paired bounds."""

import copy
import itertools
import json
from pathlib import Path
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"
sys.path.insert(0, str(HERE))
from triage import outcomes, replay, triage


def unit(owner="writer", priority=1, needs=()):
    return dict(version="rev1", owner=owner, priority=priority, needs=list(needs))


def probe(*items, cost=1, actor="test", kind="program"):
    return dict(actor=actor, kind=kind, covers=list(items), cost=cost)


def record(board, key, result="pass", actor="reader"):
    stamp = triage(board)["stamps"][key]
    board["evidence"].append(
        dict(unit=key, stamp=stamp, actor=actor, kind="reviewer", result=result, source="receipt")
    )


def row(left, right, solo, split):
    return {"left": left, "right": right, "solo": solo, "split": split}


class Scope(unittest.TestCase):
    def setUp(self):
        self.data = dict(
            project="order",
            units={
                "words": unit(priority=2),
                "image": unit("art"),
                "page": unit(needs=["words"]),
                "join": unit(needs=["page"]),
            },
            evidence=[],
            probes={
                "all": probe("image", "words", cost=2),
                "copy": probe("words"),
                "pixel": probe("image"),
            },
        )

    def test_blind_spot_and_overrun_are_distinct(self):
        b = self.data
        b["probes"] = {"copy": probe("words", cost=2)}
        d = triage(b, budget=1)
        self.assertEqual(d["no_new_probe"], ["image"])
        self.assertEqual(d["over_budget"], ["words"])
        self.assertIsNone(d["next_check"])

    def test_new_coverage_only(self):
        b = self.data
        self.assertEqual(triage(b)["next_check"]["probe"], "copy")
        record(b, "words")
        r = triage(b)
        self.assertEqual(r["next_check"]["probe"], "pixel")
        self.assertEqual(r["states"]["join"], "waiting")
        self.assertEqual(r["states"]["page"], "open")
        self.assertIsNone(triage(b, budget=0)["next_check"])

    def test_transitive_change_invalidates_just_dependents(self):
        b = self.data
        for key in b["units"]:
            record(b, key)
        self.assertEqual(triage(b)["unresolved"], 0)
        b["units"]["words"]["version"] = "rev2"
        d = triage(b)
        self.assertEqual(d["discounted"], {"stale": 3})
        self.assertEqual(
            d["states"], {"image": "retain", "page": "waiting", "join": "waiting", "words": "open"}
        )

    def test_self_approval_and_conflict(self):
        b = self.data
        record(b, "image", actor="art")
        self.assertEqual(triage(b)["states"]["image"], "open")
        record(b, "image", "fail", "art")
        self.assertEqual(triage(b)["repairs"], {"image": "art"})
        record(b, "image")
        self.assertEqual(triage(b)["states"]["image"], "disputed")
        self.assertEqual(triage(b)["repairs"], {})

    def test_empty_receipt_and_reused_project_id_change(self):
        b = self.data
        record(b, "words", "missing")
        record(b, "image")
        self.assertEqual(triage(b)["discounted"], {"missing": 1})
        b["project"] = "other"
        self.assertEqual(triage(b)["discounted"], {"stale": 2})

    def test_owner_projection_excludes_other_owner_and_receipts(self):
        record(self.data, "image", "fail")
        self.assertEqual(
            triage(self.data, owner="art"), {"owner": "art", "units": {"image": "repair"}}
        )
        with self.assertRaises(ValueError):
            triage(self.data, owner="guest")

    def test_writer_cannot_review_own_scope_or_part_of_mixed_scope(self):
        b = self.data
        b["probes"] = {"mixed": probe("image", "words", kind="reviewer", actor="writer")}
        self.assertIsNone(triage(b)["next_check"])

    def test_missing_cost_bad_type_and_cycle(self):
        for item in (True, 0, -1, "3", None):
            b = copy.deepcopy(self.data)
            b["probes"]["copy"]["cost"] = item
            self.assertRaises(ValueError, triage, b)
        self.data["units"]["words"]["needs"] = ["join"]
        self.assertRaises(ValueError, triage, self.data)

    def test_dispute_does_not_recommend_a_check_already_observed(self):
        b = self.data
        record(b, "words", "pass")
        b["evidence"][-1]["source"] = "copy"
        record(b, "words", "fail", "second")
        b["probes"] = {"copy": probe("words"), "new": probe("words", cost=8)}
        self.assertEqual(triage(b)["next_check"]["probe"], "new")
        b["units"]["words"]["version"] = "rev2"
        self.assertEqual(triage(b)["next_check"]["probe"], "copy")

    def test_tie_breaker_uses_program(self):
        self.data["probes"]["aa"] = probe("words", kind="reviewer")
        self.assertEqual(triage(self.data)["next_check"]["probe"], "copy")

    def test_cli_stdin(self):
        p = subprocess.run(
            [sys.executable, "-B", str(HERE / "cs.py"), "triage", "-", "--owner", "art"],
            input=json.dumps(self.data),
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["units"], {"image": "open"})


class Paired(unittest.TestCase):
    def test_sign_and_common_errors(self):
        r = outcomes(
            [
                row(True, False, False, True),
                row(False, True, True, False),
                row(False, False, False, True),
                row(True, True, True, False),
            ]
        )
        self.assertEqual((r["changed"], r["left_minus_right"]), (2, [2, 2]))
        self.assertEqual(r["per_100"], [50, 50])
        self.assertEqual((r["observed_both_harmed"], r["observed_both_missed"]), (1, 1))
        self.assertEqual((r["left"]["passed"], r["right"]["passed"]), (2, 0))

    def test_no_absolute_score_when_used_branch_is_missing(self):
        r = outcomes([row(False, False, None, None), row(True, True, False, False)])
        self.assertEqual(r["left_minus_right"], [0, 0])
        self.assertIsNone(r["left"]["passed"])

    def test_partial_unknown_bounds_exhaustively(self):
        for vals in itertools.product([True, False, None], repeat=4):
            group = [row(True, False, *vals[:2]), row(False, True, *vals[2:])]
            q = outcomes(group)
            possible = []
            for a, b, c, d in itertools.product(
                *(
                    v if v is not None else [0, 1]
                    for v in ([x] if x is not None else None for x in vals)
                )
            ):
                possible.append(b - a - d + c)
            self.assertEqual(q["left_minus_right"], [min(possible), max(possible)])

    def test_per_group_slots_required(self):
        invalid = {
            "groups": {
                "alpha": {"aa": row(True, False, True, False)},
                "beta": {"bb": row(False, True, True, False)},
            }
        }
        self.assertRaises(ValueError, replay, invalid)
        self.assertRaises(ValueError, replay, {"groups": {"ab": {"aa": row(1, True, True, True)}}})

    def test_paired_cli(self):
        group = {"ab": row(True, False, True, True), "cd": row(False, True, False, True)}
        p = subprocess.run(
            [sys.executable, "-B", str(HERE / "cs.py"), "replay", "-"],
            input=json.dumps({"groups": {"set-a": group}}),
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["pooled_by_case"]["left_minus_right"], [-1, -1])
