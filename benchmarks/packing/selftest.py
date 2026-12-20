"""Validate the public CLI against hand-checked fingerprints and targeted mutations."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import judge

ROOT = Path(__file__).resolve().parent
CHECKED = {
    "A": "e90c4c4da53ad587eec8e37a9fcaff6936c278644d70ee89cdfee8794791f7ec",
    "B": "d122e5567caaf4b2f2ff80918e5213e56c850475be3458ddafeb2e5b42c8b85d",
    "C": "e038c5080d31370660eebb780625831052b78fd40368ef3a46faad3376c8a5d3"
}


def digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(raw).hexdigest()


def check_inputs():
    assert len((ROOT / "request.txt").read_text("utf-8")) < 1700
    names = {"bristol.txt", "leeds.txt", "york.txt", "packing_order.txt"}
    snapshots = {}
    for stage in "ABC":
        inputs = ROOT / stage / "inputs"
        snapshots[stage] = {p.name: p.read_bytes() for p in inputs.iterdir()}
        assert set(snapshots[stage]) == names
        assert all(1230 <= len(data) <= 2500 for data in snapshots[stage].values())
    for old, new, name in [("A", "B", "leeds.txt"), ("B", "C", "packing_order.txt")]:
        a, b = snapshots[old], snapshots[new]
        assert {n for n in names if a[n] != b[n]} == {name}
        first, second = a[name].splitlines(), b[name].splitlines()
        assert len(first) == len(second)
        assert sum(x != y for x, y in zip(first, second)) == 1
    lock = ROOT / "lock.json"
    if lock.is_file():
        manifest = json.loads(lock.read_text("utf-8"))
        files = manifest["files"]
        assert set(files) == {"request.txt", "judge.py", "selftest.py"} | {
            f"{s}/inputs/{n}" for s in "ABC" for n in names}
        for name, checksum in files.items():
            assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == checksum, name
        assert digest(files) == manifest["sha256"]


def main():
    check_inputs()
    cases = {s: judge.reference(s) for s in "ABC"}
    assert all(digest(cases[s]) == CHECKED[s] for s in cases)
    assert {k for k in cases["A"] if cases["A"][k] != cases["B"][k]} == {"leeds"}
    assert all(cases["B"][k]["packed"] != cases["C"][k]["packed"] for k in cases["C"])
    counts = {"positive": 0, "negative": 0}
    with tempfile.TemporaryDirectory(dir=str(ROOT), prefix="marker-test-") as temp:
        out = Path(temp).resolve()
        assert out.parent == ROOT and out.name.startswith("marker-test-")

        def submit(stage, records, labels=(), transform=None):
            for site, record in records.items():
                text = json.dumps(record, sort_keys=True, indent=2)
                if transform and site == "york":
                    changed = transform(text)
                    assert changed != text
                    text = changed
                (out / (site + ".json")).write_text(text, encoding="utf-8")
            proc = subprocess.run([sys.executable, "-B", str(ROOT / "judge.py"), stage, str(out)],
                                  cwd=ROOT, check=True, capture_output=True)
            assert not proc.stderr and len(proc.stdout.splitlines()) == 1
            report = json.loads(proc.stdout)
            assert set(report) == {"passed", "hits", "total", "failed"}
            assert report["total"] == 26 and report["hits"] == 26 - len(report["failed"])
            assert report["passed"] is (not labels) and set(labels) <= set(report["failed"]), report
            assert len(report["failed"]) == len(set(report["failed"]))
            counts["negative" if labels else "positive"] += 1

        for s, records in cases.items():
            submit(s, records)
        submit("B", cases["A"], ["leeds.stock", "leeds.packed", "leeds.clip_gap"])
        submit("C", cases["B"], ["shared", "bristol.packed", "leeds.packed", "york.packed"])
        x = copy.deepcopy(cases["B"])
        x["leeds"]["packed"] = cases["A"]["leeds"]["packed"]
        submit("B", x, ["leeds.packed"])
        for key, bad, label in [
            ("priority", cases["B"]["york"]["priority"], "shared"),
            ("order", "bad-order", "shared"), ("clip_reserve", 0, "shared"),
            ("held", [], "york.held"), ("depot", "YORK", "york.header"),
            ("clip_gap", float(cases["C"]["york"]["clip_gap"]), "york.clip_gap"),
            ("unexpected", False, "york.schema"), ("stock", [], "york.stock"),
            ("clip_gap", str(cases["C"]["york"]["clip_gap"]), "york.schema"),
        ]:
            x = copy.deepcopy(cases["C"])
            x["york"][key] = bad
            submit("C", x, [label])
        for section, key, value in [("packed", "arc", False), ("short", "grid", False),
                                    ("left", "extra", 0), ("packed", "arc", -1),
                                    ("stock", "clip", 0)]:
            x = copy.deepcopy(cases["C"])
            x["york"][section][key] = value
            submit("C", x, ["york." + section])
        for mutate in (
                lambda t: t.replace("{", '{"order":"ignored",', 1),
                lambda t: t.replace('"left": {', '"left": {"clip":0,', 1),
                lambda t: t.replace('"stock": {', '"stock": {"cl\\u0069p":0,', 1),
                lambda t: t.replace("{", '{"extra":NaN,', 1),
                lambda t: t + "{}",
                lambda t: "[]"):
            submit("A", cases["A"], ["york.schema", "york.header", "york.stock"], mutate)
        extra = out / "runner.py"
        extra.write_text("raise RuntimeError('delivery must never execute')", encoding="utf-8")
        submit("A", cases["A"], ["files"])
        extra.unlink()
        (out / "leeds.json").unlink()
        submit("A", {k: v for k, v in cases["A"].items() if k != "leeds"},
               ["files", "leeds.schema", "shared"])
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
