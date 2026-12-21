"""Exercise the direct front door without real accounts, browser automation or model calls."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import changes
import clients
import cs
import quick
import vault
from test_workflow import reply


class Direct(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.inputs = self.root / "in"
        self.inputs.mkdir()
        for name in ("east", "west"):
            (self.inputs / (name + ".txt")).write_bytes(name.encode())
        (self.inputs / "notice.txt").write_bytes(b"common v1")
        self.request = "Outputs: east.json, west.json\nSummarize the two records."
        self.args = [
            "work",
            "--root",
            str(self.root / "records"),
            "--inputs",
            str(self.inputs),
            "--workers",
            "2",
            "--shared",
            "notice.txt",
            "--same",
            "/number",
        ]

    def run_with(self, *more):
        return quick.execute(cs.parser().parse_args(self.args + list(more)), self.request)

    def model(self, packet, *args):
        self.views.append(packet)
        values = {f: {"number": 1} for job in packet["jobs"] for f in job["outputs"]}
        return reply(packet, values), {
            "tokens": 120,
            "counts": {"input_tokens": 105, "output_tokens": 15},
        }

    def approve(self, row):
        with vault.transaction(row["run"]) as (d, s):
            vault.accept(d, s, row["review"], "Matches both source totals.")

    def deliver(self, dest, *flags):
        self.views = []
        with (
            patch.object(clients, "login", return_value={}) as login,
            patch.object(clients, "perform", self.model),
        ):
            row, code = self.run_with("--client", "codex", "--dest", str(self.root / dest), *flags)
        self.assertEqual(code, 0, row)
        self.assertEqual(row["phase"], "review")
        self.assertEqual(row["usage"]["calls"], len(self.views))
        self.assertEqual(login.call_count, int(bool(self.views)))
        return row

    def test_budget_declines_before_delivery_and_preserves_the_work(self):
        import json
        path = self.root / "cost.json"
        path.write_text(json.dumps({"solo_tokens": 100, "inputs": {"2": [[35, 30], [30]]}}))
        flags = ["--turn-budget", str(path)]
        report, code = self.run_with(*flags, "--compare")
        self.assertEqual(code, 0)
        self.assertEqual(report["max_feasible_writers"], 1)
        self.assertEqual(report["options"][1]["reasons"], ["turn_cost"])
        self.assertEqual(report["options"][1]["turn_budget"]["turns"], 3)
        row = self.deliver("budget", *flags)
        self.assertEqual(row["usage"]["calls"], 1)
        self.assertEqual(row["route"], "direct:solo")
        self.assertEqual(set(next(iter(row["grants"].values()))["outputs"]),
                         {"east.json", "west.json"})
        self.approve(row)
        again, code = self.run_with(*flags, "--reuse", "latest")
        self.assertEqual((code, again["planned_calls"]), (0, 0))

    def test_budget_is_a_veto_only(self):
        import json
        path = self.root / "cost.json"
        flags = ["--turn-budget", str(path)]
        for data, count in [({}, 1), ({"2": [[35, 25], [30]]}, 2),
                            ({"2": [[35, 29], [30]]}, 1)]:
            path.write_text(json.dumps({"solo_tokens": 100, "inputs": data}))
            row, _ = self.run_with(*flags)
            self.assertEqual(row["planned_calls"], count)
        path.write_text(json.dumps({"solo_tokens": 100, "inputs": {"2": [[1], [1]]}}))
        row, _ = self.run_with(*flags, "--prefer", "tokens")
        self.assertEqual(row["planned_calls"], 1)
        for malformed in ({"2": [[True], [1]]}, {"2": [[1]]}, {"2": [[], [1]]}):
            self.assertRaises(ValueError, quick.replay_budget,
                              {"solo_tokens": 100, "inputs": malformed})

    def test_offline_preview_no_files_or_client(self):
        with patch.object(clients, "login") as login:
            row, code = self.run_with()
            login.assert_not_called()
        self.assertEqual(code, 0)
        self.assertFalse((self.root / "records").exists())
        self.assertEqual(row["model_calls"], 0)
        self.assertEqual(row["planned_calls"], 2)
        for grant in row["grants"].values():
            source = grant["outputs"][0].split(".")[0] + ".txt"
            self.assertEqual(set(grant["inputs"]), {"notice.txt", source})

    def test_partial_change_global_change_and_repeat(self):
        first = self.deliver("initial")
        self.assertEqual(len(self.views), 2)
        self.assertEqual(first["usage"]["tokens"], 240)
        self.assertEqual(first["checks"], {"join:same-0-0": "pass"})
        with self.assertRaisesRegex(ValueError, "accepted"):
            self.run_with("--reuse", first["run"])
        self.approve(first)
        again = self.deliver("again", "--reuse", "latest")
        self.assertEqual(again["route"], "direct:reuse")
        with vault.transaction(again["run"], False) as (d, s):
            self.assertEqual(vault.status(d, s)["route"], "direct:reuse")
        self.assertEqual(
            vault.resume(self.root / "records", again["project"])["route"], "direct:reuse"
        )
        self.assertFalse(self.views)
        (self.inputs / "east.txt").write_bytes(b"eastern revision")
        preview, _ = self.run_with("--reuse", "latest")
        self.assertEqual(preview["retained"], ["west.json"])
        self.assertEqual(preview["planned_calls"], 1)
        changed = self.deliver("partial", "--reuse", "latest")
        self.assertEqual(changed["grants"], preview["grants"])
        self.assertEqual(changed["route"], "direct:solo")
        self.assertEqual(len(self.views), 1)
        self.assertNotIn("west.txt", self.views[0]["sources"])
        self.approve(changed)
        (self.inputs / "notice.txt").write_bytes(b"common v2")
        updated = self.deliver("global", "--reuse", "latest")
        self.assertEqual(len(self.views), 2)
        self.assertEqual(updated["route"], "direct:parallel")

    def test_no_blind_outbound_call_on_bad_filename_or_path(self):
        with patch.object(clients, "login") as login:
            for args in (
                ["--dest", str(self.root)],
                ["--dest", str(self.inputs / "new")],
                ["--out", "../leak.txt"],
                ["--out", "x.json,X.json"],
                ["--out", "aux.txt"],
                ["--same", "missing"],
                ["--same", "/bad~3path"],
                ["--shared", "absent.md"],
            ):
                with self.subTest(args=args), self.assertRaises(ValueError):
                    self.run_with("--client", "codex", *args)
            login.assert_not_called()

    def test_scope_confusion_and_hidden_input_block_send(self):
        with patch.object(clients, "login") as login:
            self.request = "Read east.txt and west.txt. Do what seems right."
            with self.assertRaisesRegex(ValueError, "exact filenames"):
                self.run_with("--client", "codex")
            self.request = "Outputs: result.txt\nOutputs: code.py"
            with self.assertRaisesRegex(ValueError, "exact filenames"):
                self.run_with("--client", "codex")
            self.request = "Outputs: east.json. Outputs: west.json."
            with self.assertRaisesRegex(ValueError, "exact filenames"):
                self.run_with("--client", "codex")
            self.request = "交付文件：east.json、west.json。"
            (self.inputs / ".env").write_bytes(b"secret")
            with self.assertRaisesRegex(ValueError, "flat"):
                self.run_with("--client", "codex")
            login.assert_not_called()

    def test_same_name_edits_paired_with_no_blanket_rewrite(self):
        (self.inputs / "style.css").write_bytes(b"body {}\r\n")
        (self.inputs / "home.html").write_bytes(b"<p>short</p>\r\n")
        self.request = "Outputs: east.json, west.json, home.html and style.css"

        def edit(packet, *args):
            self.views.append(packet)
            values = {}
            for job in packet["jobs"]:
                for name in job["outputs"]:
                    values[name] = (
                        []
                        if name == "style.css"
                        else [["short", "long"]]
                        if name == "home.html"
                        else {"number": 1}
                    )
            return reply(packet, values), {"tokens": 4}

        self.model = edit
        row = self.deliver("fresh", "--workers", "4")
        out = Path(row["review_copy"])
        self.assertEqual((out / "home.html").read_bytes(), b"<p>long</p>\r\n")
        self.assertEqual((out / "style.css").read_bytes(), b"body {}\r\n")
        self.assertEqual((self.inputs / "home.html").read_bytes(), b"<p>short</p>\r\n")
        self.assertEqual(
            sum("home.html" in p["sources"] and "style.css" in p["sources"] for p in self.views), 1
        )

    def test_aggregate_is_recomputed_when_any_input_changes(self):
        self.request = "Outputs: east.json, west.json, combined.json\nCombine the counts."
        row = self.deliver("first")
        self.assertEqual(len(self.views), 1)
        self.assertEqual(set(self.views[0]["sources"]), {"east.txt", "west.txt", "notice.txt"})
        self.approve(row)
        (self.inputs / "east.txt").write_bytes(b"new count")
        next_step, _ = self.run_with("--reuse", "latest")
        self.assertEqual(next_step["retained"], [])
        self.assertIn("combined.json", next_step["grants"]["lead"]["outputs"])

    def test_retained_files_never_crowd_out_pending_units(self):
        self.request = "Outputs: east.json, west.json, archive.json"
        (self.inputs / "archive.txt").write_bytes(b"heavy" * 1500)
        self.approve(self.deliver("first", "--workers", "3"))
        for k in ("east", "west"):
            (self.inputs / (k + ".txt")).write_bytes(b"new count")
        row, _ = self.run_with("--workers", "2", "--reuse", "latest")
        self.assertEqual(row["planned_calls"], 2)
        self.assertEqual(row["retained"], ["archive.json"])
        self.assertNotIn("archive.txt", str(row["grants"]))

    def test_unmapped_evidence_yields_one_writer(self):
        (self.inputs / "orphan.txt").write_bytes(b"unassigned")
        row, _ = self.run_with()
        self.assertEqual(row["planned_calls"], 1)
        self.assertIn("orphan.txt", row["grants"]["lead"]["inputs"])

    def test_integrity_failure_blocks_copy_without_retry(self):
        def conflict(packet, *args):
            name = packet["jobs"][0]["outputs"][0]
            return reply(packet, {name: {"number": name}}), {"tokens": 9}

        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", conflict),
        ):
            row, code = self.run_with("--client", "codex", "--dest", str(self.root / "failed"))
        self.assertEqual(code, 1)
        self.assertFalse((self.root / "failed").exists())
        self.assertEqual(row["usage"]["calls"], 2)
        self.assertEqual(row["checks"], {"join:same-0-0": "fail"})

    def test_new_directory_occupied_after_approval_is_never_replaced(self):
        out = self.root / "busy"

        def concurrent(packet, *args):
            out.mkdir(exist_ok=True)
            return reply(packet, {"east.json": {"number": 1}, "west.json": {"number": 1}}), {
                "tokens": 17
            }

        with (
            patch.object(clients, "login", return_value={}),
            patch.object(clients, "perform", concurrent),
        ):
            row, code = self.run_with("--client", "codex", "--workers", "1", "--dest", str(out))
        self.assertEqual(code, 2)
        self.assertEqual(list(out.iterdir()), [])
        self.assertTrue(Path(row["stage"]).is_dir())

    def test_lifetime_cap_is_checked_before_login(self):
        with patch.object(clients, "login") as login:
            with self.assertRaisesRegex(ValueError, "Call cap"):
                self.run_with("--max-calls", "1")
            result, code = self.run_with("--client", "codex", "--max-calls", "1")
            self.assertEqual(code, 2)
            self.assertIn("Call cap", result["error"])
            login.assert_not_called()
        row = self.deliver("out", "--max-calls", "3")
        with vault.transaction(row["run"], False) as (_, s):
            self.assertEqual(s["limits"]["calls"], 3)
            self.assertEqual(len(s["metrics"]), 2)

    def test_new_acceptance_does_not_retarget_an_inflight_reuse(self):
        self.approve(self.deliver("old"))
        (self.inputs / "west.txt").write_bytes(b"updated")
        different = self.deliver("different")
        (self.inputs / "west.txt").write_bytes(b"west")
        reusable = vault.reusable
        observed = []

        def swap(*args):
            prior = reusable(*args)
            observed.append(prior[0])
            if len(observed) == 1:
                self.approve(different)
            return prior

        with patch.object(vault, "reusable", swap):
            row = self.deliver("pinned", "--reuse", "latest")
        self.assertEqual(row["usage"]["calls"], 0)
        self.assertFalse(self.views)

    def test_update_before_login_cannot_expand_what_gets_sent(self):
        original = clients.deliver

        def update(d, *args, **kw):
            with vault.transaction(d) as (directory, s):
                (self.inputs / "west.txt").write_bytes(b"replacement")
                changes.replace_inputs(directory, s, self.inputs, at=changes.revision(s))
            return original(d, *args, **kw)

        with patch.object(clients, "deliver", update), patch.object(clients, "login") as login:
            row, code = self.run_with("--client", "codex")
            self.assertEqual(code, 2)
            self.assertIn("changed before dispatch", row["error"])
            login.assert_not_called()
        self.assertFalse((Path(row["run"]) / "lead" / "outcome.json").exists())

    def test_accepted_markdown_bom_is_preserved_but_removal_invalidates_receipt(self):
        self.request = "Outputs: east.md, west.md"
        self.args = self.args[:-2]

        def annotate(packet, *args):
            self.views.append(packet)
            values = {f: "\ufeffcafé" for j in packet["jobs"] for f in j["outputs"]}
            return reply(packet, values), {"tokens": 17}

        self.model = annotate
        initial = self.deliver("marked")
        self.assertEqual(
            (self.root / "marked" / "east.md").read_bytes(), "café".encode("utf-8-sig")
        )
        self.approve(initial)
        self.assertEqual(self.deliver("copy", "--reuse", "latest")["usage"]["calls"], 0)
        (Path(initial["stage"]) / "east.md").write_bytes("café".encode("utf8"))
        with self.assertRaisesRegex(ValueError, "Stage changed"):
            self.run_with("--reuse", "latest")

    def test_portable_output_syntax(self):
        for line in (
            "输出：east.json 和 west.json",
            "Deliverables: east.json, west.json.",
            "I need exactly east.json and west.json.",
            "交付文件：east.json、西.txt。",
        ):
            if "西" in line:
                self.assertRaises(ValueError, quick.names, line, None)
            else:
                self.assertEqual(quick.names(line, None), ["east.json", "west.json"])
        for sep in ("; ", "\n  ", ". ", "；", "。"):
            with self.assertRaisesRegex(ValueError, "exact filenames"):
                quick.names("Outputs: east.json" + sep + "Outputs: west.json", None)
        self.assertEqual(
            quick.names("use the earlier plan", ["one.md,two.md"]), ["one.md", "two.md"]
        )
