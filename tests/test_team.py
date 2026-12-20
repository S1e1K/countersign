"""Verify coordination gates and independence without calling a model."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import dispatch as d
import team


def assignment(owner, manager, name):
    return dict(owner=owner, reports_to=manager, minutes=5, files=[name])


def tree():
    return dict(
        lead="chief",
        solo=30,
        overhead=3,
        jobs={
            "editorial": assignment("editor", "chief", "summary.md"),
            "figures": assignment("designer", "chief", "diagram.txt"),
            "heading": assignment("author", "editor", "heading.txt"),
            "caption": assignment("writer", "editor", "caption.txt"),
        },
    )


class Teams(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.p = self.root / "volume"
        self.data = tree()

    def commit(self, *extra):
        path = self.root / "plan.json"
        d.save(path, self.data)
        with (
            patch.object(
                sys,
                "argv",
                [
                    "dispatch",
                    "--root",
                    str(self.root),
                    "plan",
                    "volume",
                    "--spec",
                    str(path),
                    "--commit",
                    *extra,
                ],
            ),
            patch.object(d, "emit") as log,
        ):
            d.main()
            return log.call_args.args[0]

    def test_one_worker_needs_an_independent_lead_deliverable(self):
        self.data["jobs"] = {"figures": self.data["jobs"]["figures"]}
        self.assertEqual(team.plan(self.data)["decision"], "solo")
        self.data["lead_work"] = {"minutes": 8, "files": ["review.md"]}
        result = self.commit()
        self.assertEqual(result["decision"], "team")
        self.assertEqual(
            result["estimated_minutes"], {"solo": 30, "parallel": 11, "aggregate": 16}
        )
        self.assertEqual(result["lead_outputs"], ["review.md"])
        self.assertEqual(result["first_wave"], ["figures"])
        self.data["lead_work"]["files"] = ["DIAGRAM.txt"]
        self.assertRaises(ValueError, team.plan, self.data)

    def test_history_can_veto_a_fast_estimate(self):
        path = self.root / "prior.jsonl"

        def history(cost):
            rows = [
                dict(
                    case=str(i),
                    arm=arm,
                    passed=True,
                    seconds=20 if arm == "solo" else 12,
                    tokens=300 if arm == "solo" else cost,
                    interruptions=0,
                    revisions=0,
                    handoff_bytes=None,
                )
                for i in range(3)
                for arm in ("solo", "countersign")
            ]
            path.write_bytes(b"".join(d.encode(row) + b"\n" for row in rows))

        history(320)
        result = self.commit("--history", str(path))
        self.assertFalse(result["committed"])
        self.assertIn("history: higher total tokens", result["reasons"])
        self.assertFalse((self.p / "team.json").exists())
        history(260)
        self.data["solo"] = 10
        self.assertFalse(self.commit("--history", str(path))["committed"])
        self.data["solo"] = 30
        self.assertTrue(self.commit("--history", str(path))["committed"])

    def test_critical_path_and_work(self):
        estimate = team.plan(self.data)
        self.assertEqual(
            estimate["estimated_minutes"], {"solo": 30, "parallel": 13, "aggregate": 23}
        )
        self.assertEqual(estimate["first_wave"], ["caption", "figures", "heading"])
        self.assertTrue(self.commit()["committed"])
        self.assertRaises(ValueError, self.commit)

    def test_faster_but_more_expensive_stays_solo(self):
        self.data["solo"] = 19
        result = self.commit()
        self.assertEqual(result["decision"], "solo")
        self.assertEqual(result["reasons"], ["more aggregate work than solo"])
        self.assertFalse(self.p.exists())

    def test_single_worker_and_serial_relay(self):
        jobs = self.data["jobs"]
        del jobs["editorial"], jobs["caption"], jobs["heading"]
        self.assertEqual(team.plan(self.data)["decision"], "solo")
        jobs["one"] = assignment("helper", "designer", "one.txt")
        self.assertRaises(ValueError, team.plan, self.data)

    def test_cycle_and_unknown_parent(self):
        for reviewer in ("nobody", "author", "editor"):
            self.data["jobs"]["editorial"]["reports_to"] = reviewer
            self.assertRaises(ValueError, team.plan, self.data)

    def test_no_two_writers_or_double_booking(self):
        for field, value in (
            ("files", ["SUMMARY.md"]),
            ("owner", "writer"),
            ("owner", "chief"),
            ("minutes", True),
        ):
            plan = tree()
            plan["jobs"]["figures"][field] = value
            self.assertRaises(ValueError, team.plan, plan)

    def create(self, key):
        directory = self.p / key
        spec = {
            "goal": "write",
            "criteria": ["matches"],
            "context": "",
            "outputs": dict.fromkeys(self.data["jobs"][key]["files"], {}),
        }
        return directory, d.create(directory, spec), spec

    def approve(self, key):
        folder, state, spec = self.create(key)
        packet = d.issue(folder, state, spec)
        d.receive(
            folder,
            state,
            spec,
            {"packet_id": packet["packet_id"], "files": dict.fromkeys(spec["outputs"], "draft")},
        )
        d.accept(
            folder,
            state,
            spec,
            {"review_id": d.review_id(state), "evidence": ["Review complete"]},
        )

    def test_direct_reports_and_merge_gate(self):
        self.commit()
        parent = self.create("editorial")
        self.assertRaises(ValueError, d.issue, *parent)
        self.approve("caption")
        self.assertRaises(ValueError, d.issue, *parent)
        self.approve("heading")
        self.assertTrue(d.board(self.p, "editor")["all_verified"])
        self.assertFalse(d.board(self.p)["all_verified"])
        self.assertEqual(
            {row["job"] for row in d.board(self.p)["direct_reports"]}, {"editorial", "figures"}
        )
        packet = d.issue(*parent)
        self.assertNotIn("draft", packet["request"].get("task", {}).values())
        d.receive(
            *parent, {"packet_id": packet["packet_id"], "files": {"summary.md": "Complete"}}
        )
        d.accept(*parent, {"review_id": d.review_id(parent[1]), "evidence": ["Summary checked"]})
        self.approve("figures")
        self.assertTrue(d.board(self.p)["all_verified"])
        (self.p / "caption" / "accepted" / "caption.txt").write_bytes(b"later edit")
        self.assertRaises(ValueError, d.board, self.p)
        self.assertRaises(ValueError, d.verify, *parent)
        note = self.root / "finish.txt"
        note.write_text("Integration checked", encoding="utf-8")
        with patch.object(
            sys,
            "argv",
            [
                "dispatch",
                "--root",
                str(self.root),
                "finish",
                "volume",
                "editorial",
                "--note",
                str(note),
            ],
        ):
            self.assertRaises(ValueError, d.main)
        self.assertEqual(d.load(parent[0])[0]["phase"], "accepted")

    def test_no_scope_drift(self):
        self.commit()
        self.assertRaises(
            ValueError,
            d.create,
            self.p / "caption",
            dict(goal="write", criteria=["review"], context="", outputs={"summary.md": {}}),
        )
        folder, _, _ = self.create("heading")
        (self.p / "team.json").unlink()
        self.assertRaises(ValueError, d.load, folder)


class Revisions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "work"
        self.spec = {
            "goal": "edit",
            "criteria": ["length"],
            "context": "",
            "outputs": {"one.txt": {}, "two.txt": {"min_chars": 5}},
        }
        self.s = d.create(self.path, self.spec)
        self.args = self.path, self.s, self.spec
        self.reply({"one.txt": "keep_this_local", "two.txt": "bad"})

    def reply(self, files):
        packet = d.issue(*self.args)
        d.receive(*self.args, {"packet_id": packet["packet_id"], "files": files})

    def test_fixed_output_stays_local_for_both_transports(self):
        self.assertRaises(ValueError, d.revise, self.path, self.s, "revise", ["one.txt"])
        d.revise(self.path, self.s, "lengthen", ["two.txt"])
        self.assertNotIn("keep_this_local", str(d.request(*self.args)))
        packet = d.issue(*self.args)
        self.assertNotIn("keep_this_local", str(packet))
        self.assertEqual(set(packet["output"]["files"]), {"two.txt"})
        self.reply({"two.txt": "fixed"})
        self.assertEqual(
            d.last_files(*self.args), {"one.txt": "keep_this_local", "two.txt": "fixed"}
        )
        self.assertEqual(self.s["phase"], "review")

    def test_unrequested_edit_disallowed(self):
        d.revise(self.path, self.s, "lengthen", ["two.txt"])
        self.reply({"two.txt": "fixed", "one.txt": "replace"})
        self.assertEqual(self.s["phase"], "failed")
        self.assertRaises(ValueError, d.accept, *self.args, {})

    def test_prior_file_change_blocks_recomposition(self):
        d.revise(self.path, self.s, "lengthen", ["two.txt"])
        d.issue(*self.args)
        (self.path / "attempt-01/draft/one.txt").write_bytes(b"change")
        self.assertRaises(ValueError, self.reply, {"two.txt": "fixed"})
        self.assertFalse((self.path / "accepted").exists())

    def test_no_retransmission_after_timeout_without_explicit_retry(self):
        d.revise(self.path, self.s, "lengthen", ["two.txt"])
        with (
            patch.object(d.worker, "doctor", return_value={}),
            patch.object(d.worker, "send", side_effect=d.worker.WorkerError("timeout")) as sender,
        ):
            self.assertRaises(d.worker.WorkerError, d.run, *self.args)
            self.assertRaises(ValueError, d.run, *self.args)
            self.assertEqual(sender.call_count, 1)


if __name__ == "__main__":
    unittest.main()
