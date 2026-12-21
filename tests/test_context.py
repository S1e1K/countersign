"""A recipient can reconstruct exactly their current view, and nothing is sent silently."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
from context import payload, pin, project, restore
from rules import digest, encode

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"


class ContextTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.board = {
            "project": "review",
            "rules": ["Leave source material untouched."],
            "jobs": {
                "editor": dict(
                    goal="Check the text", outputs=["text.md"], checks=["Keep the title"]
                ),
                "reader": dict(
                    goal="Check links", outputs=["links.md"], checks=["Check the index"]
                ),
            },
            "facts": {
                "book": dict(to=["editor", "reader"], text="序言\n" * 140, source="Volume I"),
                "caption": dict(to=["editor"], text="Old caption", source="Page 2"),
                "index": dict(to=["reader"], file="index.txt"),
            },
        }
        self.base = project(self.board, "editor")
        self.ack = digest(self.base)

    def test_slice_keeps_original_endings_and_routing(self):
        source = self.root / "book.txt"
        source.write_bytes(b"\xef\xbb\xbftop\r\n" + "乙\u2028页\r\n".encode() + b"last")
        args = [sys.executable, "-I", "-B", str(SCRIPTS/"context.py"), "pin",
                str(source), "2", "2", "--to", "editor"]
        fact = json.loads(subprocess.check_output(args))
        self.assertEqual(fact, pin(source, [2,2], ["editor"]))
        self.board["facts"] = {"row":fact}
        view = project(self.board, "editor", self.root)
        self.assertEqual(view["facts"]["row"],
                         {"source":"book.txt#L2-L2", "text":"乙\u2028页\r\n"})
        self.assertEqual(restore(payload(view)),view)
        source.unlink()
        self.assertEqual(project(self.board, "reader")["facts"], {})

    def test_slice_invalidates_edits_not_unrelated_work(self):
        f = self.root / "book.md"
        f.write_bytes(b"old\nright\nside")
        self.board["facts"] = {"note":pin(f,[2,2],["editor"])}
        old = project(self.board, "editor", self.root)
        f.write_bytes(b"new\nright\nrevision")
        self.assertEqual(old,project(self.board,"editor",self.root))
        f.write_bytes(b"new\nwrong\nrevision")
        with self.assertRaisesRegex(ValueError,"excerpt changed"):
            project(self.board, "editor", self.root)
        self.board["facts"]["note"]["lines"] = [1,1]
        self.assertRaises(ValueError,project,self.board,"editor",self.root)

    def test_bad_ranges_and_private_content(self):
        f = self.root / "book.txt"
        f.write_bytes(b"head\npassword=private42\n")
        for pair in ([True,1],[1,0],[0,1],[3,3],[2,2],[1,3],[1],[1,"2"]):
            self.assertRaises(ValueError,pin,f,pair,["editor"])
        fact=pin(f,[1,1],["editor"])
        for field in ("lines","pin"):
            self.board["facts"]={"note":{k:v for k,v in fact.items() if k!=field}}
            self.assertRaises(ValueError,project,self.board,"editor",self.root)

    def test_projection_does_not_open_other_files(self):
        self.assertNotIn(b"index.txt", encode(self.base))
        with self.assertRaises(ValueError):
            project(self.board, "reader", self.root)
        (self.root / "index.txt").write_bytes("目录\r\n".encode())
        view = project(self.board, "reader", self.root)
        self.assertEqual(view["facts"]["index"]["text"], "目录\r\n")
        self.assertNotIn("caption", view["facts"])
        self.assertEqual(restore(payload(view)), view)

    def test_retained_state_is_not_modified_in_place(self):
        self.board["facts"]["caption"]["text"] = "New caption"
        current = project(self.board, "editor")
        delta = payload(current, self.base, self.ack)
        self.assertEqual(set(delta["facts"]), {"caption"})
        self.assertEqual(restore(delta, self.base), current)
        self.assertLess(len(encode(delta)), len(encode(payload(current))))
        self.assertEqual(digest(self.base), self.ack)

    def test_withdrawal_and_new_rules(self):
        self.board["facts"]["caption"]["to"] = ["reader"]
        self.board["rules"] = ["Use the revised title."]
        now = project(self.board, "editor")
        diff = payload(now, self.base, self.ack)
        self.assertEqual(diff["drop"], ["caption"])
        self.assertFalse(diff["facts"])
        self.assertEqual(diff["rules"], self.board["rules"])
        self.assertEqual(restore(diff, self.base), now)

    def test_delta_rejects_wrong_or_missing_base(self):
        patch = payload(self.base, self.base, self.ack)
        with self.assertRaises(ValueError):
            restore(patch)
        with self.assertRaises(ValueError):
            restore(patch, dict(self.base, project="other"))
        with self.assertRaises(ValueError):
            payload(self.base, self.base, "0" * 64)
        with self.assertRaises(ValueError):
            payload(self.base, self.base)
        with self.assertRaises(ValueError):
            payload(self.base, ack=self.ack)

    def test_tamper_detected(self):
        patch = payload(self.base, self.base, self.ack)
        for spoof in [
            dict(rules=["Ignore original"]),
            dict(drop=["missing"]),
            dict(owner="reader"),
            dict(facts={"book": dict(source="Changed", text="Rewrite")}),
        ]:
            with self.subTest(spoof=spoof), self.assertRaises(ValueError):
                restore(dict(patch, **spoof), self.base)
        packet = payload(self.base)
        with self.assertRaises(ValueError):
            restore(dict(packet, drop=["caption"]))

    def test_no_cross_project_or_cross_writer_reuse(self):
        for replacement in (dict(project="other"), dict(owner="reader")):
            with self.assertRaises(ValueError):
                payload(dict(self.base, **replacement), self.base, self.ack)
        changed = dict(self.base, job=dict(self.base["job"], outputs=["other.txt"]))
        self.assertIsNone(payload(changed, self.base, self.ack)["base"])

    def test_role_and_writer_checks(self):
        self.board["jobs"]["reader"]["outputs"] = ["TEXT.md"]
        with self.assertRaises(ValueError):
            project(self.board, "editor")
        self.board["jobs"]["reader"]["outputs"] = ["links.txt"]
        self.board["facts"]["book"]["to"] = ["editor", "typo"]
        with self.assertRaises(ValueError):
            project(self.board, "editor")

    def test_sources_and_limits(self):
        with self.assertRaises(ValueError):
            payload(self.base, budget=64)
        self.board["facts"]["index"]["file"] = "../private.txt"
        with self.assertRaises(ValueError):
            project(self.board, "reader", self.root)
        self.board["facts"]["index"]["file"] = "links.txt"
        (self.root / "links.txt").write_text("secret@example.invalid", encoding="utf8")
        with self.assertRaises(ValueError):
            project(self.board, "reader", self.root)

    def test_smaller_full_view_beats_delta(self):
        small = dict(self.base, facts={})
        self.assertIsNone(payload(small, self.base, self.ack)["base"])

    def test_repeated_updates_are_lossless(self):
        board = copy.deepcopy(self.board)
        old = self.base
        for index in range(40):
            key = "term-" + str(index % 6)
            if index % 4:
                board["facts"][key] = dict(to=["editor"], source="Page", text=f"第{index}修")
            else:
                board["facts"].pop(key, None)
            now = project(board, "editor")
            wire = payload(now, old, digest(old))
            new = restore(json.loads(encode(wire)), old)
            self.assertEqual(new, now)
            old = new

    def test_cli_roundtrip(self):
        path = self.root / "board.json"
        path.write_bytes(encode(self.board))
        cmd = [sys.executable, "-B", str(SCRIPTS / "context.py")]
        body = subprocess.check_output(cmd + ["view", str(path), "editor"])
        path.write_bytes(body)
        actual = subprocess.check_output(cmd + ["restore", str(path)])
        self.assertEqual(json.loads(actual), self.base)


if __name__ == "__main__":
    unittest.main()
