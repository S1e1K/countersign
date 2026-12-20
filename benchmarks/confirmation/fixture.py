"""Prepare inert text inputs or check the four submitted JSON files offline."""

import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIMITS = (32, 24, 16, 20)
MODULES = ("account", "context", "dispatch", "score", "team", "worker")


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def prepare(scripts, dest):
    hashes = read("hashes.json")
    files = {}
    for module in MODULES:
        name = f"current-{module}.py"
        path = HERE / "context.txt" if module == "context" else scripts / (module + ".py")
        text = path.read_text(encoding="utf-8")
        if hashlib.sha256(text.encode()).hexdigest() != hashes[name]:
            raise ValueError(f"Unexpected source version for {module}")
        files[name] = text
    if files["current-team.py"].count("32") != 2:
        raise ValueError("Unexpected count of limits")
    dest.mkdir()
    for limit in LIMITS:
        target = dest / str(limit)
        target.mkdir()
        for name, source in files.items():
            value = source.replace("32", str(limit)) if name == "current-team.py" else source
            (target / name).write_bytes(value.encode())


def matches(text, expected):
    parts = [piece.strip() for piece in str(text).split("|")]
    if len(parts) != 3 or parts[1] != expected[1] or parts[2].removesuffix("()") != expected[2]:
        return False
    if expected[0] in ("YES", "NO"):
        return parts[0].upper() == expected[0]
    try:
        return float(parts[0]) == float(expected[0])
    except ValueError:
        return False


def score(folder, limit):
    answers = read("answers.json")
    answers["planning.json"]["cap"][0] = str(limit)
    shape = {item.name for item in folder.iterdir()} == set(answers)
    missed = []
    for name, key in answers.items():
        try:
            value = json.loads((folder / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            value = None
        if not isinstance(value, dict):
            value = {}
        shape &= value.keys() == key.keys()
        missed.extend(k for k, truth in key.items() if not matches(value.get(k), truth))
    return {
        "hits": 18 - len(missed),
        "missed": missed,
        "exact_files_and_keys": shape,
        "ok": shape and not missed,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("prepare")
    create.add_argument("scripts", type=Path)
    create.add_argument("destination", type=Path)
    grade = sub.add_parser("score")
    grade.add_argument("folder", type=Path)
    grade.add_argument("limit", type=int, choices=LIMITS)
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.scripts, args.destination)
    else:
        result = score(args.folder, args.limit)
        print(json.dumps(result))
        raise SystemExit(0 if result["ok"] else 1)
