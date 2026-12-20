"""Local controls or scoring for trusted Python submissions. This is not a sandbox."""

import argparse
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent / "fixture"
SEED = HERE / "project"
BASE = HERE / "baseline"
MODULES = ("changes", "retest", "routes")
PROBES = json.loads((HERE / "probes.json").read_text(encoding="utf-8"))
PUBLIC = ["test_" + name for name in MODULES]
ADDED = ["test_more_" + name for name in MODULES]
RUN = """
import io, json, os, sys, unittest
sys.path.insert(0, os.getcwd())
suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])
result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
print(json.dumps(dict(n=result.testsRun, bad=len(result.failures)+len(result.errors),
                       skipped=len(result.skipped), ok=result.wasSuccessful() and not result.skipped)))
"""


def require(value, message):
    if not value:
        raise ValueError(message)


def read_file(path):
    info = path.lstat()
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and info.st_size <= 100000
        and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
        "Expected a regular source file",
    )
    return path.read_bytes()


def process(folder, *args, seed=None):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
    flags = ["-I"]
    if seed is not None:
        flags = ["-S", "-s", "-P"]
        env["PYTHONHASHSEED"] = str(seed)
    completed = subprocess.run(
        [sys.executable, "-B", *flags, "-X", "utf8", *args],
        cwd=folder,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=8,
        check=True,
    )
    return json.loads(completed.stdout.decode("utf-8").splitlines()[-1])


def hidden(folder):
    results = [process(folder, str(HERE / "checks.py"), seed=n) for n in (1, 7, 42, 100)]
    require(all(len(r) == 40 and r.keys() == results[0].keys() for r in results), "Missing scores")
    return sum(all(r[key] is True for r in results) for key in results[0])


def tests(folder, *names):
    return process(folder, "-c", RUN, *names)


def populate_baseline(folder):
    for name in MODULES:
        filename = name + ".py"
        (folder / filename).write_bytes(read_file(BASE / filename))


def probes(folder, controls=False):
    populate_baseline(folder)
    caught, missed, unscored = [], [], []
    if controls:
        require(hidden(folder) == 40, "Invalid baseline")
    for name in MODULES:
        f = folder / (name + ".py")
        code = f.read_text(encoding="utf-8")
        before = None if controls else tests(folder, "test_more_" + name)
        require(len(PROBES[name]) == 6, "Incomplete probe list")
        for edit in PROBES[name]:
            tag = name + "." + edit["name"]
            require(code.count(edit["original"]) == 1, "Ambiguous mutation")
            body = code.replace(edit["original"], edit["replacement"])
            compile(body, f.name, "exec")
            f.write_bytes(body.encode("utf-8"))
            if controls:
                require(hidden(folder) < 40, "Ineffective mutation " + tag)
                caught.append(tag)
            else:
                result = tests(folder, "test_more_" + name)
                if not before["ok"] or result["n"] != before["n"]:
                    unscored.append(tag)
                elif result["bad"]:
                    caught.append(tag)
                else:
                    missed.append(tag)
            f.write_bytes(code.encode("utf-8"))
    return {"caught": len(caught), "missed": missed, "unscored": unscored}


def score(folder, submitted):
    expected = {f"{name}.py" for name in (*MODULES, *ADDED)}
    locked = {f.name for f in SEED.iterdir()}
    found = {f.name for f in submitted.iterdir() if f.name not in ("scratch", "__pycache__")}
    require(found in (expected, expected | locked), "Supply six files or the completed fixture")
    for name in locked - expected:
        if name in found:
            require(read_file(submitted / name) == read_file(SEED / name), "Locked input changed")
        (folder / name).write_bytes(read_file(SEED / name))
    for name in expected:
        (folder / name).write_bytes(read_file(submitted / name))
    quality = hidden(folder)
    public = tests(folder, *PUBLIC)
    require(public["n"] == 6, "Public suite incomplete")
    public_hits = public["n"] - public["bad"] - public["skipped"]
    regressions = 0
    for name in MODULES:
        test = "test_more_" + name
        file = folder / (name + ".py")
        current = file.read_bytes()
        repaired = tests(folder, test)
        file.write_bytes(read_file(SEED / file.name))
        original = tests(folder, test)
        file.write_bytes(current)
        regressions += int(
            repaired["ok"]
            and repaired["n"] >= 2
            and original["n"] == repaired["n"]
            and original["bad"] > 0
        )
    joint = tests(folder, *PUBLIC, *ADDED)["ok"]
    total = 1 + quality + public_hits + regressions
    return dict(
        valid=total == 50 and joint,
        hits=total,
        checks=50,
        hidden=quality,
        public=public_hits,
        regression=regressions,
        integrity=1,
        combined=joint,
        mutations=probes(folder),
    )


def main():
    app = argparse.ArgumentParser(description=__doc__)
    choice = app.add_mutually_exclusive_group(required=True)
    choice.add_argument("--self-test", action="store_true")
    choice.add_argument("--trusted-submission", type=Path)
    args = app.parse_args()
    require(sys.version_info >= (3, 11), "Use Python 3.11 or later for seeded checks")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        if args.self_test:
            result = dict(valid=True, baseline=40, mutations=probes(folder, controls=True))
        else:
            result = score(folder, args.trusted_submission)
    print(json.dumps(result))
    return int(not result["valid"])


if __name__ == "__main__":
    raise SystemExit(main())
