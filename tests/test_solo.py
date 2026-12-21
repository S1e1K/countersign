from pathlib import Path
import sys
import tempfile
import subprocess
import unittest


class EntryTest(unittest.TestCase):
    def test_only_expected_entry(self):
        root = Path(__file__).resolve().parents[1] / "skills/countersign"
        with tempfile.TemporaryDirectory() as d:
            script = root / "scripts/solo.py"
            cmd = [sys.executable, "-I", "-B", str(script), "--catchword", d]
            for name, rc in (("other", 2), ("catchword", 0)):
                (Path(d) / "SKILL.md").write_text(f"---\nname: {name}\n---\nBody\n", "utf8")
                test = subprocess.run(cmd, capture_output=True, cwd=d)
                self.assertEqual(test.returncode, rc, test.stderr)
                if rc == 0:
                    self.assertIn((root / "SKILL.md").read_text("utf8"), test.stdout.decode().replace("\r\n", "\n"))
                    self.assertEqual(test.stdout.count(b"Body"), 1)
