"""Exhaustive, independent verification of the packet assignment objective."""

from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import allocation
import brief
import cs
import envelopes
import plan
import quick
from rules import encode


def objective(scope, groups, client=None, kept=None):
    s = plan.initialize(
        "verify",
        scope,
        groups,
        "example",
        retained=kept,
        limits={"bytes": 2_000_000, "calls": 4, "tokens": None},
    )
    _, packets = quick.pending(s)
    costs = [
        len(encode(p)) + envelopes.size(p, client) + envelopes.role_bytes(client) for p in packets
    ]
    return sum(costs), max(costs)


def assignments(keys, actors):
    for owners in product(actors, repeat=len(keys)):
        if set(owners) == set(actors):
            yield {a: [k for k, w in zip(keys, owners) if w == a] for a in actors}


class Assignments(unittest.TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = Path(t.name).resolve()
        self.src = self.home / "src"
        self.src.mkdir()
        self.store = self.home / "store"
        self.out = self.home / "order.json"

    def cmd(self, *args):
        with patch("clients.deliver", side_effect=AssertionError("not offline")):
            return cs.execute(
                cs.parser().parse_args([str(x) for x in [args[0], "--root", self.store, *args[1:]]])
            )

    def order(self, inputs, ext="txt", independent=False):
        rows = [
            dict(id=k, outputs=[k + "." + ext], goal="Only assigned facts", sources=s)
            for k, s in inputs.items()
        ]
        request = dict(project="example", goal="Check the figures.", jobs=rows)
        if independent:
            request["expect"] = [
                {
                    "id": "units",
                    "from": "aa",
                    "target": ["bb.json", "/qty"],
                    "question": "What is the quantity?",
                }
            ]
        self.out.write_bytes(encode(request))
        return brief.prepare(request, self.src)

    def layout(self, *args):
        row, code = self.cmd("layout", "--sources", self.src, "--brief", self.out, *args)
        self.assertFalse(self.store.exists())
        self.assertEqual(row["model_calls"], 0)
        self.assertEqual(code, int(not row["feasible"]))
        return row

    def test_greedy_would_reject_a_permitted_split(self):
        # Largest-first packs 17 vs 13 units, exceeding one view's limit.
        # The valid assignment packs 8+7 vs 6+5+4 instead.
        weights = [8, 7, 6, 5, 4]
        names = ["aa", "bb", "cc", "dd", "ee"]
        for key, n in zip(names, weights):
            (self.src / (key + ".txt")).write_bytes(b"x" * (4400 * n))
        task = self.home / "request.txt"
        task.write_text("Outputs: " + ", ".join(k + ".json" for k in names), encoding="utf-8")
        args = [
            "work",
            "--inputs",
            self.src,
            "--workers",
            2,
            "--request",
            task,
            "--packets",
            self.home / "tasks",
        ]
        row, code = self.cmd(*args, "--compare")
        self.assertEqual(code, 0)
        self.assertFalse(row["options"][0]["feasible"])
        self.assertTrue(row["options"][1]["feasible"])
        result, code = self.cmd(*args)
        self.assertEqual(code, 0)
        views = list((self.home / "tasks").glob("*/task.json"))
        self.assertEqual(len(views), 2)
        sizes = [p.stat().st_size for p in views]
        self.assertEqual(row["options"][1]["max_packet_bytes"], max(sizes))
        self.assertLess(max(sizes), brief.MAX_PACKET)
        self.assertEqual(sum(sizes), result["usage"]["request_bytes"])

    def test_independent_cost_oracle_including_client_schemas(self):
        for i, name in enumerate(("a", "b", "c", "d")):
            (self.src / (name + ".txt")).write_text(
                '标注 "x" \\\n' * (1 + i * 35), encoding="utf-8"
            )
        scope = self.order(
            dict(
                aa=["a.txt", "b.txt"],
                bb=["b.txt"],
                cc=["b.txt", "c.txt"],
                dd=["d.txt"],
                ee=["d.txt", "a.txt"],
            )
        )
        for provider in (None, "codex", "codex-text", "claude"):
            keys = list(scope["jobs"])
            actors = ("lead", "writer-2", "writer-3")
            costs = [objective(scope, group, provider) for group in assignments(keys, actors)]
            search = allocation.Search(scope, provider=provider)
            bound = sorted(costs)[10][0]
            for cap in (min(costs)[0], bound, max(costs)[0]):
                chosen = search.direct(3, cap)
                total, peak = objective(scope, chosen, provider)
                self.assertEqual((peak, total), min((p, t) for t, p in costs if t <= cap))

    def test_limit_can_select_another_assignment_for_the_same_writers(self):
        (self.src / "info.txt").write_bytes(b"x" * 1500)
        (self.src / "main.txt").write_bytes(b"z" * 900)
        scope = self.order(dict(aa=["info.txt"], bb=["info.txt"], cc=["main.txt"]))
        for k in ("aa", "bb"):
            scope["jobs"][k]["goal"] = "g" * 1000
        choices = [objective(scope, g) for g in assignments(list(scope["jobs"]), ["lead", "peer"])]
        low, peak, _ = allocation.Search(scope).best({"peer": list(scope["jobs"])}, 90000)
        self.assertEqual(objective(scope, low), min(choices))
        self.assertNotEqual(objective(scope, low), objective(scope, peak))
        cap = min(choices)[0]
        constrained = allocation.Search(scope).direct(2, cap)
        self.assertLessEqual(objective(scope, constrained)[0], cap)

    def test_only_eligible_authors_and_no_self_checks(self):
        scope = self.order(dict(aa=[], bb=[], cc=[]), "json", True)
        offer = self.layout("--allow", "peer=cc")
        self.assertFalse(offer["feasible"])
        self.assertEqual(offer["plans"], [])
        offer = self.layout("--allow", "peer=bb,cc")
        self.assertEqual(offer["legal_assignments"], 2)
        for choice in offer["plans"]:
            groups = plan.parse_groups(choice["team"], scope["jobs"])
            self.assertEqual(set(groups), {"lead", "peer"})
            self.assertIn("aa", groups["lead"])
            self.assertIn("bb", groups["peer"])
            self.assertEqual(objective(scope, groups), (choice["packet_bytes"], choice["largest"]))

    def test_overlapping_permissions_and_reproducible_quotes(self):
        for name in ("red", "blue"):
            (self.src / (name + ".txt")).write_bytes((b"internal evidence " * 240) + name.encode())
        scope = self.order(dict(aa=["red.txt"], bb=["red.txt"], cc=["blue.txt"], dd=["blue.txt"]))
        args = ["--allow", "li=aa,bb,dd", "--allow", "chen=aa,dd,cc"]
        offer = self.layout(*args)
        self.assertTrue(offer["feasible"])
        self.assertNotIn("internal evidence", str(offer))
        self.assertEqual(
            offer["legal_assignments"],
            len(
                [
                    g
                    for g in assignments(list(scope["jobs"]), ["lead", "li", "chen"])
                    if "cc" not in g["li"] and "bb" not in g["chen"]
                ]
            ),
        )
        for choice in offer["plans"]:
            commands = [v for pair in choice["team"] for v in ("--team", pair)]
            preview, code = self.cmd(
                "start", "--sources", self.src, "--brief", self.out, "--preview", *commands
            )
            self.assertEqual(code, 0)
            for k, value in preview["footprint"].items():
                self.assertEqual(choice[k], value)
        floor = offer["plans"][0]["packet_bytes"]
        self.assertFalse(self.layout(*args, "--max-bytes", floor - 1)["feasible"])
        self.assertTrue(self.layout(*args, "--max-bytes", floor)["feasible"])

    def test_omits_retained_while_pricing_the_exact_remaining_view(self):
        scope = self.order(dict(aa=[], bb=[], cc=[], dd=[]))
        kept = {"aa.txt": "approved"}
        for client in (None, "codex"):
            search = allocation.Search(scope, kept, client)
            groups = search.direct(2, 2_000_000)
            self.assertIn("aa", groups["lead"])
            costs = [
                search.price(sum(search.bits.get(k, 0) for k in keys), actor == "lead")
                for actor, keys in groups.items()
            ]
            self.assertEqual(objective(scope, groups, client, kept), (sum(costs), max(costs)))

    def test_bad_grants_and_large_scope_never_fall_back(self):
        self.order(dict(aa=[], bb=[]))
        for grants in (
            ["peer=zz"],
            ["peer=aa,aa"],
            ["lead=aa"],
            ["xx=aa", "yy=aa", "zz=aa", "ab=aa"],
            ["xx=aa", "xx=bb"],
        ):
            with self.assertRaises(ValueError):
                self.layout(*(v for g in grants for v in ("--allow", g)))
        self.order(dict.fromkeys(["p" + str(i) for i in range(9)], []))
        self.assertRaisesRegex(ValueError, "eight", self.layout, "--allow", "peer=p1")
