"""Cause-specific negative controls for current decisions, replacement and end-only checks."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import cross
import decisions
import plan
import test_workflow
from test_workflow import body, reply, audit, outcome
import vault


def ruling(key="region", value="north-east", allow=("stock",), **kw):
    return dict(
        key=key, state="confirmed", ref="private order notice", value=value, allow=list(allow), **kw
    )


class Continuity(unittest.TestCase):
    build = test_workflow.Workspace.build
    complete = test_workflow.Workspace.complete
    approve = test_workflow.Workspace.approve

    def setUp(self):
        test_workflow.Workspace.setUp(self)
        self.raw["jobs"][0]["needs"] = ["label"]

    def put(self, *rows):
        return decisions.record(self.root, "inventory", list(rows))["changes"]

    def seed(self):
        return self.put(ruling(allow=["manager"]), ruling("label", "Atlantic", depends=["region"]))

    def test_only_the_approved_fact_survives(self):
        self.seed()
        self.build()
        lead = plan.packet(self.s, "lead")
        self.assertEqual(lead["current"], {"label": "Atlantic"})
        self.assertNotIn("north-east", str(lead))
        self.assertNotIn("order notice", str(lead))
        self.assertNotIn("Atlantic", str(plan.packet(self.s, "north")))

    def test_proposals_are_not_confirmed_and_never_revoke_facts(self):
        proposal = dict(key="label", state="proposed", ref="draft", value="Speculation")
        self.put(proposal)
        with self.assertRaisesRegex(ValueError, "missing prerequisite: label"):
            self.build()
        self.seed()
        self.put(proposal)
        self.build()
        self.assertNotIn("Speculation", str(plan.packet(self.s, "lead")))

    def test_conflict_ends_only_on_explicit_decision(self):
        self.seed()
        conflict = self.put(ruling("label", "unexpected"))[0]
        self.assertEqual(conflict["state"], "conflict")
        with self.assertRaisesRegex(ValueError, "conflict: label"):
            self.build()
        with self.assertRaisesRegex(ValueError, "Stale replacement"):
            self.put(ruling("label", "replay", replaces="earlier"))
        self.put(ruling("label", "verified", replaces=conflict["version"]))
        self.build()
        self.assertEqual(plan.packet(self.s, "lead")["current"]["label"], "verified")

    def test_partial_override_invalidates_only_its_dependents(self):
        region, label = self.seed()
        self.complete()
        self.approve()
        self.put(ruling("region", "western", replaces=region["version"]))
        self.assertIn(
            "Superseded prerequisite", str(vault.resume(self.root, "inventory")["invalidated"])
        )
        with self.assertRaisesRegex(ValueError, "Outdated decisions for stock"):
            with vault.transaction(self.d, False):
                self.fail()
        with self.assertRaisesRegex(ValueError, "Superseded prerequisite: region"):
            self.build(reuse="latest")
        self.put(ruling("label", "Atlantic", depends=["region"], replaces=label["version"]))
        self.build(reuse="latest")
        self.assertEqual(self.s["lanes"]["north"]["reused"], ["sales.json"])
        self.assertEqual(self.s["lanes"]["lead"]["todo"], ["stock.json"])
        self.assertEqual(vault.resume(self.root, "inventory")["run"], str(self.d))

    def test_new_dependency_defeats_stale_peer_proof(self):
        region, label = self.seed()
        self.complete()
        v = cross.request(self.s, vault.snapshot(self.d, self.s), audit())
        cross.report(self.s, outcome(v))
        self.approve()
        self.put(ruling("label", "Atlantic", replaces=label["version"]))
        self.build(reuse="latest")
        v = vault.issue(self.s, ["lead"], "host")["lead"]
        vault.receive(self.d, self.s, "lead", reply(v, {"stock.json": body()}))
        self.assertIn("ticket", cross.request(self.s, vault.snapshot(self.d, self.s), audit()))

    def test_explicit_unknown_and_scope_denial(self):
        self.put(dict(key="label", state="unknown", ref="pending"))
        with self.assertRaisesRegex(ValueError, "unknown: label"):
            self.build()
        prev = decisions.describe(self.root, "inventory", "label")
        self.put(ruling("label", "secret", ["sales"], replaces=prev["version"]))
        with self.assertRaisesRegex(ValueError, "Not released to job: stock"):
            self.build()

    def test_transaction_is_all_or_nothing_and_preserves_linked_history(self):
        self.seed()
        project = self.root / "inventory"
        initial = decisions.current(project)
        with self.assertRaisesRegex(ValueError, "missing prerequisite"):
            self.put(ruling("auxiliary"), ruling("unit", depends=["not-available"]))
        self.assertEqual(decisions.current(project), initial)
        self.put(
            dict(
                key="label",
                state="withdrawn",
                ref="cancellation",
                replaces=initial["facts"]["label"]["version"],
            )
        )
        latest = decisions.current(project)
        self.assertTrue((project / "history" / (initial["head"] + ".json")).is_file())
        self.assertNotIn("Atlantic", str(latest))
        with self.assertRaisesRegex(ValueError, "withdrawn: label"):
            self.build()

    def test_handoff_excludes_completed_material_and_stale_writes(self):
        self.seed()
        self.build(None)
        v = vault.issue(self.s, ["lead"], "host")["lead"]
        vault.receive(
            self.d, self.s, "lead", reply(v, {"stock.json": body(), "sales.json": {"x": 1}})
        )
        retry = vault.issue(self.s, ["lead"], "host")["lead"]
        vault.handoff(self.s, "lead", "relief")
        v = vault.issue(self.s, ["relief"], "host")["relief"]
        self.assertNotIn("Atlantic", str(v))
        self.assertNotIn("stock", str(v))
        self.assertNotIn("green", str(v))
        self.assertNotEqual(v["ticket"], retry["ticket"])
        with self.assertRaisesRegex(ValueError, "No outstanding"):
            vault.receive(self.d, self.s, "lead", reply(retry, {"sales.json": body()}))
        vault.receive(self.d, self.s, "relief", reply(v, {"sales.json": body()}))
        self.assertEqual(cross.owner_map(self.s), {"stock.json": "lead", "sales.json": "relief"})
        self.approve()

    def test_independent_answers_only_when_two_owners(self):
        self.seed()
        self.raw["expect"] = [
            {
                "id": "estimate",
                "from": "stock",
                "target": ["sales.json", "/qty"],
                "question": "How many units should reach retail?",
            }
        ]
        with self.assertRaisesRegex(ValueError, "separate writers"):
            self.build(None)
        for estimate, verdict in ((17, "pass"), (18, "fail"), (None, "unknown")):
            self.build()
            views = vault.issue(self.s, ["lead", "north"], "host")
            self.assertNotIn("sales.json", str(views["lead"]))
            self.assertNotIn("estimate", str(views["north"]))
            with self.assertRaisesRegex(ValueError, "independent answers"):
                vault.receive(self.d, self.s, "lead", reply(views["lead"], {"stock.json": body()}))
            raw = json.loads(reply(views["lead"], {"stock.json": body()}))
            raw["expect"] = {"estimate": estimate}
            vault.receive(self.d, self.s, "lead", json.dumps(raw))
            vault.receive(self.d, self.s, "north", reply(views["north"], {"sales.json": body()}))
            self.assertEqual(self.s["reviews"]["expect:estimate"]["status"], verdict)
            if verdict == "pass":
                self.approve()
                self.build(reuse="latest")
                self.assertEqual(self.s["reviews"]["expect:estimate"]["status"], "pass")
            else:
                with self.assertRaisesRegex(ValueError, "unresolved finding"):
                    self.approve()
                with self.assertRaisesRegex(ValueError, "independent decision maker"):
                    cross.resolve(self.s, "expect:estimate", "lead", "I rechecked")

    def test_first_independent_answer_cannot_be_rewritten_after_feedback(self):
        self.seed()
        self.raw["expect"] = [
            {
                "id": "estimate",
                "from": "stock",
                "target": ["sales.json", "/qty"],
                "question": "How many units should reach retail?",
            }
        ]
        self.build()
        views = vault.issue(self.s, ["lead", "north"], "host")
        first = json.loads(reply(views["lead"], {"stock.json": body()}))
        first["expect"] = {"estimate": 18}
        vault.receive(self.d, self.s, "lead", json.dumps(first))
        vault.receive(self.d, self.s, "north", reply(views["north"], {"sales.json": body()}))
        self.assertEqual(self.s["reviews"]["expect:estimate"]["status"], "fail")
        vault.revise(
            self.d,
            self.s,
            self.s["stage"]["review"],
            [(["stock.json"], "Sales are 17. Recheck label.")],
        )
        vault.handoff(self.s, "lead", "relief")
        v = vault.issue(self.s, ["relief"], "host")["relief"]
        self.assertNotIn("expect", v)
        new = json.loads(reply(v, {"stock.json": body()}))
        with self.assertRaisesRegex(ValueError, "independent answers"):
            vault.receive(self.d, self.s, "relief", json.dumps(dict(new, expect={"estimate": 17})))
        vault.receive(self.d, self.s, "relief", json.dumps(new))
        self.assertEqual(self.s["predictions"]["estimate"], {"by": "lead", "answer": 18})
        self.assertEqual(self.s["reviews"]["expect:estimate"]["status"], "fail")
        with self.assertRaisesRegex(ValueError, "unresolved finding"):
            self.approve()

    def test_widening_a_completed_review_is_fresh_work(self):
        self.seed()
        self.complete()
        files = vault.snapshot(self.d, self.s)
        cropped = cross.request(self.s, files, audit())
        cross.report(self.s, outcome(cropped))
        wider = cross.request(self.s, files, audit(focus=False))
        self.assertNotEqual(wider["ticket"], cropped["ticket"])
        with self.assertRaisesRegex(ValueError, "Outstanding review"):
            self.approve()
        cross.report(self.s, outcome(wider))
        self.approve()

    def test_reordering_sources_does_not_inflate_coverage(self):
        self.seed()
        self.raw["jobs"][0]["sources"].append("unrelated.txt")
        self.complete()
        files = vault.snapshot(self.d, self.s)
        spec = audit()
        spec["sources"].append("unrelated.txt")
        request = cross.request(self.s, files, spec)
        cross.report(self.s, outcome(request))
        cross.request(self.s, files, spec)
        spec["sources"].reverse()
        self.assertTrue(cross.request(self.s, files, spec)["reused"])
        self.assertEqual(vault.accounting(self.s)["reused_peer_claims"], 1)
        self.assertEqual(len(self.s["required"]), 1)
        self.assertEqual(len(self.s["metrics"]), 3)
