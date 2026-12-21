"""Ordered follow-up check plans. Plans cannot certify output."""
from pathlib import Path
import json
import sys
import subprocess
import unittest

HERE=Path(__file__).resolve().parents[1]/"skills"/"countersign"/"scripts"
sys.path.insert(0,str(HERE))
import recheck


def sample(**updates):
    data = dict(rows=12,columns=["alpha","beta","gamma","delta"],checked=["beta"],
                changed_row=4,budget=12,history=[])
    data.update(updates)
    return data


class Plan(unittest.TestCase):
    def test_all_origins_and_budgets_have_no_repeats_or_out_of_range_cells(self):
        for origin in range(1,13):
            for cap in range(41):
                p=recheck.pick(sample(changed_row=origin,budget=cap))
                cells=p["proposed"]
                self.assertEqual(len(set(cells)),min(cap,36))
                self.assertTrue(all(1<=r<=12 and c!="beta" for c,r in cells))
                if cap:
                    self.assertEqual(cells[0][1],origin)
                self.assertEqual(p["unverified_outside_plan"],max(0,36-cap))
                self.assertEqual(p["verified_now"],0)

    def test_transfer_by_offset_not_absolute_row(self):
        history=[dict(changed_row=i,affected=[["gamma",i+2],["beta",i]]) for i in (1,3,6)]
        p=recheck.pick(sample(changed_row=5,budget=1,history=history),"relative")
        self.assertEqual(p["proposed"],[("gamma",7)])
        self.assertEqual(p["historical_support"],1)

    def test_no_active_cells(self):
        d=sample(checked=["beta","alpha","gamma","delta"])
        self.assertEqual(recheck.pick(d)["proposed"],[])

    def test_insufficient_data_is_explicit(self):
        for h in ([],[dict(changed_row=1,affected=[["beta",1]])]):
            self.assertRaises(ValueError,recheck.pick,sample(history=h),"relative")

    def test_prohibits_duplicate_log_cells(self):
        h=[dict(changed_row=1,affected=[["gamma",2],["gamma",2]])]
        self.assertRaises(ValueError,recheck.pick,sample(history=h))

    def test_bad_input(self):
        for bad in (dict(budget=True),dict(changed_row=0),dict(checked=["foreign"]),
                    dict(rows=30000),dict(checked=["beta","beta"]),dict(unknown=1)):
            self.assertRaises(ValueError,recheck.pick,sample(**bad))

    def test_cli(self):
        p=subprocess.run([sys.executable,"-B",str(HERE/"cs.py"),"recheck","-"],
                         input=json.dumps(sample()),capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(json.loads(p.stdout)["rows_touched"],4)
