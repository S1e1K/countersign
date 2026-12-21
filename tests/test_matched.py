import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_account import sample, HERE
from account import matched


def task(one=False):
    rec=sample()
    for actor in rec["actors"].values():
        actor["calls"]=[dict(input=32,cached=10,output=7),dict(input=68,cached=60,output=8)]
    if one:
        rec["actors"]={"lead":rec["actors"]["lead"]}
    rec["checks"]={"file":dict(before=False,after=True,lost_without=[])}
    return rec


class Against(unittest.TestCase):
    def test_bridge_to_dispatch(self):
        from quick import replay_budget
        pair = matched(task(), task(True))
        priced = replay_budget(pair)
        self.assertEqual(priced[3]["input_tokens"], 300)
        self.assertLess(priced[3]["output_room"], 0)
        self.assertNotIn("turn_budget", matched(task(True), task()))
        self.assertNotIn("turn_budget", matched(task(), task()))
        self.assertRaises(ValueError, replay_budget, dict(pair, both_pass=False))

    def test_delta_and_exact_budget(self):
        pair=matched(task(),task(True))
        self.assertTrue(pair["both_pass"])
        self.assertEqual(pair["usage_delta"]["tokens"],230)
        self.assertEqual(pair["context_delta"]["first_input"],64)
        self.assertEqual(pair["context_delta"]["later_input"],136)
        self.assertEqual(pair["context_delta"]["output"],30)
        self.assertEqual(pair["fixed_traffic"],dict(
            first_input_plus_output=141,later_input=204,later_input_budget_for_strict_win=-27,
            must_remove_to_win=231,possible_by_later_input_alone=False))
        win=matched(task(True),task())
        self.assertEqual(win["fixed_traffic"]["must_remove_to_win"],0)
        self.assertTrue(win["fixed_traffic"]["possible_by_later_input_alone"])
        self.assertEqual(win["usage_delta"]["uncached_plus_output"],-90)

    def test_tie_costs_one(self):
        self.assertEqual(matched(task(),task())["fixed_traffic"]["must_remove_to_win"],1)

    def test_quality_gates_both_directions(self):
        rec=task()
        rec["checks"]["file"]["after"]=False
        for a,b,key in ((task(),rec,"gained"),(rec,task(),"lost")):
            value=matched(a,b)
            self.assertEqual(value[key],["file"])
            self.assertFalse(value["both_pass"])
            self.assertIsNone(value["fixed_traffic"])

    def test_no_comparison_across_different_checks(self):
        for change in ({"unknown":task()["checks"]["file"]},
                       {"file":dict(before=True,after=True,lost_without=[])}):
            with self.assertRaises(ValueError):
                matched(dict(task(),checks=change),task())

    def test_incomplete_runs_preserve_unknowns(self):
        a,b=task(),task(True)
        del a["actors"]["east"]["calls"]
        pair=matched(a,b)
        self.assertIsNone(pair["context_delta"])
        self.assertIsNone(pair["fixed_traffic"])
        self.assertEqual(pair["usage_delta"]["tokens"],230)
        pair=matched(b,a)
        self.assertIsNone(pair["context_delta"])
        self.assertEqual(pair["fixed_traffic"]["must_remove_to_win"],0)
        a["actors"]["east"].update(input=None,cached=None)
        self.assertIsNone(matched(b,a)["fixed_traffic"])
        self.assertIsNone(matched(b,a)["usage_delta"]["tokens"])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as t:
            a,b=Path(t)/"a",Path(t)/"b"
            a.write_text(json.dumps(task()),encoding="utf8")
            b.write_text(json.dumps(task(True)),encoding="utf8")
            cmd=[sys.executable,"-B","-I",str(HERE/"account.py"),str(a),"--against",str(b)]
            run=subprocess.run(cmd,capture_output=True,check=True,timeout=15)
            self.assertEqual(json.loads(run.stdout),matched(task(),task(True)))
            self.assertNotEqual(subprocess.run(cmd+["--target-seconds","2"],capture_output=True,
                                                timeout=15).returncode,0)
