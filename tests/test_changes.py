"""Adversarial input changes, live receipts, claims and negative controls."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import changes
import cross
import decisions
import test_workflow
from test_workflow import body, reply, audit, outcome
import vault


class OpenOrders(unittest.TestCase):
    setUp = test_workflow.Workspace.setUp
    build = test_workflow.Workspace.build
    complete = test_workflow.Workspace.complete
    approve = test_workflow.Workspace.approve

    def receive(self, actor, view, filename, value=None):
        vault.receive(self.d, self.s, actor, reply(view, {filename: value or body()}))

    def refresh(self, raw=None):
        return changes.replace_inputs(self.d, self.s, self.data, raw, changes.revision(self.s))

    def write(self, name="stock.txt"):
        (self.data / name).write_bytes(b"updated, count remains 17")

    def test_only_changed_packet_revoked_in_flight(self):
        self.build()
        active = vault.issue(self.s, ["lead", "north"], "host")
        old = changes.revision(self.s)
        self.write()
        delta = self.refresh()
        self.assertEqual(delta, {"changed": ["stock.json"], "revoked": ["lead"], "retained": []})
        self.assertEqual(self.s["metrics"][0]["status"], "revoked")
        with self.assertRaisesRegex(ValueError, "Contract changed"):
            changes.replace_inputs(self.d, self.s, self.data, at=old)
        new = vault.issue(self.s, ["lead"], "host")["lead"]
        self.assertIn("updated", str(new["sources"]))
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.receive("lead", active["lead"], "stock.json")
        self.receive("north", active["north"], "sales.json")
        self.receive("lead", new, "stock.json")
        self.assertEqual(vault.meter(self.s)["calls"], 3)
        self.approve()

    def test_source_slice_excludes_unread_lines(self):
        self.raw["jobs"][0]["sources"] = [{"file": "stock.txt", "lines": [1, 1]}]
        (self.data / "stock.txt").write_bytes(b"green\nprivate")
        self.complete()
        hold = deepcopy(self.s)
        (self.data / "stock.txt").write_bytes(b"green\nnew")
        self.assertEqual(self.refresh()["changed"], [])
        self.assertEqual(self.s, hold)
        self.write()
        self.assertEqual(self.refresh()["retained"], ["sales.json"])

    def test_new_shared_rule_reopens_all_and_rejects_old_reviews(self):
        self.complete()
        before = self.s["stage"]["review"]
        pending = cross.request(self.s, vault.snapshot(self.d, self.s), audit())
        self.raw["rules"] = ["Apply an updated standard."]
        self.assertEqual(self.refresh(self.raw)["changed"], ["sales.json", "stock.json"])
        self.assertIsNone(self.s["stage"])
        self.assertEqual(self.s["metrics"][-1]["status"], "superseded")
        views = vault.issue(self.s, ["north", "lead"], "host")
        self.receive("north", views["north"], "sales.json")
        self.receive("lead", views["lead"], "stock.json")
        with self.assertRaisesRegex(ValueError, "stale"):
            cross.report(self.s, outcome(pending))
        with self.assertRaisesRegex(ValueError, "current stage"):
            vault.accept(self.d, self.s, before, "outdated evidence")
        with self.assertRaisesRegex(ValueError, "Outstanding"):
            self.approve()

    def test_independent_revision_queues_behind_an_unrelated_fix(self):
        self.build(None)
        view = vault.issue(self.s, ["lead"], "host")["lead"]
        vault.receive(
            self.d, self.s, "lead", reply(view, {"stock.json": body(), "sales.json": {"wrong": 0}})
        )
        fix = vault.issue(self.s, ["lead"], "host")["lead"]
        self.write()
        self.assertEqual(self.refresh()["revoked"], [])
        self.assertEqual(self.s["lanes"]["lead"]["deferred"], ["stock.json"])
        self.receive("lead", fix, "sales.json")
        self.assertIsNone(self.s["stage"])
        new = vault.issue(self.s, ["lead"], "host")["lead"]
        self.assertEqual(set(new["sources"]), {"stock.txt"})
        self.receive("lead", new, "stock.json")
        self.approve()

    def test_refresh_restrictions_and_stage_tamper(self):
        self.complete()
        alien = deepcopy(self.raw)
        alien["jobs"][0]["sources"] = ["sales.txt"]
        with self.assertRaisesRegex(ValueError, "Changing access"):
            self.refresh(alien)
        alien = deepcopy(self.raw)
        alien.pop("links")
        with self.assertRaisesRegex(ValueError, "verification"):
            self.refresh(alien)
        self.write()
        (self.d / self.s["stage"]["folder"] / "stock.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Stage changed"):
            self.refresh()

    def test_refresh_preserves_approved_work_only_via_new_run(self):
        self.complete()
        self.approve()
        self.write()
        with self.assertRaisesRegex(ValueError, "--reuse"):
            self.refresh()

    def test_decision_changed_in_flight_requires_new_authority(self):
        rule = dict(key="base", ref="signed", state="confirmed", allow=["stock"], value="first")
        version = decisions.record(self.root, "inventory", [rule])["changes"][0]["version"]
        self.raw["jobs"][0]["needs"] = ["base"]
        self.complete()
        decisions.record(self.root, "inventory", [dict(rule, value="second", replaces=version)])
        delta = changes.replace_inputs(self.d, self.s, at=changes.revision(self.s))
        self.assertEqual(delta["retained"], ["sales.json"])
        view = vault.issue(self.s, ["lead"], "host")["lead"]
        self.assertEqual(view["current"], {"base": "second"})

    def test_helpers_cannot_see_or_claim_unrelated_work(self):
        self.build(None)
        self.s["pool"] = changes.grants(["east=sales", "west=sales"], {"lead": ["sales", "stock"]})
        with self.assertRaisesRegex(ValueError, "No grant"):
            changes.available(self.s, "outsider")
        self.assertEqual(changes.available(self.s, "east"), ["sales"])
        with self.assertRaisesRegex(ValueError, "eligible"):
            changes.claim(self.s, "east", "stock")
        view = changes.claim(self.s, "east")
        self.assertEqual(set(view["sources"]), {"sales.txt"})
        self.assertEqual(changes.available(self.s, "west"), [])
        with self.assertRaisesRegex(ValueError, "eligible"):
            changes.claim(self.s, "west")
        mine = vault.issue(self.s, ["lead"], "host")["lead"]
        self.assertEqual(set(mine["sources"]), {"stock.txt"})
        self.receive("east", view, "sales.json")
        self.receive("lead", mine, "stock.json")
        self.assertEqual(cross.owner_map(self.s), {"stock.json": "lead", "sales.json": "east"})
        self.approve()

    def test_duplicate_and_non_lead_grants_fail_closed(self):
        groups = {"lead": ["stock"], "north": ["sales"]}
        for values in (
            ["east=sales"],
            ["north=stock"],
            ["east=stock", "east=stock"],
            ["east=stock,stock"],
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                changes.grants(values, groups)

    def test_tampered_stage_never_survives_refresh_without_changes(self):
        self.complete()
        (self.d / self.s["stage"]["folder"] / "stock.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Stage changed"):
            self.refresh()

    def test_helper_must_leave_the_lead_room_for_delivery(self):
        self.build(None)
        self.s["pool"] = {"east": ["sales"]}
        for cap in (
            {"calls": 1, "bytes": 100000, "tokens": None},
            {"calls": 3, "bytes": 700, "tokens": None},
        ):
            self.s["limits"] = cap
            initial = deepcopy(self.s)
            with self.assertRaisesRegex(ValueError, "cap reached"):
                changes.claim(self.s, "east")
            self.assertEqual(self.s, initial)

    def test_claim_is_rolled_back_on_budget_failure(self):
        self.build(None)
        self.s["pool"] = {"east": ["sales"]}
        self.s["limits"]["calls"] = 0
        vault.persist(self.d, self.s)
        with self.assertRaisesRegex(ValueError, "Call cap"):
            with vault.transaction(self.d) as (_, s):
                changes.claim(s, "east")
        with vault.transaction(self.d, False) as (_, s):
            self.assertEqual(s, self.s)
