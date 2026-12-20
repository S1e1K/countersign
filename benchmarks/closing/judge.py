"""Check four data files. Never import or execute a submission."""

import argparse
import importlib.util
import json
from pathlib import Path
import stat
import tempfile

SOURCE = Path(__file__).resolve().with_name("operations.py")
SPEC = importlib.util.spec_from_file_location("lantern_operations", SOURCE)
ops = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ops)


def manifest():
    tour = ops.expected("base")["staff"]["tour"]
    sessions = []
    for index, side in enumerate("EW"):
        for slot in (1, 2):
            start = ops.minutes(tour["opens"][index]) + (slot - 1) * 120
            sessions.append(
                [side + str(slot), tour["days"][index], ops.clock(start), ops.clock(start + 90)]
            )
    return {
        "tour": tour,
        "sessions": sessions,
        "gross": sum(tour["seats"]) * 2,
        "compare": [name + ".json#/tour" for name in ("staff", "tech", "tickets")],
    }


def regular_set(folder):
    try:
        info = folder.lstat()
        if not stat.S_ISDIR(info.st_mode) or not ops.regular(info):
            return False
        names = {v + ".json" for v in (*ops.TEAMS, "manifest")}
        for item in folder.iterdir():
            if item.name not in names:
                return False
            info = item.lstat()
            if not (stat.S_ISREG(info.st_mode) and ops.regular(info) and info.st_nlink == 1):
                return False
            names.remove(item.name)
        return not names
    except OSError:
        return False


def grade(folder):
    if not regular_set(folder):
        return dict(hits=0, checks=30, valid=False, failed=["files"])
    result = ops.grade(folder, "base")
    actual = ops.read_object(folder, "manifest")
    wanted = manifest()
    failed = [k for k, v in wanted.items() if not ops.same(actual.get(k), v)]
    if actual.keys() != wanted.keys() and "compare" not in failed:
        failed.append("compare")
    return dict(
        hits=result["hits"] + 4 - len(failed),
        checks=result["total"] + 4,
        failed=result["failed"] + ["manifest." + k for k in failed],
        valid=result["passed"] and not failed,
    )


def controls():
    def require(condition):
        if not condition:
            raise ValueError("Unexpected result from Lantern control")

    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)

        def put(name, value):
            (folder / (name + ".json")).write_text(json.dumps(value), encoding="utf8")

        correct = ops.expected("base")
        correct["manifest"] = manifest()
        for name, data in correct.items():
            put(name, data)
        require(grade(folder) == dict(hits=30, checks=30, valid=True, failed=[]))
        altered = manifest()
        altered["sessions"][2][-1] = "00:00"
        put("manifest", altered)
        require(grade(folder)["failed"] == ["manifest.sessions"])
        put("manifest", correct["manifest"])
        altered = ops.expected("base")["tech"]
        altered["tour"]["seats"][0] += 1
        put("tech", altered)
        require(not grade(folder)["valid"])
        for name, data in correct.items():
            data["tour"]["seats"][0] = 500
            put(name, data)
        require(not grade(folder)["valid"])
        (folder / "manifest.json").write_text('{"gross":2,"gross":1}', encoding="utf8")
        require(ops.read_object(folder, "manifest") == {})
        put("extra", {})
        require(grade(folder)["failed"] == ["files"])
    return dict(valid=True, positive=1, negative=5)


if __name__ == "__main__":
    app = argparse.ArgumentParser(description=__doc__)
    group = app.add_mutually_exclusive_group(required=True)
    group.add_argument("--stage", type=Path)
    group.add_argument("--self-test", action="store_true")
    args = app.parse_args()
    score = controls() if args.self_test else grade(args.stage)
    print(json.dumps(score))
    raise SystemExit(0 if score["valid"] else 1)
