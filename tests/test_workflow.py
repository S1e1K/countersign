"""Offline end-to-end checks for current evidence, separated work, late joins and reuse."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import brief
import cross
import cs
import plan
import vault

LIMITS = {"calls": 8, "bytes": 100000, "tokens": None}


def contract():
    jobs = [
        {
            "id": actor,
            "goal": "Read the current quantity",
            "sources": [actor + ".txt"],
            "outputs": [actor + ".json"],
            "require": {actor + ".json": {"keys": ["qty", "label"]}},
        }
        for actor in ["stock", "sales"]
    ]
    return {
        "project": "inventory",
        "goal": "Reconcile totals",
        "jobs": jobs,
        "links": [
            {"id": "stock-count", "left": ["stock.json", "/qty"], "right": ["sales.json", "/qty"]}
        ],
    }


def body(qty=17, label="green"):
    return {"qty": qty, "label": label}


def reply(view, files):
    return json.dumps({"ticket": view["ticket"], "files": files})


def audit(who="north", name="stock", focus=True):
    spec = {
        "files": [name + ".json"],
        "question": "Is the count right?",
        "by": who,
        "sources": [name + ".txt"],
    }
    if focus:
        spec["focus"] = {name + ".json": ["/qty"]}
    return spec


def outcome(request, verdict="pass"):
    return json.dumps(
        {"ticket": request["ticket"], "verdict": verdict, "evidence": "Counted the four packages."}
    )


class Workspace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.data = self.root / "sources"
        self.data.mkdir()
        (self.data / "stock.txt").write_bytes(b"warehouse count 17")
        (self.data / "sales.txt").write_bytes(b"retail count 17")
        (self.data / "unrelated.txt").write_bytes(b"old archive")
        self.raw = contract()

    def build(self, groups=("north=sales",), reuse=None, limits=None):
        scope = brief.prepare(self.raw, self.data)
        self.d, self.s = vault.create(
            self.root, "inventory", scope, *plan.choose(scope, groups), limits or LIMITS, reuse
        )

    def complete(self, sale=17):
        self.build()
        views = vault.issue(self.s, ["north", "lead"], "manual")
        for a, n, value in (("north", "sales", sale), ("lead", "stock", 17)):
            vault.receive(self.d, self.s, a, reply(views[a], {n + ".json": body(value)}))

    def approve(self):
        vault.accept(
            self.d, self.s, self.s["stage"]["review"], "Compared release totals with the register."
        )
        vault.persist(self.d, self.s)

    def test_doctor_is_free(self):
        result = cs.check()
        self.assertEqual(result["model_calls"], 0)
        self.assertEqual(
            result["verified"],
            ["scoped_refresh", "stale_rejection", "join", "acceptance", "recovery"],
        )

    def test_doctor_detects_acceptance_of_an_old_ticket(self):
        from unittest.mock import patch

        with patch.object(cs.vault, "receive", return_value=None):
            self.assertRaisesRegex(ValueError, "Obsolete reply accepted", cs.check)

    def test_split_is_minimal_reversed_arrivals_and_unknown_usage(self):
        self.build()
        views = vault.issue(self.s, ["north", "lead"], "manual")
        self.assertNotIn("warehouse", str(views["north"]))
        self.assertNotIn("retail", str(views["lead"]))
        self.assertNotIn("old archive", str(views))
        self.assertNotIn(str(self.root), str(views))
        self.assertRaises(ValueError, vault.issue, self.s, ["lead"], "manual")
        vault.receive(self.d, self.s, "lead", reply(views["lead"], {"stock.json": body()}))
        self.assertFalse(self.s["stage"])
        vault.receive(self.d, self.s, "north", reply(views["north"], {"sales.json": body()}))
        self.assertIsNone(vault.meter(self.s)["tokens"])
        self.approve()
        self.assertEqual(len(vault.snapshot(self.d, self.s)), 2)

    def test_stale_and_wrong_ticket_or_file_set(self):
        self.build()
        view = vault.issue(self.s, ["lead"], "manual")["lead"]
        vault.expire(self.s, "lead")
        new = vault.issue(self.s, ["lead"], "manual")["lead"]
        self.assertNotEqual(view["ticket"], new["ticket"])
        self.assertRaises(
            ValueError, vault.receive, self.d, self.s, "lead", reply(view, {"stock.json": body()})
        )
        self.assertRaises(
            ValueError, vault.receive, self.d, self.s, "lead", reply(new, {"sales.json": body()})
        )
        self.assertFalse(self.s["lanes"]["lead"]["drafts"])

    def test_local_gate_catches_join_and_only_one_owner_reopens(self):
        self.complete(sale=16)
        self.assertRaises(ValueError, self.approve)
        before = self.s["stage"]["review"]
        vault.revise(self.d, self.s, before, [(["sales.json"], "Verify the count")])
        self.assertFalse(self.s["stage"])
        self.assertEqual(self.s["lanes"]["lead"]["status"], "complete")
        view = vault.issue(self.s, ["north"], "manual")["north"]
        vault.receive(self.d, self.s, "north", reply(view, {"sales.json": body()}))
        self.assertRaises(ValueError, vault.accept, self.d, self.s, before, "Earlier version")
        self.approve()

    def test_partial_failure_moves_only_bad_file(self):
        self.build(None)
        packet = vault.issue(self.s, ["lead"], "host")["lead"]
        vault.receive(
            self.d,
            self.s,
            "lead",
            reply(packet, {"stock.json": body(), "sales.json": {"wrong": True}}),
        )
        self.assertFalse(self.s["stage"])
        narrowed = vault.issue(self.s, ["lead"], "host")["lead"]
        self.assertNotIn("warehouse", str(narrowed))
        self.assertNotIn("stock.json", str(narrowed))
        vault.receive(self.d, self.s, "lead", reply(narrowed, {"sales.json": body()}))
        self.approve()

    def test_no_rechecking_already_covered_claim(self):
        self.complete()
        files = vault.snapshot(self.d, self.s)
        self.assertRaises(ValueError, cross.request, self.s, files, audit("lead"))
        spec = audit()
        view = cross.request(self.s, files, spec)
        self.assertNotIn("sales.json", str(view))
        self.assertNotIn("green", str(view))
        self.assertNotIn("retail", str(view))
        self.assertRaises(ValueError, self.approve)
        cross.report(self.s, outcome(view))
        self.assertRaises(ValueError, cross.report, self.s, outcome(view))
        self.assertTrue(cross.request(self.s, files, spec)["reused"])
        self.assertEqual(vault.meter(self.s)["calls"], 3)
        self.approve()

    def test_no_read_beyond_audited_file(self):
        self.complete()
        spec = audit()
        spec["sources"].append("sales.txt")
        self.assertRaises(ValueError, cross.project, self.s, vault.snapshot(self.d, self.s), spec)

    def test_dispute_cannot_be_overridden_by_author_or_reviewer(self):
        self.complete()
        view = cross.request(self.s, vault.snapshot(self.d, self.s), audit())
        cross.report(self.s, outcome(view, "unknown"))
        self.assertRaises(ValueError, self.approve)
        claim = next(k for k in self.s["reviews"] if k.startswith("peer:"))
        for by in ("lead", "north"):
            self.assertRaises(ValueError, cross.resolve, self.s, claim, by, "The register agrees.")
        cross.resolve(self.s, claim, "third", "The register agrees.")
        self.approve()

    def test_recent_peer_result_survives_only_matching_projection(self):
        self.complete()
        files = vault.snapshot(self.d, self.s)
        view = cross.request(self.s, files, audit())
        cross.report(self.s, outcome(view))
        vault.revise(
            self.d, self.s, self.s["stage"]["review"], [(["stock.json"], "Change label only")]
        )
        view = vault.issue(self.s, ["lead"], "host")["lead"]
        vault.receive(self.d, self.s, "lead", reply(view, {"stock.json": body(label="blue")}))
        self.assertEqual(vault.meter(self.s)["calls"], 4)
        self.approve()

    def test_changed_projection_blocks_auto_approval(self):
        self.complete()
        files = vault.snapshot(self.d, self.s)
        first = cross.request(self.s, files, audit(focus=False))
        cross.report(self.s, outcome(first))
        vault.revise(
            self.d, self.s, self.s["stage"]["review"], [(["stock.json"], "Change label only")]
        )
        view = vault.issue(self.s, ["lead"], "host")["lead"]
        vault.receive(self.d, self.s, "lead", reply(view, {"stock.json": body(label="blue")}))
        self.assertRaises(ValueError, self.approve)
        again = cross.request(self.s, vault.snapshot(self.d, self.s), audit(focus=False))
        self.assertNotEqual(first["ticket"], again["ticket"])
        cross.report(self.s, outcome(again))
        self.approve()

    def test_accepted_reuse_keeps_original_author_and_reopens_only_changed_input(self):
        self.complete()
        self.approve()
        old = self.d
        self.build(None, old)
        self.assertEqual(vault.meter(self.s)["calls"], 0)
        self.assertTrue(self.s["stage"])
        self.assertRaises(
            ValueError,
            cross.project,
            self.s,
            vault.snapshot(self.d, self.s),
            audit("north", "sales"),
        )
        (self.data / "stock.txt").write_bytes(b"count 18")
        self.build(reuse=old)
        self.assertFalse(self.s["stage"])
        self.assertEqual(self.s["lanes"]["north"]["status"], "complete")
        self.raw["rules"] = ["Use the official change"]
        self.build(reuse=old)
        self.assertTrue(all(v["status"] == "ready" for v in self.s["lanes"].values()))

    def test_reuse_must_be_accepted_and_stage_intact(self):
        self.complete()
        vault.persist(self.d, self.s)
        self.assertRaises(ValueError, self.build, None, self.d)
        self.approve()
        p = self.d / self.s["stage"]["folder"] / "stock.json"
        p.write_bytes(b"\xef\xbb\xbf" + p.read_bytes())
        self.assertRaises(ValueError, self.build, None, self.d)
        self.assertRaises(ValueError, vault.snapshot, self.d, self.s)

    def test_budget_reserves_whole_batch_first(self):
        self.build(limits=dict(LIMITS, calls=1))
        self.assertRaises(ValueError, vault.issue, self.s, ["north", "lead"], "host")
        self.assertEqual(vault.meter(self.s)["calls"], 0)
        self.build(limits=dict(LIMITS, tokens=4000))
        self.assertRaises(ValueError, vault.issue, self.s, ["north", "lead"], "host")
        vault.issue(self.s, ["lead"], "host")
        self.assertRaises(ValueError, vault.issue, self.s, ["north"], "host")

    def test_selector_preserves_lines_and_never_adds_hidden_data(self):
        (self.data / "stock.txt").write_bytes(b"private\nok\nend")
        self.raw["jobs"][0]["sources"] = [{"file": "stock.txt", "lines": [2, 2]}]
        self.build()
        self.assertEqual(plan.packet(self.s, "lead")["sources"], {"stock.txt#2-2": "ok\n"})
        self.assertNotIn("private", str(self.s["scope"]))
        self.raw["jobs"][0]["sources"][0]["lines"] = [1, 4]
        self.assertRaises(ValueError, self.build)

    def test_scope_validation(self):
        for key, value in [
            ("outputs", ["Sales.json"]),
            ("sources", ["../bad.txt"]),
            ("sources", ["CON.txt"]),
            ("sources", ["sales.txt", "sales.txt"]),
            ("client", "codex"),
            ("id", "CON"),
            ("checks", ["same", "same"]),
            ("sources", ["https://example.org/"]),
        ]:
            self.raw = contract()
            self.raw["jobs"][0][key] = value
            self.assertRaises(ValueError, self.build)
        self.raw = contract()
        self.assertRaises(ValueError, self.build, ["same=stock", "elsewhere=stock"])
        (self.data / "stock.txt").write_bytes(b"password=private")
        self.assertRaises(ValueError, self.build)

    def test_reject_hardlinks_when_supported(self):
        try:
            os.link(self.data / "sales.txt", self.data / "alias.txt")
        except OSError:
            self.skipTest("Hard links unavailable")
        self.assertRaises(ValueError, self.build)

    def test_exact_patches_and_csv(self):
        self.assertEqual(brief.apply_edits("ababXc", [["X", "c"], ["c", "Y"]]), "ababcY")
        for edits in [
            [["ab", "c"]],
            [["aba", "c"]],
            [["X", ""], ["bX", "z"]],
            [["missing", "here"]],
        ]:
            base = "abababX"
            self.assertRaises(ValueError, brief.apply_edits, base, edits)
        self.assertTrue(brief.validate_body("a.csv", "x,y\n2\n", {}))
        self.assertFalse(brief.validate_body("a.csv", "x,y\n2,4\n", {"header": ["x", "y"]}))
        self.assertTrue(brief.validate_body("a.json", '{"x":1,"x":2}', {}))

    def test_case_preserving_pointer_and_multisets(self):
        self.assertEqual(cross.select('{"a/b":[{"~":3}]}', "a.json", "/a~1b/0/~0"), 3)
        self.assertRaises(ValueError, cross.select, "[]", "a.json", "/-1")
        self.assertFalse(cross.matches(True, 1, "equal"))
        self.assertTrue(cross.matches(["a", "b"], ["b", "a"], "bag"))
        self.assertFalse(cross.matches(["a", "a"], ["a"], "subset"))
        self.assertEqual(cross.select("sku,cost\na,1\nb,2\n", "a.csv", "sku"), ["a", "b"])

    def test_duplicate_keys_do_not_survive(self):
        self.assertRaises(ValueError, brief.parse_reply, '{"ticket":"now","files":{},"files":{}}')

    def test_ring_is_linear(self):
        self.complete()
        self.assertEqual(
            cross.ring(self.s),
            [{"by": "north", "files": ["stock.json"]}, {"by": "lead", "files": ["sales.json"]}],
        )
