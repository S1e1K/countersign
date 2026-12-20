"""Library projections are scoped evidence, never source for an edit."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/countersign/scripts"))
import brief
import changes
import library_view
import plan
import test_workflow
import vault
from test_workflow import reply, body

SOURCE = '''"""Binding rules."""
# discarded formatting comment
LIMIT = 32

def enough(n):
    """Keep the boundary."""
    return n <= LIMIT

def main():
    print("command line output")

if __name__ == "__main__":
    main()
'''


class Views(unittest.TestCase):
    build = test_workflow.Workspace.build

    def setUp(self):
        test_workflow.Workspace.setUp(self)
        self.path = self.data / "logic.py"
        self.path.write_text(SOURCE, encoding="utf8")
        self.raw["jobs"][0]["sources"] = [{"file": "logic.py", "view": "python-library"}]

    def test_preserves_policy_and_docstrings_without_running_or_sending_cli(self):
        self.build()
        view = plan.packet(self.s, "lead")
        self.assertEqual(set(view["sources"]), {"logic.py#library"})
        data = view["sources"]["logic.py#library"]
        for k in ("LIMIT = 32", "Binding rules.", "Keep the boundary.", "n <= LIMIT", "logic.py"):
            self.assertIn(k, data)
        for k in ("command line output", "main()", "discarded formatting comment"):
            self.assertNotIn(k, data)
        self.assertIn("raise", library_view.project("raise AssertionError('never run')", "a.py"))

    def test_retains_shared_main_and_ambiguous_guards(self):
        for extra in ("alias=main", "def use(): return main()", "__all__=['main']"):
            self.assertIn(
                "command line output", library_view.project(SOURCE + "\n" + extra, "a.py")
            )
        alternate = SOURCE + "else:\n    value = 2\n"
        self.assertIn("value = 2", library_view.project(alternate, "a.py"))
        self.assertIn(
            "def main",
            library_view.project(SOURCE.replace("def main():", "@register\ndef main():"), "a.py"),
        )

    def test_cli_only_edits_preserve_approval_but_policy_changes_reopen(self):
        self.complete()
        self.path.write_text(SOURCE.replace("command line output", "revised UI"), encoding="utf8")
        res = changes.replace_inputs(self.d, self.s, self.data, at=changes.revision(self.s))
        self.assertEqual(res["changed"], [])
        self.assertTrue(self.s["stage"])
        self.path.write_text(SOURCE.replace("32", "24"), encoding="utf8")
        res = changes.replace_inputs(self.d, self.s, self.data, at=changes.revision(self.s))
        self.assertEqual(res["changed"], ["stock.json"])
        self.assertEqual(res["retained"], ["sales.json"])
        self.assertIsNone(self.s["stage"])
        view = vault.issue(self.s, ["lead"], "manual")["lead"]
        self.assertIn("LIMIT = 24", view["sources"]["logic.py#library"])
        vault.receive(self.d, self.s, "lead", reply(view, {"stock.json": body()}))

    def test_no_expansion_to_full_source_or_mixing_with_lines_or_edits(self):
        self.build()
        self.raw["jobs"][0]["sources"] = ["logic.py"]
        with self.assertRaises(ValueError):
            changes.replace_inputs(self.d, self.s, self.data, self.raw, changes.revision(self.s))
        for ref in (
            {"file": "logic.py", "view": "python-library", "lines": [1, 4]},
            {"file": "logic.py", "view": "all"},
            {"file": "stock.txt", "view": "python-library"},
        ):
            with self.assertRaises(ValueError):
                brief.projection(ref, self.data, {})
        with self.assertRaises(ValueError):
            brief.prepare(
                {
                    "project": "check",
                    "goal": "edit",
                    "jobs": [
                        {
                            "id": "edit",
                            "goal": "update",
                            "outputs": ["logic.py"],
                            "sources": [{"file": "logic.py", "view": "python-library"}],
                            "patch": {"logic.py": "logic.py"},
                        }
                    ],
                },
                self.data,
            )

    def test_bad_input_does_not_fall_back_to_sending_the_original(self):
        for code in (
            "if :",
            "__name__='__main__'\n" + SOURCE,
            "if __name__=='__main__':\n    pass",
        ):
            with self.assertRaises(ValueError):
                library_view.project(code, "a.py")

    complete = test_workflow.Workspace.complete


if __name__ == "__main__":
    unittest.main()
