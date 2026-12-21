"""All command entry points should work from an unrelated, untrusted directory."""

from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest


class Standalone(unittest.TestCase):
    def test_isolated_help_uses_installed_siblings(self):
        src = Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"
        with tempfile.TemporaryDirectory(prefix="test 空格 ") as d:
            for helper in ("rules", "brief", "worker", "context", "team", "experience"):
                (Path(d) / (helper + ".py")).write_bytes(b"raise SystemExit(92)")
            for name in (
                "account",
                "context",
                "cs",
                "dispatch",
                "gather",
                "review_gain",
                "route",
                "score",
            ):
                with self.subTest(script=name):
                    result = subprocess.run(
                        [sys.executable, "-I", "-B", "-X", "utf8", src / (name + ".py"), "--help"],
                        capture_output=True,
                        cwd=d,
                        timeout=15,
                        env={**os.environ, "PYTHONPATH": d},
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(b"usage:", result.stdout)
