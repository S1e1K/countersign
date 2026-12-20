"""Client and permission checks use fake replies and private local sockets only."""

import http.client
import json
from pathlib import Path
from subprocess import CompletedProcess
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import brief
import clients
import cross
import gate
from rules import encode
import test_workflow
from test_workflow import body, reply, outcome, audit
import vault
import window
import worker


def mocked_events(extra=None):
    responses = [
        {"type": "turn.started"},
        *([] if extra is None else [extra]),
        {"type": "item.completed", "item": {"type": "agent_message", "text": "last"}},
        {
            "type": "turn.completed",
            "usage": {
                "input_tokens": 12,
                "cached_input_tokens": 10,
                "output_tokens": 8,
                "reasoning_output_tokens": 5,
            },
        },
    ]
    return CompletedProcess([], 0, b"\n".join(map(encode, responses)), b"")


class Subscription(unittest.TestCase):
    setUp = test_workflow.Workspace.setUp
    build = test_workflow.Workspace.build
    complete = test_workflow.Workspace.complete
    approve = test_workflow.Workspace.approve

    def test_auto_batch_one_pass_then_skip(self):
        self.build()

        def fake(view, *args):
            file = view["jobs"][0]["outputs"][0]
            return reply(view, {file: body()}), dict(tokens=600)

        with (
            patch.object(clients, "login", return_value={}) as login,
            patch.object(clients, "perform", fake),
        ):
            opts = {"lead": ("codex", "medium"), "north": ("codex", "low")}
            self.assertEqual(clients.deliver(self.d, opts), [])
            self.assertEqual(clients.deliver(self.d, opts), [])
            login.assert_called_once()
            with vault.transaction(self.d, False) as (_, s):
                self.assertEqual(vault.meter(s)["tokens"], 1200)
                self.assertTrue(s["stage"])

    def test_policy_keeps_unrequested_clients_offline(self):
        self.build()
        with patch.object(clients, "login") as login:
            self.assertRaises(ValueError, clients.deliver, self.d, {"bad": ("codex", "low")})
            login.assert_not_called()
        self.assertRaises(ValueError, clients.login, "unapproved")

    def test_interrupted_model_is_not_retried(self):
        self.build()
        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", side_effect=worker.WorkerError("quota")) as perform,
        ):
            result = clients.deliver(self.d, {"lead": ("codex", "medium")})
            self.assertEqual(result, [{"actor": "lead", "error": "quota"}])
            perform.assert_called_once()
            with vault.transaction(self.d, False) as (_, s):
                self.assertEqual(s["lanes"]["lead"]["status"], "ready")
                self.assertEqual(vault.meter(s)["unmetered"], 1)
                self.assertEqual(vault.accounting(s)["by_role"][0]["effort"], "medium")

    def test_invalid_format_still_charged(self):
        self.build()
        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", return_value=("malformed", dict(tokens=5432))),
        ):
            self.assertTrue(clients.deliver(self.d, {"lead": ("codex", "medium")}))
            with vault.transaction(self.d, False) as (_, s):
                self.assertEqual(vault.meter(s)["tokens"], 5432)
                self.assertEqual(vault.meter(s)["reply_bytes"], len(b"malformed"))
                self.assertFalse(s["stage"])

    def test_rejected_actions_keep_real_usage_but_never_publish_a_draft(self):
        extra = {"type": "item.completed", "item": {"type": "command_execution", "text": "private"}}
        cases = [
            ("codex", mocked_events(extra), 20),
            ("codex-text", CompletedProcess([], 1, mocked_events().stdout, b"private"), 20),
            (
                "claude",
                CompletedProcess(
                    [],
                    1,
                    encode(
                        {
                            "is_error": True,
                            "result": "private",
                            "usage": {
                                "input_tokens": 12,
                                "output_tokens": 3,
                                "cache_read_input_tokens": 5,
                                "cache_creation_input_tokens": 4,
                                "unexpected": "private",
                            },
                        }
                    ),
                    b"",
                ),
                24,
            ),
            ("codex", CompletedProcess([], 1, b"private", b""), None),
            (
                "codex",
                CompletedProcess(
                    [], 1, mocked_events().stdout + b"\n" + mocked_events().stdout, b""
                ),
                None,
            ),
        ]
        for provider, events, tokens in cases:
            with self.subTest(provider=provider, tokens=tokens):
                self.build()
                with (
                    patch.object(clients, "login", return_value={"cli": provider}),
                    patch.object(worker, "invoke", return_value=events) as call,
                ):
                    failures = clients.deliver(self.d, {"lead": (provider, "medium")})
                    call.assert_called_once()
                    self.assertEqual(len(failures), 1)
                with vault.transaction(self.d, False) as (_, s):
                    self.assertEqual(vault.meter(s)["tokens"], tokens)
                    self.assertEqual(vault.meter(s)["unmetered"], int(tokens is None))
                    self.assertEqual(s["metrics"][0]["status"], "failed")
                    self.assertNotIn("private", str((failures, s["metrics"])))
                    self.assertFalse(s["stage"])

    def test_failed_peer_role_bills_usage_and_instructions_once(self):
        self.complete()
        vault.persist(self.d, self.s)
        error = worker.WorkerError("failed", counts={"input_tokens": 12, "output_tokens": 4})
        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", side_effect=error) as model,
        ):
            faults = clients.review(
                self.d, self.s["stage"]["review"], [audit()], {"north": ("codex-text", "medium")}
            )
            self.assertEqual(len(faults), 1)
            model.assert_called_once()
        with vault.transaction(self.d, False) as (_, s):
            metric = s["metrics"][-1]
            self.assertEqual(metric["tokens"], 16)
            self.assertEqual(metric["role_bytes"], len(clients.envelopes.TEXT_ROLE))
            self.assertEqual(metric["status"], "failed")
            self.assertTrue(any(v["status"] == "due" for v in s["reviews"].values()))

    def test_interrupted_review_returns_to_due(self):
        self.complete()
        vault.persist(self.d, self.s)
        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", return_value=("bad", dict(tokens=324))),
        ):
            faults = clients.review(
                self.d, self.s["stage"]["review"], [audit()], {"north": ("codex", "low")}
            )
            self.assertEqual(len(faults), 1)
            with vault.transaction(self.d, False) as (_, s):
                self.assertTrue(any(v["status"] == "due" for v in s["reviews"].values()))
                self.assertEqual(s["metrics"][-1]["reply_bytes"], 3)

    def test_outstanding_review_cannot_be_accepted_then_same_request_is_reused(self):
        self.complete()
        vault.persist(self.d, self.s)
        with (
            patch.object(clients, "login", return_value={}),
            patch.object(
                clients, "perform", side_effect=lambda view, *args: (outcome(view), {"tokens": 300})
            ) as perform,
        ):
            for _ in range(2):
                self.assertFalse(
                    clients.review(
                        self.d, self.s["stage"]["review"], [audit()], {"north": ("codex", "low")}
                    )
                )
            perform.assert_called_once()

    def test_codex_turn_totals_are_counted_once(self):
        with patch.object(worker, "invoke", return_value=mocked_events()) as call:
            text, usage = clients.codex_packet(
                {"goal": "sensitive detail"}, "medium", 60, {"cli": "codex"}
            )
            self.assertEqual(clients.total(usage, "codex"), 20)
            self.assertEqual(text, "last")
            args, body, _ = call.call_args.args
            self.assertNotIn("sensitive detail", str(args))
            self.assertIn(b"sensitive detail", body)
            self.assertIn("read-only", args)
            self.assertIn("--ephemeral", args)
            self.assertIn("shell_tool", args)
        self.assertIsNone(clients.total({"input_tokens": 2}, "codex"))
        self.assertIsNone(clients.total({"input_tokens": 2, "output_tokens": 2}, "claude"))
        self.assertEqual(
            clients.total(
                {
                    "input_tokens": 2,
                    "output_tokens": 4,
                    "cache_read_input_tokens": 5,
                    "cache_creation_input_tokens": 1,
                },
                "claude",
            ),
            12,
        )

    def test_codex_exit_and_unsupported_actions(self):
        bad = {"type": "item.completed", "item": {"type": "command_execution"}}
        with patch.object(worker, "invoke", return_value=mocked_events(bad)):
            self.assertRaises(
                worker.WorkerError, clients.codex_packet, {}, "medium", 45, {"cli": "codex"}
            )
        with (
            patch.object(clients, "locate", return_value="codex"),
            patch.object(
                worker,
                "invoke",
                return_value=CompletedProcess([], 0, b"Logged in using an API key", b""),
            ),
        ):
            self.assertRaises(worker.Unavailable, clients.login, "codex")

    def test_no_default_secrets(self):
        with patch.dict(
            "os.environ", {"ANTHROPIC_API_KEY": "example", "OPENAI_API_KEY": "example"}
        ):
            self.assertNotIn("OPENAI_API_KEY", worker.environment())
            self.assertNotIn("ANTHROPIC_API_KEY", worker.environment())

    def test_static_site_gate_rechecks_after_repair(self):
        self.complete()
        slot = self.root / "colophon"
        (slot / "scripts").mkdir(parents=True)
        (slot / "scripts/check.py").write_bytes(b"")
        report = dict(
            passed=True, errors=0, warnings=2, groups=[], external_refs=3, retest_count=1, files=2
        )
        review = self.s["stage"]["review"]
        with patch.object(
            gate.subprocess, "run", return_value=CompletedProcess([], 0, encode(report), b"")
        ):
            self.assertEqual(gate.colophon(self.d, self.s, review, slot)["status"], "pass")
        vault.revise(self.d, self.s, review, [(["sales.json"], "Fix one item")])
        view = vault.issue(self.s, ["north"], "host")["north"]
        vault.receive(self.d, self.s, "north", reply(view, {"sales.json": body()}))
        self.assertRaises(ValueError, self.approve)
        self.assertEqual(self.s["reviews"]["site"]["status"], "due")

    def test_binding_injects_shared_fields_and_blocks_contradictions(self):
        self.raw.pop("links")
        (self.data / "decision.json").write_bytes(b"17")
        job = self.raw["jobs"][0]
        job["sources"].append("decision.json")
        job["bind"] = {"stock.json": {"qty": "decision.json"}}
        self.build()
        v = vault.issue(self.s, ["lead"], "host")["lead"]
        vault.receive(self.d, self.s, "lead", reply(v, {"stock.json": body(qty=18)}))
        self.assertEqual(self.s["lanes"]["lead"]["todo"], ["stock.json"])
        v = vault.issue(self.s, ["lead"], "host")["lead"]
        vault.receive(self.d, self.s, "lead", reply(v, {"stock.json": {"label": "green"}}))
        self.assertEqual(json.loads(self.s["lanes"]["lead"]["drafts"]["stock.json"]), body())

    def test_null_is_not_an_implicit_zero(self):
        rule = {
            "id": "sum",
            "file": "stock.json",
            "rows": "/rows",
            "value": "/n",
            "total": "/total",
        }
        self.raw["sums"] = [rule]
        scope = brief.prepare(self.raw, self.data)
        scope.pop("links")
        data = {"stock.json": '{"rows":{"a":{"n":1},"b":{"n":null}},"total":1}'}
        self.assertEqual(cross.interfaces(scope, data)["sum:sum"]["status"], "fail")
        rule["skip_null"] = True
        self.assertEqual(cross.interfaces(scope, data)["sum:sum"]["status"], "pass")
        data["stock.json"] = '{"rows":[{"n":true}],"total":1}'
        self.assertEqual(cross.interfaces(scope, data)["sum:sum"]["status"], "fail")

    def test_reviewer_and_supervisor_views_are_read_limited(self):
        self.build()
        args = SimpleNamespace(run=self.d, supervise=["lead", "north"])
        role, projection = window.scope(args)
        self.assertEqual(role, "status")
        self.assertEqual(set(projection["writers"]["lead"]), {"pending", "status"})
        args.supervise = ["north"]
        self.assertRaises(ValueError, window.scope, args)

    def test_loopback_one_return_and_no_lead_operations(self):
        self.build()
        a = SimpleNamespace(run=self.d, supervise=None, writer="lead")
        with window.HTTPServer(("127.0.0.1", 0), window.handler(a, "token")) as server:
            server.mode, server.view = window.scope(a)
            server.expiry, server.used = time.monotonic() + 10, False
            thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
            thread.start()
            try:

                def send(url="/view", key="token", payload=None, origin=None):
                    conn = http.client.HTTPConnection(*server.server_address, timeout=3)
                    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
                    if origin:
                        headers["Origin"] = origin
                    conn.request("POST" if payload is not None else "GET", url, payload, headers)
                    r = conn.getresponse()
                    data = r.read()
                    conn.close()
                    return r.status, data

                self.assertEqual(send(key="other")[0], 403)
                self.assertEqual(send(origin="https://example.org")[0], 403)
                self.assertEqual(send("/lead")[0], 403)
                self.assertEqual(send("/accept")[0], 403)
                status, data = send()
                self.assertEqual(status, 200)
                self.assertNotIn(b"retail", data)
                self.assertEqual(send(payload="{}")[0], 400)
                raw = reply(server.view, {"stock.json": body()})
                self.assertEqual(send(payload=raw)[0], 200)
                self.assertEqual(send(payload=raw)[0], 403)
            finally:
                server.shutdown()
                thread.join(timeout=2)
