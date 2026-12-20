"""Separate processes and disposable workspaces. No installed model is needed."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

COMMAND = Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts" / "dispatch.py"


class OfflineCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.store = self.path / "jobs"
        self.task = self.store / "project" / "copy"
        self.save(
            "task.json",
            dict(
                goal="check title",
                context="工作页",
                criteria=["complete title"],
                outputs={"title.txt": {"contains": ["验收"]}},
            ),
        )
        self.save("note.txt", "请在标题中交代用途。")

    def save(self, name, obj):
        text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)
        (self.path / name).write_text(text, encoding="utf8")

    def call(self, op, *args, exit_code=0):
        cmd = [sys.executable, "-B", str(COMMAND), "--root", str(self.store), op, "project"]
        if op != "list":
            cmd.append("copy")
        p = subprocess.run(
            [*cmd, *args], cwd=self.path, timeout=10, capture_output=True, encoding="utf8"
        )
        self.assertEqual(p.returncode, exit_code, p.stderr)
        if exit_code:
            return p.stderr
        return json.loads(p.stdout)

    def draft(self, ticket, value):
        self.save("reply.json", {"packet_id": ticket["packet_id"], "files": {"title.txt": value}})
        return self.call("receive", "--reply", "reply.json")

    def test_roundtrip_across_processes(self):
        self.call("create", "--spec", "task.json")
        first = self.call("issue")
        self.assertEqual(first, self.call("issue"))
        self.assertEqual(self.draft(first, "初稿")["phase"], "failed")
        self.call("revise", "--note", "note.txt")
        second = self.call("issue")
        self.assertIn("checks_failed", second["request"]["revision"])
        self.call("receive", "--reply", "reply.json", exit_code=1)
        self.assertEqual(self.call("status")["phase"], "waiting")
        data = self.draft(second, "验收\n交付")
        self.assertEqual(data["phase"], "review")
        delta = self.call("diff")
        self.assertEqual(delta["changes"], {"title.txt": {"deleted_lines": 1, "added_lines": 2}})
        self.assertNotIn("初稿", str(delta))
        self.save(
            "review.json",
            {"review_id": data["review_id"], "evidence": ["核对标题及副标题，包含指定词。"]},
        )
        self.call("accept", "--review", "review.json")
        self.call("verify")
        self.save("done.txt", "在独立预览中验证换行。")
        self.call("finish", "--note", "done.txt")
        self.assertEqual(self.call("list")[0]["phase"], "done")
        self.assertEqual((self.task / "accepted/title.txt").read_bytes(), "验收\n交付".encode())
        self.call("verify")
        (self.task / "accepted/title.txt").write_bytes(b"changed")
        self.call("verify", exit_code=1)

    def test_integrated_target_must_match_before_finish(self):
        self.call("create", "--spec", "task.json")
        data = self.draft(self.call("issue"), "验收")
        self.save(
            "review.json", {"review_id": data["review_id"], "evidence": ["检查了交付标题的内容"]}
        )
        self.call("accept", "--review", "review.json")
        target = self.path / "target"
        target.mkdir()
        (target / "other.txt").write_bytes(b"unrelated")
        self.save("target/title.txt", "验收过期")
        self.call("finish", "--note", "note.txt", "--against", str(target), exit_code=1)
        self.assertEqual(self.call("status")["phase"], "accepted")
        self.save("target/title.txt", "验收")
        self.call("verify", "--against", str(target))
        self.call("finish", "--note", "note.txt", "--against", str(target))
        self.assertEqual((target / "other.txt").read_bytes(), b"unrelated")

    def test_local_takeover_does_not_forge_acceptance(self):
        self.call("create", "--spec", "task.json")
        self.call("issue")
        self.call("takeover", "--note", "note.txt")
        self.call("finish", "--note", "note.txt")
        self.call("verify", exit_code=1)
        self.assertFalse((self.task / "accepted").exists())

    def test_dry_run_never_sends(self):
        self.call("create", "--spec", "task.json")
        self.call("run", exit_code=2)
        self.assertEqual(self.call("status")["phase"], "ready")
        self.assertFalse((self.task / "attempt-01").exists())

    def test_rejected_content_is_not_persisted(self):
        self.call("create", "--spec", "task.json")
        ticket = self.call("issue")
        result = self.draft(ticket, "person@example.invalid")
        self.assertEqual(result["phase"], "failed")
        for f in self.task.rglob("*"):
            if f.is_file():
                self.assertNotIn(b"person@example.invalid", f.read_bytes())

    def test_history_change_stops_diff(self):
        self.call("create", "--spec", "task.json")
        self.draft(self.call("issue"), "验收一")
        self.call("revise", "--note", "note.txt")
        self.draft(self.call("issue"), "验收二")
        (self.task / "attempt-01/draft/title.txt").write_bytes(b"old")
        self.call("diff", exit_code=1)


if __name__ == "__main__":
    unittest.main()
