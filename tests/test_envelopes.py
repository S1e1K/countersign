"""Text returns get a closed filename set, a counted schema and content-free diagnostics."""

from pathlib import Path
import json
import sys
import unittest
from subprocess import CompletedProcess
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import clients
import cs
import envelopes
import plan
import test_workflow
import vault
import worker
from rules import encode

AUTH = {"lead": ("codex", "medium")}


class Envelopes(unittest.TestCase):
    build = test_workflow.Workspace.build

    def setUp(self):
        test_workflow.Workspace.setUp(self)
        self.raw["jobs"] = [
            {
                "id": "stock",
                "goal": "Read the record",
                "sources": ["stock.txt"],
                "outputs": ["report.md", "checks.py"],
            }
        ]
        self.raw["links"] = []
        self.build([])
        self.view = plan.packet(self.s, "lead")

    def test_schema_contains_no_goal_or_other_inputs_and_ignores_mixed_shapes(self):
        shape = envelopes.schema(self.view)
        self.assertFalse(shape["additionalProperties"])
        self.assertEqual(shape["properties"]["ticket"]["enum"], [self.view["ticket"]])
        files = shape["properties"]["files"]
        self.assertFalse(files["additionalProperties"])
        self.assertEqual(set(files["required"]), {"report.md", "checks.py"})
        self.assertNotIn("stock.txt", str(shape))
        self.assertNotIn("warehouse", str(shape))
        self.assertNotIn(self.view["goal"], str(shape))
        self.assertEqual(envelopes.size(self.view, "claude"), 0)
        self.assertIsNone(envelopes.schema(dict(self.view, expect={"id": "Confirm?"})))
        for item in (
            {"outputs": ["x.md"]},
            {"outputs": ["x.json", "x.md"]},
            {"outputs": ["x.md", "y.md"], "patch": {"x.md": "x.md"}},
        ):
            self.assertIsNone(envelopes.schema(dict(self.view, jobs=[item])))

    def test_response_schema_written_inside_the_disposable_workspace_only(self):
        seen = []

        def run(cmd, **opts):
            root = Path(opts["cwd"])
            seen.append(root)
            path = root / cmd[cmd.index("--output-schema") + 1]
            self.assertEqual(path.parent, root)
            self.assertEqual(json.loads(path.read_bytes()), envelopes.schema(self.view))
            self.assertNotIn("stock.txt", str(cmd))
            self.assertNotIn(self.view["ticket"], str(cmd))
            self.assertEqual(opts["input"], encode(self.view))
            events = [
                {"type": "item.completed", "item": {"type": "agent_message", "text": "done"}},
                {"type": "turn.completed", "usage": {"input_tokens": 50, "output_tokens": 25}},
            ]
            return CompletedProcess(cmd, 0, b"\n".join(map(encode, events)), b"")

        with patch.object(worker.subprocess, "run", side_effect=run):
            body, _ = clients.codex_packet(self.view, "medium", 45, {"cli": "codex"})
        self.assertEqual(body, "done")
        self.assertFalse(seen[0].exists())

    def test_text_profile_is_fixed_isolated_and_explicit(self):
        seen = []

        def run(cmd, **opts):
            root = Path(opts["cwd"])
            seen.append(root)
            self.assertEqual(cmd[1 : 1 + len(clients.SAFE)], list(clients.SAFE))
            self.assertIn("read-only", cmd)
            self.assertIn("--ephemeral", cmd)
            self.assertFalse(opts["shell"])
            profile = root / "role.md"
            if len(seen) == 1:
                self.assertEqual(profile.read_bytes(), envelopes.TEXT_ROLE)
                self.assertIn('model_instructions_file="role.md"', cmd)
                self.assertNotIn(self.view["ticket"], profile.read_text("utf8"))
                self.assertNotIn("stock.txt", profile.read_text("utf8"))
            else:
                self.assertFalse(profile.exists())
                self.assertNotIn("model_instructions_file", str(cmd))
            self.assertEqual(json.loads(opts["input"]), self.view)
            self.assertTrue((root / "reply.schema.json").is_file())
            events = [
                {"type": "item.completed", "item": {"type": "agent_message", "text": "returned"}},
                {
                    "type": "turn.completed",
                    "usage": {"input_tokens": 45, "cached_input_tokens": 40, "output_tokens": 10},
                },
            ]
            return CompletedProcess(cmd, 0, b"\n".join(map(encode, events)), b"")

        with patch.object(worker.subprocess, "run", side_effect=run):
            for client in ("codex-text", "codex"):
                body, metrics = clients.perform(
                    self.view, client, "medium", 45, {"cli": "codex"}, "sonnet"
                )
                self.assertEqual((body, metrics["tokens"]), ("returned", 55))
        self.assertEqual(len(set(seen)), 2)
        self.assertFalse(any(p.exists() for p in seen))

    def test_explicit_role_is_charged_before_login_and_in_cost(self):
        cap = len(encode(self.view)) + envelopes.size(self.view, "codex-text")
        auth = {"lead": ("codex-text", "medium")}
        with vault.transaction(self.d) as (_, s):
            s["limits"]["bytes"] = cap + len(envelopes.TEXT_ROLE) - 1
        with patch.object(clients, "login") as login:
            self.assertRaisesRegex(ValueError, "Byte cap", clients.deliver, self.d, auth)
            login.assert_not_called()
        with vault.transaction(self.d) as (_, s):
            s["limits"]["bytes"] += 1

        def fake(view, *unused):
            data = {"report.md": "content", "checks.py": "pass\n"}
            return test_workflow.reply(view, data), {
                "tokens": 51,
                "counts": {"input_tokens": 43, "output_tokens": 8, "cached_input_tokens": 12},
            }

        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", side_effect=fake),
        ):
            self.assertFalse(clients.deliver(self.d, auth))
        with vault.transaction(self.d, False) as (_, s):
            self.assertEqual(vault.meter(s)["request_bytes"], cap + len(envelopes.TEXT_ROLE))
            self.assertEqual(s["metrics"][0]["role_bytes"], len(envelopes.TEXT_ROLE))
            stats = vault.accounting(s)["by_role"][0]
            self.assertEqual(
                (stats["client"], stats["tokens"], stats["cached_input_tokens"]),
                ("codex-text", 51, 12),
            )

    def test_schema_counts_toward_byte_limit_before_login(self):
        cap = len(encode(self.view))
        with vault.transaction(self.d) as (_, s):
            s["limits"]["bytes"] = cap
        with patch.object(clients, "login") as login:
            with self.assertRaisesRegex(ValueError, "Byte cap"):
                clients.deliver(self.d, AUTH)
            login.assert_not_called()

    def test_preview_and_real_receipt_include_the_same_size(self):
        (self.data / "report.txt").write_bytes(b"notes")
        args = cs.parser().parse_args(
            [
                "work",
                "--request",
                "-",
                "--inputs",
                str(self.data),
                "--root",
                str(self.root / "records"),
                "--client",
                "codex",
                "--preview",
            ]
        )

        def fake(view, *unused):
            data = {n: "content" for job in view["jobs"] for n in job["outputs"]}
            return test_workflow.reply(view, data), {"tokens": 20}

        with (
            patch.object(
                cs,
                "load_text",
                return_value="Outputs: report.md, checks.md\nList stock and checks.",
            ),
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", side_effect=fake),
        ):
            preview, code = cs.execute(args)
            self.assertEqual(code, 0)
            self.assertEqual(preview["role_bytes"], 0)
            args.client = "codex-text"
            compact, code = cs.execute(args)
            self.assertEqual(
                compact["request_bytes"] - preview["request_bytes"], len(envelopes.TEXT_ROLE)
            )
            args.preview = False
            sent, code = cs.execute(args)
            self.assertEqual(code, 0)
        self.assertGreater(preview["schema_bytes"], 0)
        self.assertEqual(compact["request_bytes"], sent["usage"]["request_bytes"])

    def test_failed_return_never_echoes_the_draft_or_retries(self):
        examples = [
            ('{"private-string":', "json"),
            ('{"ticket":"wrong","files":{"hidden":"private-string"}}', "ticket"),
            (test_workflow.reply(self.view, {"extra.txt": "private-string"}), "file_set"),
            ('{"files":{},"files":{},"ticket":"private-string"}', "duplicate_key"),
            ('{"private-string":"draft"}', "envelope"),
        ]
        for raw, code in examples:
            with self.subTest(category=code):
                self.build([])
                view = plan.packet(self.s, "lead")
                raw = raw.replace(self.view["ticket"], view["ticket"])
                with (
                    patch.object(clients, "login", return_value={}),
                    patch.object(clients, "perform", return_value=(raw, {"tokens": 47})) as perform,
                ):
                    error = clients.deliver(self.d, AUTH)
                    perform.assert_called_once()
                self.assertEqual(error[0]["issue"], code)
                if code == "json":
                    self.assertEqual(error[0]["line"], 1)
                    self.assertGreater(error[0]["column"], 0)
                with vault.transaction(self.d, False) as (_, state):
                    self.assertIsNone(state["stage"])
                    self.assertEqual(vault.meter(state)["tokens"], 47)
                    self.assertEqual(state["metrics"][0]["issue"], code)
                    self.assertNotIn("private-string", str((state, error)))


if __name__ == "__main__":
    unittest.main()
