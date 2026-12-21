"""Scope, stale work and cost checks exercise the same packets as the real transport."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import brief
import changes
import cs
import plan
import quick
import test_workflow
import vault
from rules import encode
from test_workflow import body, reply


def selection(path):
    return {"file": "table.json", "pointer": path}


class Records(unittest.TestCase):
    build = test_workflow.Workspace.build
    complete = test_workflow.Workspace.complete
    approve = test_workflow.Workspace.approve

    def setUp(self):
        test_workflow.Workspace.setUp(self)
        self.values = {
            "regions": {
                "stock": {"qty": 17, "zone": "floor"},
                "sales": {"qty": 17, "zone": "front"},
            },
            "revision": "jan",
            "hidden": {"password": "keep-private"},
        }
        self.table = self.data / "table.json"
        self.update()
        for job in self.raw["jobs"]:
            job["sources"] = [selection("/regions/" + job["id"])]

    def update(self):
        self.table.write_text(json.dumps(self.values), encoding="utf8")

    def refresh(self):
        return changes.replace_inputs(self.d, self.s, self.data, at=changes.revision(self.s))

    def parse(self, *args):
        return cs.parser().parse_args([str(x) for x in args])

    def test_permitted_only_in_state_and_packets(self):
        self.build()
        self.assertNotIn("keep-private", str(self.s))
        views = vault.issue(self.s, ["lead", "north"], "offline")
        self.assertNotIn("front", str(views["lead"]))
        self.assertNotIn("floor", str(views["north"]))
        self.assertEqual(
            views["lead"]["sources"], {"table.json#/regions/stock": '{"qty":17,"zone":"floor"}'}
        )
        for f in self.d.rglob("*.json"):
            self.assertNotIn(b"keep-private", f.read_bytes())

    def test_reorder_and_unrelated_edits_leave_both_live(self):
        self.build()
        issued = vault.issue(self.s, ["lead", "north"], "offline")
        self.values["extra"] = "later"
        self.table.write_text(json.dumps(self.values, sort_keys=True, indent=4), encoding="utf8")
        self.assertEqual(self.refresh()["changed"], [])
        for actor, name in [("north", "sales.json"), ("lead", "stock.json")]:
            vault.receive(self.d, self.s, actor, reply(issued[actor], {name: body()}))
        self.approve()

    def test_one_correction_revokes_only_affected_work(self):
        self.build()
        issued = vault.issue(self.s, ["lead", "north"], "offline")
        self.values["regions"]["stock"]["zone"] = "shelf"
        self.update()
        self.assertEqual(
            self.refresh(), {"changed": ["stock.json"], "retained": [], "revoked": ["lead"]}
        )
        with self.assertRaisesRegex(ValueError, "Stale|outstanding"):
            vault.receive(self.d, self.s, "lead", reply(issued["lead"], {"stock.json": body()}))
        vault.receive(self.d, self.s, "north", reply(issued["north"], {"sales.json": body()}))
        now = vault.issue(self.s, ["lead"], "offline")["lead"]
        self.assertIn("shelf", str(now))
        self.assertNotEqual(now["ticket"], issued["lead"]["ticket"])
        vault.receive(self.d, self.s, "lead", reply(now, {"stock.json": body()}))
        self.approve()

    def test_shared_edit_reopens_both_jobs(self):
        for job in self.raw["jobs"]:
            job["sources"].append(selection("/revision"))
        self.complete()
        self.values["revision"] = "feb"
        self.update()
        self.assertEqual(self.refresh()["changed"], ["sales.json", "stock.json"])

    def test_accepted_reuse_follows_keys(self):
        self.complete()
        self.approve()
        self.values["regions"]["sales"]["zone"] = "entrance"
        self.update()
        self.build(reuse=self.d)
        self.assertEqual(self.s["lanes"]["lead"]["reused"], ["stock.json"])
        self.assertEqual(self.s["lanes"]["north"]["todo"], ["sales.json"])

    def test_removed_selection_no_fallback_no_mutation(self):
        self.build()
        before = deepcopy(self.s)
        self.values["regions"].pop("sales")
        self.update()
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.refresh()
        self.assertEqual(self.s, before)

    def test_changing_pointer_even_to_identical_value_is_new_grant(self):
        self.build()
        self.values["copy"] = self.values["regions"]["sales"]
        self.update()
        self.raw["jobs"][1]["sources"] = [selection("/copy")]
        with self.assertRaisesRegex(ValueError, "access"):
            changes.replace_inputs(self.d, self.s, self.data, self.raw, changes.revision(self.s))

    def test_lossless_values_and_pointer_escapes(self):
        self.table.write_text(
            '{"a~b/c":{"编号":[0.10000000000000000011,1e99,-0,null,{},false,"甲"]}}',
            encoding="utf8",
        )
        name, result = brief.projection(selection("/a~0b~1c/编号"), self.data, {})
        self.assertEqual(name, "table.json#/a~0b~1c/编号")
        self.assertEqual(result, '[0.10000000000000000011,1e99,-0,null,{},false,"甲"]')

    def test_arrays_cannot_change_owner_by_insertion(self):
        self.values["rows"] = [1, 2, 3]
        self.update()
        with self.assertRaisesRegex(ValueError, "object keys"):
            brief.projection(selection("/rows/1"), self.data, {})

    def test_no_ambiguous_paths_or_loose_json(self):
        for path in ("", "x", "/", "/~2", "/regions//stock", None, 3, "/k\n", "/regions/absent"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                brief.projection(selection(path), self.data, {})
        for invalid in ('{"ok":true,"ok":false}', '{"ok":NaN}', '{"ok":5,}', '{"ok":"\\ud800"}'):
            self.table.write_text(invalid, encoding="utf8")
            with self.assertRaises(ValueError):
                brief.projection(selection("/ok"), self.data, {})
        for ref in (
            dict(selection("/qty"), lines=[1, 2]),
            dict(selection("/qty"), file="sales.txt"),
        ):
            with self.assertRaises(ValueError):
                brief.projection(ref, self.data, {})

    def test_scoped_secret_values_fail_quietly(self):
        self.values["bad"] = "password=keep-private"
        self.update()
        for path in ("/hidden", "/hidden/password", "/bad"):
            with self.assertRaises(ValueError) as error:
                brief.projection(selection(path), self.data, {})
            self.assertNotIn("keep-private", str(error.exception))

    def test_preview_matches_real_issue_and_no_files_or_calls(self):
        spec = self.root / "input.json"
        for job in self.raw["jobs"]:
            job["sources"].append(selection("/revision"))
        spec.write_bytes(encode(self.raw))
        root = self.root / "unused"
        args = self.parse(
            "start",
            "--brief",
            spec,
            "--sources",
            self.data,
            "--root",
            root,
            "--team",
            "north=sales",
            "--preview",
        )
        row, code = cs.execute(args)
        self.assertEqual((row["model_calls"], code), (0, 0))
        self.assertFalse(root.exists())
        self.assertNotIn("front", str(row))
        self.build()
        packets = vault.issue(self.s, ["lead", "north"], "offline")
        self.assertEqual(row["footprint"], plan.footprint(packets))
        self.assertEqual(row["footprint"]["repeated_source_bytes"], len(encode('"jan"')))
        self.assertEqual(
            row["footprint"]["packet_bytes"], sum(len(encode(p)) for p in packets.values())
        )

    def test_preview_single_source_shorthand(self):
        row, code = cs.execute(
            self.parse(
                "start",
                "--goal",
                "Read one field",
                "--sources",
                self.data,
                "--source",
                "table.json#/regions/sales",
                "--preview",
            )
        )
        self.assertEqual(row["grants"]["lead"]["inputs"], ["table.json#/regions/sales"])
        self.assertEqual(row["footprint"]["shared_selections"], 0)

    def test_quick_never_enumerates_or_broadcasts_when_record_bound(self):
        args = self.parse(
            "work",
            "--inputs",
            self.data,
            "--root",
            self.root / "runs",
            "--records",
            "table.json#/regions",
            "--workers",
            "2",
            "--shared",
            "stock.txt",
        )
        with patch.object(quick, "inputs", side_effect=AssertionError("listed input folder")):
            row, _ = quick.execute(args, "Outputs: stock.json, sales.json, stock.md")
        self.assertEqual(row["planned_calls"], 2)
        self.assertNotIn("unrelated.txt", str(row))
        self.assertNotIn("front", str(row))
        self.assertEqual(row["footprint"]["shared_selections"], 1)
        for item in row["grants"].values():
            stem = Path(item["outputs"][0]).stem
            self.assertEqual(set(item["inputs"]), {"stock.txt", "table.json#/regions/" + stem})

    def test_quick_missing_key_and_shared_table_rejected(self):
        args = self.parse(
            "work",
            "--inputs",
            self.data,
            "--root",
            self.root / "runs",
            "--records",
            "table.json#/regions",
            "--workers",
            "2",
        )
        with self.assertRaisesRegex(ValueError, "unavailable"):
            quick.execute(args, "Outputs: missing.json, sales.json")
        args.shared = ["table.json"]
        with self.assertRaisesRegex(ValueError, "separate"):
            quick.execute(args, "Outputs: stock.json, sales.json")

    def test_diff_one_record_never_replays_superseded_or_unselected_values(self):
        old = self.root / "old"
        old.mkdir()
        (old / "table.json").write_bytes(self.table.read_bytes())
        (old / "rules.md").write_bytes(b"shared")
        (self.data / "rules.md").write_bytes(b"shared")
        prior = self.root / "prior"
        prior.mkdir()
        for name in ("stock.json", "sales.json", "stock.md"):
            (prior / name).write_bytes(b"approved")
        args = self.parse(
            "diff",
            old,
            self.data,
            "--delivery",
            prior,
            "--records",
            "table.json#/regions",
            "--shared",
            "rules.md",
            "--read",
        )
        self.values["other"] = "not selected"
        self.update()
        result, _ = cs.execute(args)
        self.assertEqual((result["current"], result["revisit"]), ({}, []))
        self.values["regions"]["stock"]["zone"] = "loft"
        self.update()
        result, _ = cs.execute(args)
        self.assertEqual(result["revisit"], ["stock.json", "stock.md"])
        self.assertEqual(result["unchanged_candidates"], ["sales.json"])
        self.assertEqual(result["changed"], ["table.json#/regions/stock"])
        self.assertEqual(set(result["current"]), {"table.json#/regions/stock", "rules.md"})
        self.assertIn("loft", str(result))
        for term in ("keep-private", "front", "floor", "not selected"):
            self.assertNotIn(term, str(result))
        (self.data / "rules.md").write_bytes(b"revised")
        result, _ = cs.execute(args)
        self.assertTrue(result["shared_changed"])
        self.assertEqual(len(result["revisit"]), 3)
        self.assertIn("front", str(result["current"]))
        self.values["regions"].pop("stock")
        self.update()
        with self.assertRaisesRegex(ValueError, "unavailable"):
            cs.execute(args)

    def test_diff_record_declaration_protects_against_conflicting_scopes(self):
        args = self.parse("diff", self.data, self.data, "--records", "table.json")
        with self.assertRaises(ValueError):
            cs.execute(args)
        args.delivery = self.data
        args.independent = True
        with self.assertRaises(ValueError):
            cs.execute(args)

    def test_plan_duplicate_count_is_per_actor_never_per_job(self):
        for job in self.raw["jobs"]:
            job["sources"].append(selection("/revision"))
        self.build(None)
        row = plan.footprint(vault.issue(self.s, ["lead"], "offline"))
        self.assertEqual(row["by_writer"]["lead"]["selections"], 3)
        self.assertEqual(row["repeated_source_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
