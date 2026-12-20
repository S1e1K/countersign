"""Check local assembly without a provider, a network call or execution of staged files."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
from context import project
from gather import gather
from rules import clean, digest, encode


class Gather(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.board = self.root / "board.json"
        self.out = self.root / "candidate"
        self.inbox = self.root / "returns"
        self.inbox.mkdir()
        self.text = self.root / "contract.txt"
        self.text.write_text("Initial", encoding="utf8")
        self.data = {
            "project": "check",
            "rules": ["Preserve existing inputs."],
            "jobs": {
                "lead": dict(
                    goal="Prepare review", outputs=["report.md"], checks=["Use the title"]
                ),
                "owner": dict(goal="Fix module", outputs=["work.py"], checks=["Keep interfaces"]),
            },
            "facts": {"detail": dict(to=["owner"], file="contract.txt")},
        }
        self.board.write_bytes(encode(self.data))
        self.send("lead", {"report.md": "已核对\n"})
        self.send("owner", {"work.py": "raise RuntimeError('never execute')\n"})

    def send(self, owner, files):
        state = digest(project(self.data, owner, self.root))
        (self.inbox / (owner + ".json")).write_bytes(encode(dict(id=state, files=files)))

    def check(self):
        return gather(self.board, self.root, self.inbox, self.out)

    def test_staging_only_writes_requested_files_to_a_new_directory(self):
        result = self.check()
        self.assertTrue(result["staged"])
        self.assertEqual(result["file_count"], 2)
        self.assertEqual((self.out / "report.md").read_bytes(), "已核对\n".encode())
        self.assertNotIn("never execute", json.dumps(result))
        with self.assertRaises(ValueError):
            self.check()

    def test_reverse_delivery_order_does_not_change_ownership(self):
        # The dependent output is registered first. Validate by name and assignment.
        self.inbox = self.root / "reverse"
        self.inbox.mkdir()
        self.data["jobs"] = dict(reversed(list(self.data["jobs"].items())))
        self.board.write_bytes(encode(self.data))
        self.send("owner", {"work.py": "value = 7\n"})
        self.send("lead", {"report.md": "已核对\n"})
        result = self.check()
        self.assertTrue(result["staged"])
        self.assertEqual(set(result["receipts"]), {"owner", "lead"})
        self.assertEqual((self.out / "work.py").read_bytes(), b"value = 7\n")

    def test_touched_source_only_invalidates_affected_assignment(self):
        self.text.write_text("New rule", encoding="utf8")
        report = self.check()
        self.assertEqual(set(report["repair"]), {"owner"})
        self.assertIn("lead", report["receipts"])
        self.assertFalse(self.out.exists())
        self.send("owner", {"work.py": "pass"})
        self.assertTrue(self.check()["staged"])

    def test_batch_of_findings_writes_nothing(self):
        self.send("owner", {"work.py": "if:"})
        self.send("lead", {"report.md": " "})
        report = self.check()
        self.assertEqual(set(report["repair"]), {"lead", "owner"})
        self.assertEqual(report["file_count"], 0)
        self.assertFalse(self.out.exists())

    def test_missing_and_out_of_scope(self):
        (self.inbox / "owner.json").unlink()
        self.send("lead", {"work.py": "pass"})
        self.assertEqual(set(self.check()["repair"]), {"lead", "owner"})
        self.assertFalse(self.out.exists())
        (self.inbox / "other.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            self.check()

    def test_reserved_documentation_domains_only(self):
        for tld in ("org", "net", "com"):
            self.assertTrue(clean("mail" + "@example." + tld))
        for host in (
            "example.invalid",
            "domain.invalid",
            "sub.example.org",
            "example.net.other",
            "example.com-x.org",
        ):
            with self.assertRaises(ValueError):
                clean("mail@" + host)

    def test_projection_is_a_snapshot(self):
        state = project(self.data, "owner", self.root)
        before = digest(state)
        self.data["rules"].append("Changed")
        self.data["jobs"]["owner"]["checks"].append("Updated")
        self.assertEqual(digest(state), before)

    def test_command_checks_without_staging(self):
        script = (
            Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts" / "gather.py"
        )
        result = subprocess.check_output(
            [
                sys.executable,
                "-B",
                str(script),
                str(self.board),
                str(self.inbox),
                "--sources",
                str(self.root),
            ]
        )
        report = json.loads(result)
        self.assertFalse(report["staged"])
        self.assertTrue(report["ready_for_review"])
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
