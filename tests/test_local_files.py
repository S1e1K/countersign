"""File handoffs use the real journal, tickets, budgets, validations and stage."""

from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import cs
import local_files
import vault
from rules import encode


class LocalFiles(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve()
        self.records = self.root / "runs"
        self.inputs = self.root / "input"
        self.folder = self.root / "packets"
        self.inputs.mkdir()
        self.data = {"north": {"load": 16}, "west": {"load": 23}, "extra": "unrelated-text"}
        self.put()
        self.task = self.root / "request.txt"
        self.task.write_bytes(b"Write the quantity. Outputs: north.json, west.json")
        self.args = [
            "work",
            "--inputs",
            self.inputs,
            "--root",
            self.records,
            "--request",
            self.task,
            "--records",
            "source.json",
            "--workers",
            2,
            "--project",
            "orders",
            "--max-calls",
            6,
        ]

    def put(self):
        (self.inputs / "source.json").write_bytes(encode(self.data))

    def cmd(self, *args):
        a = cs.parser().parse_args(list(map(str, args)))
        with patch("clients.deliver", side_effect=AssertionError("not offline")):
            return cs.execute(a)

    def issue(self, *extra):
        self.result, code = self.cmd(*self.args, "--packets", self.folder, *extra)
        self.assertEqual(code, 0)
        self.d = Path(self.result["run"])
        self.actors = self.result["issued"]
        return self.result

    def reply(self, actor, folder=None, value=None):
        base = (folder or self.folder) / actor
        task = json.loads((base / "task.json").read_bytes())
        [job] = task["jobs"]
        [output] = job["outputs"]
        payload = {
            "ticket": task["ticket"],
            "files": {output: self.data[Path(output).stem] if value is None else value},
        }
        (base / "reply.json").write_bytes(encode(payload))
        return output

    def trusted_checker(self):
        skill = self.root / "checker"
        directory = skill / "scripts"
        directory.mkdir(parents=True)
        (directory / "check.py").write_bytes(
            b'print(\'{"errors":0,"warnings":0,"files":2,"external_refs":0,"retest_count":0,"passed":true,"groups":[]}\')\n'
        )
        return skill

    def test_wait_does_not_hold_a_run_lock_or_relay_status(self):
        self.issue()
        first, second = self.actors
        self.reply(first)

        def arrival(delay):
            self.assertGreater(delay, 0)
            # A separate call can acquire the real project and run locks during the wait.
            with vault.transaction(self.d, write=False) as (_, state):
                self.assertEqual(state["lanes"][second]["status"], "out")
            self.reply(second)

        with patch("local_files.sleep", side_effect=arrival) as delay:
            result, code = self.cmd("collect", self.d, self.folder, "--wait", "30")
        self.assertEqual(delay.call_count, 1)
        self.assertEqual(code, 0)
        self.assertFalse(result["timed_out"])
        self.assertEqual(result["phase"], "review")
        self.assertNotIn("load", str(result))

    def test_wait_on_partial_keeps_received_reply_and_stops_on_budget(self):
        self.issue()
        first, second = self.actors
        self.reply(first)
        with patch("local_files.monotonic", side_effect=[3, 5]):
            result, code = self.cmd("collect", self.d, self.folder, "--wait", "1")
        self.assertEqual(
            (code, result["timed_out"], result["received"], result["waiting"]),
            (1, True, [first], [second]),
        )
        self.reply(second)
        ready, code = self.cmd("collect", self.d, self.folder, "--wait", "4")
        self.assertEqual((code, ready["received"]), (0, [second]))

    def test_no_newly_issued_work_consumed_by_waiter(self):
        self.issue()
        with patch("local_files._wait", return_value={"lead": "previous"}):
            self.assertRaisesRegex(
                ValueError, "Tickets changed", self.cmd, "collect", self.d, self.folder, "--wait", 5
            )
        for actor in self.actors:
            self.reply(actor)
        row, code = self.cmd("collect", self.d, self.folder, "--wait", 5)
        self.assertEqual((code, row["received"]), (0, self.actors))

    def test_gate_arms_on_partial_and_blocks_until_tested(self):
        self.issue()
        checker = self.trusted_checker()
        first, second = self.actors
        self.reply(first)
        row, code = self.cmd("collect", self.d, self.folder, "--colophon", checker, "--strict")
        self.assertEqual((code, row["waiting"]), (1, [second]))
        self.reply(second)
        row, code = self.cmd("collect", self.d, self.folder)
        self.assertEqual((code, row["checks"]["site"]), (1, "due"))
        self.assertRaisesRegex(
            ValueError, "policy", self.cmd, "collect", self.d, self.folder, "--colophon", checker
        )
        ready, code = self.cmd("collect", self.d, self.folder, "--colophon", checker, "--strict")
        self.assertEqual((code, ready["site"]["status"], ready["phase"]), (0, "pass", "review"))

    def test_pairing_wait_and_check_never_accepts_for_the_lead(self):
        self.issue()
        checker = self.trusted_checker()
        for actor in self.actors:
            self.reply(actor)
        row, code = self.cmd("collect", self.d, self.folder, "--wait", 1, "--colophon", checker)
        self.assertEqual(code, 0)
        self.assertEqual(row["checks"], {"site": "pass"})
        self.assertEqual(row["phase"], "review")
        self.assertFalse(row["timed_out"])
        self.assertEqual(row["model_calls"], 0)
        with vault.transaction(self.d, write=False) as (_, s):
            self.assertFalse(s["accepted"])

    def test_unsafe_wait_or_untrusted_checker_never_consumes_replies(self):
        self.issue()
        (self.folder / "scripts").mkdir()
        (self.folder / "scripts/check.py").write_bytes(b"raise SystemExit(1)")
        for args in (
            ["--wait", 601],
            ["--wait", -1],
            ["--strict"],
            ["--base-path", "/app/"],
            ["--colophon", self.folder],
        ):
            self.assertRaises(ValueError, self.cmd, "collect", self.d, self.folder, *args)
        for actor in self.actors:
            self.reply(actor)
        row, code = self.cmd("collect", self.d, self.folder)
        self.assertEqual((code, row["received"]), (0, self.actors))

    def test_summary_keeps_pending_rejected_and_gate_evidence(self):
        self.issue()
        first, second = self.actors
        self.reply(first)
        checker = self.trusted_checker()
        row, code = self.cmd("collect", self.d, self.folder, "--summary", "--colophon", checker)
        self.assertEqual((code, row["waiting"]), (1, [second]))
        self.assertEqual(list(row["actors"]), [second])
        self.assertIsNone(row["usage"]["tokens"])
        (self.folder / second / "reply.json").write_bytes(b"not a reply")
        row, code = self.cmd("collect", self.d, self.folder, "--summary")
        self.assertEqual((code, row["rejected"]), (1, [second]))
        self.reply(second)
        ready, code = self.cmd("collect", self.d, self.folder, "--colophon", checker, "--summary")
        self.assertEqual((code, ready["site"]["status"], ready["phase"]), (0, "pass", "review"))
        self.assertNotIn("actors", ready)
        self.assertEqual(ready["checks"]["site"], "pass")
        self.assertTrue(Path(ready["stage"]).exists())
        self.assertEqual(Path(ready["run"]), self.d)
        full, code = self.cmd("collect", self.d, self.folder, "--colophon", checker)
        self.assertEqual(full["review"], ready["review"])
        self.assertLess(len(encode(ready)), len(encode(full)))
        self.assertEqual(ready["usage"]["unmetered"], 2)

    def test_two_commands_with_no_relay_or_network(self):
        preview, code = self.cmd(*self.args, "--preview", "--packets", self.folder)
        self.assertFalse(self.folder.exists() or self.records.exists())
        result = self.issue()
        self.assertEqual(preview["request_bytes"], result["usage"]["request_bytes"])
        self.assertEqual(result["footprint"], preview["footprint"])
        self.assertEqual(result["model_calls"], 0)
        self.assertEqual(len(self.actors), 2)
        self.assertNotIn("unrelated-text", str(result))
        self.assertNotIn("load", str(result))
        for actor in self.actors:
            output = self.reply(actor)
            task = (self.folder / actor / "task.json").read_bytes()
            self.assertNotIn(b"unrelated-text", task)
            self.assertEqual(len(json.loads(task)["sources"]), 1)
            self.assertIn(output.encode(), task)
        self.assertEqual(
            result["footprint"]["packet_bytes"],
            sum((self.folder / a / "task.json").stat().st_size for a in self.actors),
        )
        r, code = self.cmd("collect", self.d, self.folder)
        self.assertEqual((code, r["phase"], r["received"]), (0, "review", self.actors))
        self.assertNotIn("load", str(r))
        for key in ("north", "west"):
            self.assertEqual(
                json.loads((Path(r["stage"]) / (key + ".json")).read_bytes()), self.data[key]
            )
        accepted, code = self.cmd(
            "accept", self.d, "--at", r["review"], "--evidence", "Compared both orders"
        )
        self.assertEqual((code, accepted["phase"]), (0, "accepted"))
        other = self.root / "again"
        r, code = self.cmd(*self.args, "--packets", other, "--reuse", self.d)
        self.assertEqual((r["issued"], code), ([], 0))
        self.assertFalse(other.exists())

    def test_late_or_missing_keeps_finished_author(self):
        self.issue()
        a, b = self.actors
        self.reply(a)
        r, code = self.cmd("collect", self.d, self.folder)
        self.assertEqual((code, r["received"], r["waiting"]), (0, [a], [b]))
        self.reply(b)
        r, code = self.cmd("collect", self.d, self.folder)
        self.assertEqual((code, r["received"], r["phase"]), (0, [b], "review"))

    def test_invalid_reply_never_discards_good_work_or_echoes_private_text(self):
        self.issue()
        a, b = self.actors
        (self.folder / a / "reply.json").write_bytes(b"do-not-echo")
        self.reply(b)
        r, code = self.cmd("collect", self.d, self.folder)
        self.assertEqual((code, r["received"], r["rejected"]), (1, [b], [a]))
        self.assertNotIn("do-not-echo", str(r))
        self.reply(a)
        r, code = self.cmd("collect", self.d, self.folder)
        self.assertEqual((code, r["phase"], r["received"]), (0, "review", [a]))

    def test_stale_ticket_and_new_view_cannot_cross(self):
        row = self.issue()
        a, b = self.actors
        output = self.reply(a)
        self.reply(b)
        self.data[Path(output).stem]["load"] += 5
        self.put()
        r, code = self.cmd(
            "refresh", self.d, "--contract", row["contract"], "--sources", self.inputs
        )
        self.assertEqual(r["delta"]["revoked"], [a])
        next_dir = self.root / "next"
        made, _ = self.cmd("bundle", self.d, next_dir)
        self.assertEqual(made["issued"], [a])
        r, code = self.cmd("collect", self.d, self.folder)
        self.assertEqual((code, r["received"], r["rejected"]), (1, [b], [a]))
        self.reply(a, next_dir)
        r, code = self.cmd("collect", self.d, next_dir)
        self.assertEqual((code, r["phase"]), (0, "review"))

    def test_changes_after_issue_rejected_even_with_same_ticket(self):
        self.issue()
        a, b = self.actors
        self.reply(a)
        f = self.folder / a / "task.json"
        obj = json.loads(f.read_bytes())
        obj["goal"] = "Changed"
        f.write_bytes(encode(obj))
        r, code = self.cmd("collect", self.d, self.folder)
        self.assertEqual((code, r["rejected"], r["waiting"]), (1, [a], [b]))

    def test_retry_invalid_content_only_one_writer(self):
        self.issue()
        a, b = self.actors
        self.reply(a, value="")
        self.reply(b)
        r, code = self.cmd("collect", self.d, self.folder)
        self.assertEqual((code, r["actors"][a]["status"]), (1, "ready"))
        retry = self.root / "retry"
        out, _ = self.cmd("bundle", self.d, retry)
        self.assertEqual(out["issued"], [a])
        self.reply(a, retry)
        r, _ = self.cmd("collect", self.d, retry)
        self.assertEqual(r["phase"], "review")

    def test_no_stale_or_shared_folder_and_no_budget_bypass(self):
        for p in (self.inputs / "new", self.records, self.root):
            with self.assertRaises((OSError, ValueError)):
                self.cmd(*self.args, "--packets", p)
        for extra in (
            ["--client", "codex"],
            ["--max-calls", 1],
            ["--max-bytes", 300],
            ["--prefer", "both"],
        ):
            with self.assertRaises(ValueError):
                self.issue(*extra)
            self.assertFalse(self.folder.exists() or self.records.exists())
        self.folder.mkdir()
        with self.assertRaises(ValueError):
            self.issue()

    def test_byte_cap_can_cut_the_team_before_any_files_are_issued(self):
        row, code = self.cmd(
            *self.args, "--packets", self.folder, "--compare", "--max-extra-percent", 0
        )
        self.assertEqual((code, row["model_calls"], row["max_feasible_writers"]), (0, 0, 1))
        self.assertFalse(self.records.exists() or self.folder.exists())
        self.assertIn("overhead_cap", row["options"][1]["reasons"])
        issued = self.issue("--max-extra-percent", 0)
        self.assertEqual(issued["issued"], ["lead"])
        self.assertEqual(issued["usage"]["request_bytes"], row["options"][0]["request_bytes"])

    def test_compare_respects_envelope_and_never_calls_client(self):
        for client in ("codex", "codex-text", "claude"):
            row, code = self.cmd(*self.args, "--compare", "--client", client)
            self.assertEqual((code, row["max_feasible_writers"]), (0, 2))
            for item in row["options"]:
                p, _ = self.cmd(
                    *self.args, "--client", client, "--workers", item["writers"], "--preview"
                )
                self.assertEqual(item["request_bytes"], p["request_bytes"])
            self.assertFalse(self.records.exists())

    def test_unavailable_solo_is_not_an_invented_percentage(self):
        for value in self.data.values():
            if isinstance(value, dict):
                value["info"] = "X" * 39000
        self.put()
        row, code = self.cmd(*self.args, "--compare", "--max-extra-percent", 100)
        self.assertEqual(code, 1)
        self.assertEqual(row["options"][0]["reasons"], ["view_limit"])
        self.assertEqual(row["options"][1]["reasons"], ["unknown_solo"])
        self.assertIsNone(row["max_feasible_writers"])
        row, code = self.cmd(*self.args, "--compare")
        self.assertEqual((code, row["max_feasible_writers"]), (0, 2))

    def test_explicit_limit_and_missing_byte_room(self):
        row, code = self.cmd(*self.args, "--compare", "--max-calls", "1")
        self.assertEqual((code, row["max_feasible_writers"]), (0, 1))
        self.assertIn("call_cap", row["options"][1]["reasons"])
        row, code = self.cmd(*self.args, "--compare", "--max-bytes", "300")
        self.assertEqual(code, 1)
        self.assertTrue(all("byte_cap" in x["reasons"] for x in row["options"]))
        with self.assertRaises(ValueError):
            self.cmd(*self.args, "--max-extra-percent", "-1")

    def test_one_writer_reservation_does_not_consume_others(self):
        initial, _ = self.cmd("start", "--root", self.records, "--goal", "Prepare report")
        d = Path(initial["run"])
        with self.assertRaises(ValueError):
            local_files.bundle(d, self.folder, ["missing"])
        self.assertFalse(self.folder.exists())
        with vault.transaction(d, False) as (_, state):
            self.assertEqual(state["metrics"], [])
        result, _ = self.cmd("bundle", d, self.folder, "--writer", "lead")
        self.assertEqual(result["issued"], ["lead"])
        with self.assertRaises(ValueError):
            self.cmd("bundle", d, self.root / "second")


if __name__ == "__main__":
    unittest.main()
