"""A local comparison emits current content only with an explicit reader grant."""

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import cs


class SnapshotDiff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.previous, self.current, self.delivery = [
            Path(tmp.name).resolve() / v for v in ("before", "after", "approved")
        ]
        for d in (self.previous, self.current, self.delivery):
            d.mkdir()
        for d in (self.previous, self.current):
            for f in ("red.txt", "blue.txt", "rules.md"):
                (d / f).write_text("current " + f, encoding="utf8")
        for f in ("red.json", "blue.json"):
            (self.delivery / f).write_text("{}", encoding="utf8")
        self.args = [
            "diff",
            str(self.previous),
            str(self.current),
            "--delivery",
            str(self.delivery),
        ]

    def compare(self, *flags):
        row, code = cs.execute(cs.parser().parse_args(self.args + list(flags)))
        self.assertEqual(code, 0)
        return row

    def test_current_whole_context_only_for_the_changed_unit(self):
        (self.previous / "red.txt").write_bytes(b"superseded record")
        plain = self.compare("--independent")
        self.assertEqual(plain["revisit"], ["red.json"])
        self.assertNotIn("current", plain)
        view = self.compare("--read", "--independent")
        self.assertEqual(
            view["current"], {"red.txt": "current red.txt", "rules.md": "current rules.md"}
        )
        self.assertEqual(view["unchanged_candidates"], ["blue.json"])
        self.assertNotIn("superseded", str(view))
        self.assertEqual(self.compare()["revisit"], ["blue.json", "red.json"])

    def test_shared_change_and_missing_or_extra_file_reopen_all(self):
        self.assertEqual(self.compare("--independent", "--read")["current"], {})
        (self.current / "rules.md").write_bytes(b"updated policy")
        self.assertEqual(len(self.compare("--independent")["revisit"]), 2)
        (self.previous / "retired.txt").write_bytes(b"earlier version")
        (self.current / "added.txt").write_bytes(b"new source")
        result = self.compare("--independent")
        self.assertEqual(result["removed"], ["retired.txt"])
        self.assertEqual(result["added"], ["added.txt"])
        self.assertEqual(result["unchanged_candidates"], [])

    def test_approval_and_authority_are_never_guessed(self):
        (self.current / "blue.txt").write_bytes(b"revised terms")
        (self.delivery / "other.yaml").write_bytes(b"approval: true")
        self.assertIn("Ambiguous", self.compare("--independent")["reason"])
        self.args = self.args[:3]
        with self.assertRaisesRegex(ValueError, "approved"):
            self.compare("--independent")

    def test_reading_a_sensitive_revision_fails_before_release(self):
        (self.current / "blue.txt").write_bytes(b"password = internal-sample")
        self.assertEqual(self.compare("--independent")["changed"], ["blue.txt"])
        with self.assertRaisesRegex(ValueError, "credentials"):
            self.compare("--independent", "--read")
