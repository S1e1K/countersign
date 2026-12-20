"""The first valid return may start preparation. Only the assembled delivery can pass."""

import json
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import changes
import clients
import cs
import finish
import envelopes
from rules import encode
import plan
import test_workflow
from test_workflow import body, reply
import vault
import worker

ROUTE = {"lead": ("codex", "low"), "north": ("claude", "medium")}
GROUPS = ["north=sales", "prep=manifest"]


class FirstReady(unittest.TestCase):
    build = test_workflow.Workspace.build

    def setUp(self):
        test_workflow.Workspace.setUp(self)
        (self.data / "reference.txt").write_text("common release facts", encoding="utf-8")
        self.raw["jobs"].append(
            {
                "id": "manifest",
                "goal": "Prepare the manifest",
                "outputs": ["manifest.json"],
                "sources": ["reference.txt"],
            }
        )
        self.raw["links"].append(
            {
                "id": "manifest-qty",
                "left": ["manifest.json", "/qty"],
                "right": ["stock.json", "/qty"],
            }
        )

    def read(self):
        with vault.transaction(self.d, False) as (_, state):
            return state

    def compete(self, first, after_all=False, late_qty=17, fail_closing=False):
        self.build(GROUPS)
        ready = threading.Barrier(2, timeout=4)
        triggered = threading.Event()
        completed = []
        closed = []
        landed = threading.Event()
        receive = vault.receive

        def observe(d, state, actor, *args):
            result = receive(d, state, actor, *args)
            if actor == first:
                landed.set()
            return result

        first_file = "stock.json" if first == "lead" else "sales.json"

        def fake(view, provider, effort, *ignored):
            name = view["jobs"][0]["outputs"][0]
            if name == "manifest.json":
                self.assertEqual((provider, effort), ROUTE[first])
                self.assertEqual(set(view["sources"]), {"reference.txt"})
                self.assertNotIn("retail", str(view))
                self.assertNotIn("warehouse", str(view))
                self.assertEqual(len(completed), 2 if after_all else 1)
                self.assertIsNone(self.read()["stage"])
                closed.append(name)
                triggered.set()
                if fail_closing:
                    raise worker.WorkerError("unavailable")
                value = 17
            else:
                ready.wait()
                if name != first_file:
                    if after_all:
                        # Wait for the first receipt to land, not an assumed thread order.
                        self.assertTrue(landed.wait(4))
                        self.assertFalse(triggered.is_set())
                    else:
                        self.assertTrue(triggered.wait(4))
                value = 17 if name == first_file else late_qty
                completed.append(name)
            return reply(view, {name: body(value)}), {"tokens": 100}

        with (
            patch.object(vault, "receive", side_effect=observe),
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", side_effect=fake),
        ):
            errors = clients.deliver(self.d, ROUTE, finish="prep", after_all=after_all)
        self.assertEqual(bool(errors), fail_closing)
        self.assertEqual(closed, ["manifest.json"])
        state = self.read()
        self.assertEqual(set(state["lanes"]), set(ROUTE))
        self.assertEqual(len(state["metrics"]), 3)
        self.assertEqual(len({m["batch"] for m in state["metrics"] if m.get("batch")}), 1)
        self.assertEqual(state["metrics"][-1]["actor"], first)
        self.assertEqual(state["metrics"][-1]["role"], "finish")
        self.assertIsNone(state["accepted"])
        self.assertEqual(vault.status(self.d, state)["finish"]["pending"], 0 if after_all else 1)
        return state

    def test_lead_can_take_first_without_stopping_the_other_writer(self):
        s = self.compete("lead")
        self.assertEqual(s["lanes"]["lead"]["jobs"], ["stock", "manifest"])
        self.assertEqual(vault.meter(s)["tokens"], 300)
        vault.accept(self.d, s, s["stage"]["review"], "Verified independent quantities")

    def test_peer_can_finish_and_cannot_accept_a_disagreement(self):
        s = self.compete("north", late_qty=18)
        self.assertEqual(s["lanes"]["north"]["jobs"], ["sales", "manifest"])
        with self.assertRaisesRegex(ValueError, "Outstanding"):
            vault.accept(self.d, s, s["stage"]["review"], "premature")
        self.assertEqual(s["reviews"]["join:manifest-qty"]["status"], "fail")

    def test_wait_all_keeps_the_same_winner_but_delays_the_call(self):
        self.compete("north", after_all=True)

    def test_failed_closing_keeps_originals_for_repair_and_counts_the_call(self):
        s = self.compete("north", fail_closing=True)
        self.assertEqual(s["lanes"]["north"]["todo"], ["manifest.json"])
        self.assertEqual(set(vault.merged(s)), {"stock.json", "sales.json"})
        self.assertIsNone(s["stage"])
        self.assertEqual(vault.meter(s)["unmetered"], 1)

    def test_budget_and_authority_are_checked_before_any_client(self):
        self.build(GROUPS, limits=dict(calls=2, bytes=50000, tokens=None))
        with patch.object(clients, "login") as login:
            for actor in ("lead", "other", "prep"):
                with self.assertRaises(ValueError):
                    clients.deliver(self.d, ROUTE, finish=actor)
            with self.assertRaises(ValueError):
                clients.deliver(self.d, {"lead": ROUTE["lead"]}, finish="prep")
            with self.assertRaises(ValueError):
                clients.deliver(self.d, ROUTE, after_all=True)
            login.assert_not_called()
        self.assertFalse(self.read()["metrics"])

    def test_text_role_reserves_both_primary_and_possible_final_instructions(self):
        self.build(GROUPS)
        route = dict(ROUTE, lead=("codex-text", "medium"))
        inputs = {k: plan.packet(self.s, k) for k in route}
        offer = finish.prepare(self.s, "prep", route, inputs, None)
        self.assertEqual(offer["role_bytes"], {"lead": len(envelopes.TEXT_ROLE), "north": 0})
        minimum = (
            sum(len(encode(v)) for v in inputs.values())
            + len(encode(offer["views"]["lead"]))
            + 2 * len(envelopes.TEXT_ROLE)
        )
        with vault.transaction(self.d) as (_, s):
            s["limits"]["bytes"] = minimum - 1
        with patch.object(clients, "login") as login:
            self.assertRaisesRegex(
                ValueError, "Byte cap", clients.deliver, self.d, route, finish="prep"
            )
            login.assert_not_called()
        self.assertFalse(self.read()["metrics"])

    def test_no_route_may_convert_an_independent_check_to_self_review(self):
        self.raw["expect"] = [
            {
                "id": "observed",
                "from": "stock",
                "question": "Quantity?",
                "target": ["manifest.json", "/qty"],
            }
        ]
        self.build(GROUPS)
        with patch.object(clients, "login") as login:
            with self.assertRaisesRegex(ValueError, "separate writers"):
                clients.deliver(self.d, ROUTE, finish="prep")
            login.assert_not_called()

    def test_obsolete_grant_cannot_be_claimed(self):
        self.build(GROUPS)
        s = self.s
        offer = finish.prepare(s, "prep", ROUTE, {a: plan.packet(s, a) for a in ROUTE})
        views = vault.issue(s, list(ROUTE), "host")
        vault.receive(self.d, s, "lead", reply(views["lead"], {"stock.json": body()}))
        (self.data / "reference.txt").write_text("revised evidence", encoding="utf8")
        changes.replace_inputs(self.d, s, self.data, at=changes.revision(s))
        with self.assertRaisesRegex(ValueError, "changed"):
            finish.take(s, offer, "lead")
        self.assertEqual(s["lanes"]["prep"]["status"], "ready")
        self.assertEqual(len(s["metrics"]), 2)

    def test_a_tie_never_issues_two_closing_tickets(self):
        self.build(GROUPS)
        ready = threading.Barrier(2, timeout=5)
        closings = []

        def fake(view, provider, *ignored):
            name = view["jobs"][0]["outputs"][0]
            if name == "manifest.json":
                closings.append(provider)
            else:
                ready.wait()
            return reply(view, {name: body()}), {"tokens": 5}

        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", side_effect=fake),
        ):
            self.assertEqual(clients.deliver(self.d, ROUTE, finish="prep"), [])
        state = self.read()
        self.assertEqual(len(closings), 1)
        self.assertEqual(len([m for m in state["metrics"] if m.get("role") == "finish"]), 1)
        self.assertEqual(vault.meter(state)["tokens"], 15)
        self.assertTrue(state["stage"])

    def test_authorization_beats_arrival_and_does_not_expose_inputs(self):
        self.build(GROUPS)
        received = threading.Event()
        receive = vault.receive
        grants = []

        def observe(d, state, actor, *args):
            result = receive(d, state, actor, *args)
            if actor == "north":
                received.set()
            return result

        def fake(view, provider, *ignored):
            name = view["jobs"][0]["outputs"][0]
            if name == "stock.json":
                self.assertTrue(received.wait(4))
            if "reference.txt" in view["sources"]:
                grants.append((provider, name))
            return reply(view, {name: body()}), {"tokens": 1}

        with (
            patch.object(vault, "receive", side_effect=observe),
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", side_effect=fake),
        ):
            errors = clients.deliver(self.d, ROUTE, finish="prep", eligible=["lead"])
        self.assertFalse(errors)
        self.assertEqual(grants, [("codex", "manifest.json")])
        self.assertEqual(vault.status(self.d, self.read())["finish"]["by"], "lead")

    def test_unknown_or_repeated_finisher_fails_before_login(self):
        self.build(GROUPS)
        with patch.object(clients, "login") as login:
            for actors in ([], ["other"], ["lead", "lead"], ["prep"]):
                with self.assertRaises(ValueError):
                    clients.deliver(self.d, ROUTE, finish="prep", eligible=actors)
            with self.assertRaises(ValueError):
                clients.deliver(self.d, ROUTE, eligible=["lead"])
            login.assert_not_called()
        self.assertFalse(self.read()["metrics"])

    def test_early_invalid_return_never_triggers_a_closing_call(self):
        self.build(GROUPS)
        rejected = threading.Event()
        receive = vault.receive

        def observe(d, state, actor, *args):
            result = receive(d, state, actor, *args)
            if actor == "lead":
                rejected.set()
            return result

        def fake(view, *ignored):
            name = view["jobs"][0]["outputs"][0]
            self.assertNotEqual(name, "manifest.json")
            if name == "sales.json":
                self.assertTrue(rejected.wait(4))
            return reply(view, {name: {} if name == "stock.json" else body()}), {"tokens": 7}

        with (
            patch.object(vault, "receive", side_effect=observe),
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", side_effect=fake),
        ):
            clients.deliver(self.d, ROUTE, finish="prep")
        state = self.read()
        self.assertEqual(state["lanes"]["prep"]["status"], "ready")
        self.assertEqual(state["metrics"][0]["status"], "invalid")
        self.assertEqual(vault.meter(state)["tokens"], 14)
        self.assertIsNone(state["stage"])

    def test_an_intervening_revoke_on_another_writer_prevents_closing(self):
        self.build(GROUPS)
        s = self.s
        offer = finish.prepare(s, "prep", ROUTE, {a: plan.packet(s, a) for a in ROUTE}, ["lead"])
        issued = vault.issue(s, list(ROUTE), "host")
        vault.receive(self.d, s, "lead", reply(issued["lead"], {"stock.json": body()}))
        with self.assertRaisesRegex(ValueError, "missing"):
            finish.take(s, offer, "lead", after_all=True)
        vault.expire(s, "north")
        vault.issue(s, ["north"], "host")
        with self.assertRaisesRegex(ValueError, "changed"):
            finish.take(s, offer, "lead")
        self.assertEqual(s["lanes"]["prep"]["status"], "ready")

    def test_changed_closing_inputs_during_login_stop_the_batch(self):
        self.build(GROUPS)

        def update(provider):
            if provider == "codex":
                (self.data / "reference.txt").write_text("new reference", encoding="utf8")
                with vault.transaction(self.d) as (d, s):
                    changes.replace_inputs(d, s, self.data, at=changes.revision(s))
            return {}

        with (
            patch.object(clients, "login", side_effect=update),
            patch.object(clients, "perform") as run,
        ):
            with self.assertRaises(ValueError):
                clients.deliver(self.d, ROUTE, finish="prep")
            run.assert_not_called()
        self.assertFalse(self.read()["metrics"])

    def test_cli_keeps_a_failed_join_open(self):
        spec = self.root / "scope.json"
        spec.write_text(json.dumps(self.raw), encoding="utf8")
        args = cs.parser().parse_args(
            [
                "start",
                "--brief",
                str(spec),
                "--sources",
                str(self.data),
                "--root",
                str(self.root),
                "--team",
                GROUPS[0],
                "--team",
                GROUPS[1],
                "--client",
                "north=codex",
                "--client",
                "lead=codex",
                "--finish",
                "prep",
                "--finisher",
                "north",
            ]
        )

        def fake(view, *_):
            name = view["jobs"][0]["outputs"][0]
            return reply(view, {name: body(9 if name == "manifest.json" else 17)}), dict(tokens=3)

        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", side_effect=fake),
        ):
            result, code = cs.execute(args)
        self.assertEqual(code, 1)
        self.assertEqual(result["usage"]["calls"], 3)
        self.assertEqual(result["finish"]["by"], "north")
        self.assertEqual(result["phase"], "review")
        self.assertIn("fail", result["checks"].values())


if __name__ == "__main__":
    unittest.main()
