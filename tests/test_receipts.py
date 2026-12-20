"""A correction may arrive after dispatch but before a client returns."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import changes
import clients
import cross
import decisions
import test_workflow
from test_workflow import body, reply, audit, outcome
import vault


class LateUsage(unittest.TestCase):
    setUp = test_workflow.Workspace.setUp
    build = test_workflow.Workspace.build
    complete = test_workflow.Workspace.complete
    approve = test_workflow.Workspace.approve

    def test_new_scope_between_login_and_issue_requires_a_new_approval(self):
        self.build()

        def changed(*args):
            (self.data / "stock.txt").write_bytes(b"different order")
            with vault.transaction(self.d) as (d, s):
                changes.replace_inputs(d, s, self.data, at=changes.revision(s))
            return {}

        with patch.object(clients, "login", changed), patch.object(clients, "perform") as send:
            with self.assertRaisesRegex(ValueError, "changed during preflight"):
                clients.deliver(self.d, {"lead": ("codex", "medium")})
            send.assert_not_called()
        with vault.transaction(self.d, False) as (_, s):
            self.assertFalse(s["metrics"])

    def test_superseded_packet_charged_to_the_original_dispatch(self):
        self.build()

        def stale(view, *args):
            (self.data / "stock.txt").write_bytes(b"different order")
            with vault.transaction(self.d) as (d, s):
                changes.replace_inputs(d, s, self.data, at=changes.revision(s))
                vault.issue(s, ["lead"], "host")
                vault.expire(s, "lead")
            return reply(view, {"stock.json": body()}), {"tokens": 74}

        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", stale),
        ):
            faults = clients.deliver(self.d, {"lead": ("codex", "low")})
        self.assertEqual(len(faults), 1)
        with vault.transaction(self.d, False) as (_, s):
            self.assertEqual(s["metrics"][0]["tokens"], 74)
            self.assertEqual(s["metrics"][0]["status"], "superseded")
            self.assertEqual(s["metrics"][1]["status"], "revoked")
            self.assertIsNone(vault.meter(s)["tokens"])
            self.assertFalse(vault.merged(s))

    def test_decision_change_does_not_discard_an_unrelated_delivery(self):
        self.raw["jobs"][0]["needs"] = ["origin"]
        rule = dict(key="origin", state="confirmed", value="east", ref="booking", allow=["stock"])
        v = decisions.record(self.root, "inventory", [rule])["changes"][0]["version"]
        self.build()

        def changed(view, *args):
            decisions.record(self.root, "inventory", [dict(rule, value="west", replaces=v)])
            return reply(view, {"sales.json": body()}), {"tokens": 77}

        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", changed),
        ):
            self.assertEqual(clients.deliver(self.d, {"north": ("codex", "medium")}), [])
        with vault.transaction(self.d, historical=True) as (d, s):
            scope = changes.replace_inputs(d, s, at=changes.revision(s))
            self.assertEqual(scope["retained"], ["sales.json"])
            self.assertEqual(vault.meter(s)["tokens"], 77)

    def test_only_issued_repair_depends_on_the_current_decision(self):
        self.raw["jobs"][0]["needs"] = ["origin"]
        rule = dict(key="origin", state="confirmed", value="east", ref="booking", allow=["stock"])
        v = decisions.record(self.root, "inventory", [rule])["changes"][0]["version"]
        self.build(None)
        initial = vault.issue(self.s, ["lead"], "host")["lead"]
        vault.receive(
            self.d, self.s, "lead", reply(initial, {"stock.json": body(), "sales.json": body()})
        )
        vault.revise(self.d, self.s, self.s["stage"]["review"], [(["sales.json"], "Fix label")])
        vault.persist(self.d, self.s)

        def changed(view, *args):
            self.assertEqual(set(view["sources"]), {"sales.txt"})
            decisions.record(self.root, "inventory", [dict(rule, value="west", replaces=v)])
            return reply(view, {"sales.json": body()}), {"tokens": 55}

        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", changed),
        ):
            self.assertEqual(clients.deliver(self.d, {"lead": ("codex", "medium")}), [])
        with vault.transaction(self.d, historical=True) as (d, s):
            update = changes.replace_inputs(d, s, at=changes.revision(s))
            self.assertEqual(update["retained"], ["sales.json"])
            self.assertEqual(s["lanes"]["lead"]["todo"], ["stock.json"])

    def test_discarded_review_preserves_cost_without_confirming_a_new_stage(self):
        self.complete()
        vault.persist(self.d, self.s)

        def changed(view, *args):
            (self.data / "stock.txt").write_bytes(b"new count")
            with vault.transaction(self.d) as (d, s):
                changes.replace_inputs(d, s, self.data, at=changes.revision(s))
            return outcome(view), {"tokens": 27}

        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", changed),
        ):
            faults = clients.review(
                self.d, self.s["stage"]["review"], [audit()], {"north": ("codex", "low")}
            )
        self.assertEqual(len(faults), 1)
        with vault.transaction(self.d, False) as (_, s):
            self.assertEqual(s["metrics"][-1]["tokens"], 27)
            self.assertEqual(s["metrics"][-1]["status"], "superseded")
            self.assertIsNone(s["stage"])

    def test_unchanged_claim_reused_and_changed_claim_due_even_across_runs(self):
        self.complete()
        req = cross.request(self.s, vault.snapshot(self.d, self.s), audit())
        cross.report(self.s, outcome(req))
        self.approve()
        self.build(reuse="latest")
        self.assertEqual(vault.accounting(self.s)["reused_peer_claims"], 1)
        (self.data / "stock.txt").write_bytes(b"recount")
        self.build(reuse="latest")
        view = vault.issue(self.s, ["lead"], "host")["lead"]
        vault.receive(self.d, self.s, "lead", reply(view, {"stock.json": body()}))
        self.assertIn("due", [r["status"] for r in self.s["reviews"].values()])
        with self.assertRaisesRegex(ValueError, "Outstanding"):
            self.approve()
