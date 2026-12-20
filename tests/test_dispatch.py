"""Offline checks: never calls a network service or uses a real customer record."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import dispatch as q
import rules as r
import worker as w


def spec():
    return {
        "goal": "unit",
        "context": "",
        "criteria": ["syntax", "fields"],
        "outputs": {"out.json": {"contains": ["ok"], "forbid": ["bad"], "max_chars": 100}},
    }


def reply(body='{"ok":1}'):
    return (json.dumps({"files": {"out.json": body}}), {"model": ["offline"]})


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name)
        self.d = q.project(self.p, "unit", True) / "entry"
        self.t = spec()
        self.s = q.create(self.d, self.t)
        auth = patch.object(w, "doctor", return_value={"cli": "offline"})
        self.auth = auth.start()
        self.addCleanup(auth.stop)
        net = patch.object(w, "send", return_value=reply())
        self.cli = net.start()
        self.addCleanup(net.stop)

    def call(self, **kw):
        q.run(self.d, self.s, self.t, **kw)

    def approve(self):
        q.accept(
            self.d,
            self.s,
            self.t,
            {"review_id": q.review_id(self.s), "evidence": ["scope checked", "parsed JSON"]},
        )

    def test_valid_and_revised(self):
        self.call()
        self.assertEqual(self.s["phase"], "review")
        self.assertFalse((self.d / "accepted").exists())
        first = q.review_id(self.s)
        q.revise(self.d, self.s, "change")
        self.cli.return_value = reply('{"ok":2}')
        self.call()
        self.assertEqual(
            self.cli.call_args.args[0]["revision"]["previous_output"]["out.json"], '{"ok":1}'
        )
        self.assertRaises(
            ValueError,
            q.accept,
            self.d,
            self.s,
            self.t,
            {"review_id": first, "evidence": ["checked 1", "checked 2"]},
        )
        self.approve()
        q.verify(self.d, *q.load(self.d))
        self.assertEqual((self.d / "accepted/out.json").read_text(), '{"ok":2}')
        self.assertEqual((self.d / "attempt-01/draft/out.json").read_text(), '{"ok":1}')
        self.assertRaises(ValueError, self.call)

    def test_requires_evidence(self):
        self.call()
        for a in ([], ["checked"], ["pass", "pass"], ["same evidence"] * 2):
            self.assertRaises(
                ValueError,
                q.accept,
                self.d,
                self.s,
                self.t,
                {"review_id": q.review_id(self.s), "evidence": a},
            )

    def test_draft_change(self):
        self.call()
        (self.d / "attempt-01/draft/out.json").write_bytes(b'{"ok":0}')
        self.assertRaises(ValueError, self.approve)
        self.assertFalse((self.d / "accepted").exists())

    def test_file_injection(self):
        self.call()
        (self.d / "attempt-01/draft/extra.txt").write_bytes(b"x")
        self.assertRaises(ValueError, self.approve)

    def test_receipt_change(self):
        self.call()
        self.approve()
        receipt = r.read(self.d / "acceptance.json")
        receipt["verification"] = []
        q.save(self.d / "acceptance.json", receipt)
        self.assertRaises(ValueError, q.verify, self.d, self.s, self.t)

    def test_release_change(self):
        self.call()
        self.approve()
        (self.d / "accepted/out.json").write_bytes(b"{}")
        self.assertRaises(ValueError, q.verify, self.d, self.s, self.t)

    def test_changes_to_scope(self):
        q.save(self.d / "spec.json", dict(self.t, goal="new"))
        self.assertRaises(ValueError, q.load, self.d)

    def test_names_and_conflict(self):
        for i in ("../x", "x/y", "con", "lpt1", "", "AAA"):
            self.assertRaises(ValueError, r.safe_id, i)
        for n in (
            "../../x.md",
            "con.txt",
            ".env",
            "hook.cmd",
            "a/b.js",
            "C:foo.md",
            "tool.exe",
            "a:b.json",
        ):
            self.assertRaises(ValueError, r.spec_ok, dict(self.t, outputs={n: {}}))
        self.assertRaises(FileExistsError, q.create, self.d, self.t)

    def test_output_constraints(self):
        self.cli.return_value = reply("bad")
        self.call()
        self.assertEqual(self.s["phase"], "failed")
        self.assertEqual(len(self.s["rounds"][0]["errors"]), 3)
        self.assertRaises(ValueError, self.approve)
        self.assertRaises(ValueError, self.call)

    def test_round_limit(self):
        self.cli.return_value = ("not json", {})
        for i in range(3):
            self.call()
            if i < 2:
                q.revise(self.d, self.s, "please return valid JSON")
        self.assertEqual(self.s["phase"], "takeover")
        self.assertRaises(ValueError, q.revise, self.d, self.s, "retry")
        self.assertEqual(self.cli.call_count, 3)

    def test_spend_limit(self):
        self.cli.side_effect = w.Unavailable("Individual spend limit reached")
        self.assertRaises(w.Unavailable, self.call)
        self.assertEqual(q.load(self.d)[0]["phase"], "takeover")
        self.assertRaises(ValueError, self.call, retry=True)
        self.assertEqual(self.cli.call_count, 1)

    def test_failed_attempt_keeps_available_usage_outside_the_draft(self):
        counts = {"input_tokens": 45, "output_tokens": 3}
        self.cli.side_effect = w.Unavailable("quota", counts=counts)
        self.assertRaises(w.Unavailable, self.call)
        state = q.load(self.d)[0]
        self.assertEqual(state["failed_usage"], [{"attempt": 1, "usage": counts}])
        self.assertEqual(state["rounds"], [])
        self.assertEqual(state["phase"], "takeover")

    def test_wrong_account(self):
        self.auth.side_effect = w.Unavailable("workspace changed")
        self.assertRaises(w.Unavailable, self.call)
        self.cli.assert_not_called()
        self.assertEqual(self.s["phase"], "takeover")

    def test_interrupted(self):
        self.cli.side_effect = w.WorkerError("interrupted")
        self.assertRaises(w.WorkerError, self.call)
        self.assertEqual(self.s["phase"], "blocked")
        self.assertRaises(ValueError, self.call)
        self.cli.side_effect = None
        self.call(retry=True)
        self.assertEqual(self.s["phase"], "review")
        self.assertEqual(len(self.s["rounds"]), 1)

    def test_no_duplicate(self):
        with q.exclusive(self.d):
            with self.assertRaises(ValueError):
                with q.exclusive(self.d):
                    pass
        with q.exclusive(self.d):
            pass

    def deliver(self, packet):
        q.receive(
            self.d,
            self.s,
            self.t,
            {"packet_id": packet["packet_id"], "files": {"out.json": '{"ok":1}'}},
        )

    def test_offline_and_stale_receipts(self):
        first = q.issue(self.d, self.s, self.t)
        self.assertEqual(first, q.issue(self.d, *q.load(self.d)))
        self.deliver(first)
        old = q.review_id(self.s)
        q.revise(self.d, self.s, "focus on wording")
        second = q.issue(self.d, self.s, self.t)
        self.assertRaises(ValueError, self.deliver, first)
        self.assertEqual(self.s["phase"], "waiting")
        self.deliver(second)
        # Even identical files have a distinct review ID on the second pass.
        self.assertNotEqual(old, q.review_id(self.s))
        self.assertRaises(
            ValueError,
            q.accept,
            self.d,
            self.s,
            self.t,
            {"review_id": old, "evidence": ["first check", "second check"]},
        )
        self.approve()
        q.verify(self.d, *q.load(self.d))
        self.cli.assert_not_called()
        self.auth.assert_not_called()

    def test_no_cross_job_approval(self):
        self.call()
        other = self.p / "unit" / "other"
        state = q.create(other, self.t)
        q.run(other, state, self.t)
        self.assertNotEqual(q.review_id(self.s), q.review_id(state))

    def test_altered_packet(self):
        ticket = q.issue(self.d, self.s, self.t)
        q.save(self.d / "attempt-01/packet.json", dict(ticket, request={}))
        self.assertRaises(ValueError, self.deliver, ticket)
        self.assertEqual(q.load(self.d)[0]["phase"], "waiting")

    def test_receipt_field_missing(self):
        self.call()
        self.approve()
        del self.s["receipt_hash"]
        self.assertRaises(ValueError, q.verify, self.d, self.s, self.t)


class Guard(unittest.TestCase):
    def test_safety(self):
        for s in (
            "user@example.invalid",
            "sk-" + "a" * 30,
            "密码：fake_value",
            r"C:\Users\private\file",
            "内部时薪:600",
        ):
            self.assertRaises(ValueError, r.spec_ok, dict(spec(), context=s))
        r.clean("https://example.invalid")

    def test_payload(self):
        for x in (
            '{"files":{"out.json":"ok","x":"extra"}}',
            '{"files":{"out.json":"ok","out.json":"new"}}',
            '{"files":{"../out.json":"ok"}}',
            '{"files":{"out.json":"user@example.invalid"}}',
        ):
            self.assertRaises(ValueError, r.unpack, x, spec())
        self.assertTrue(r.checks({"x.py": "def ("}, {"outputs": {"x.py": {}}}))

    def test_pin_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "sig.json"
            q.save(p, {"identity": "matching"})
            with (
                patch.object(w, "PIN", p),
                patch.object(
                    w,
                    "login",
                    side_effect=[{"identity": "matching", "cli": "ok"}, {"identity": "wrong"}],
                ),
            ):
                self.assertEqual(w.doctor()["cli"], "ok")
                self.assertRaises(w.Unavailable, w.doctor)

    def test_environment_and_transport(self):
        with patch.dict(
            os.environ,
            {
                "ANTHROPIC_API_KEY": "unused",
                "CLAUDE_CODE_OAUTH_TOKEN": "unused",
                "CLAUDE_CODE_USE_BEDROCK": "1",
                "OTHER_SECRET": "unused",
            },
        ):
            self.assertTrue(
                set(w.environment()).isdisjoint(
                    {
                        "ANTHROPIC_API_KEY",
                        "CLAUDE_CODE_OAUTH_TOKEN",
                        "CLAUDE_CODE_USE_BEDROCK",
                        "OTHER_SECRET",
                    }
                )
            )
        ok = CompletedProcess(
            [],
            0,
            json.dumps({"is_error": False, "subtype": "success", "result": reply()[0]}).encode(),
            b"",
        )
        with patch.object(w, "invoke", return_value=ok) as cli:
            w.send({"goal": "task-specific"}, auth={"cli": "offline"})
            cmd, payload, _ = cli.call_args.args
            self.assertNotIn("task-specific", " ".join(cmd))
            self.assertIn(b"task-specific", payload)
            self.assertIn("--safe-mode", cmd)
            self.assertIn("--strict-mcp-config", cmd)
            self.assertEqual(cmd[cmd.index("--tools") + 1], "")
            self.assertNotIn("--dangerously-skip-permissions", cmd)

    def test_quota_distinction(self):
        self.assertIn(
            "Individual spend limit",
            w.error_kind(b'{"result":"hit your individual spend limit","id":"412429522"}'),
        )
        self.assertNotIn("quota", w.error_kind(b'{"result":"abc","id":"412429522"}'))
        self.assertRaises(w.Unavailable, w.failed, b"usage limit", 1)


if __name__ == "__main__":
    unittest.main()
