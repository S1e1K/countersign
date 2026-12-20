"""Offline marker for the frozen display-stand exercise. Read submissions only as data."""
import json
import os
import stat
import sys
from pathlib import Path


BASE = Path(__file__).resolve().parent
SITES = ("bristol", "leeds", "york")
STYLES = ("arc", "grid")
ITEMS = ("arc_frame", "arc_foot", "grid_frame", "grid_foot", "clip")
SHARED = ("order", "priority", "clip_reserve")
SECTIONS = ("header", "held", "stock", "packed", "short", "left", "clip_gap")
KEYS = set(SHARED) | {"depot"} | (set(SECTIONS) - {"header"})
TOTAL = 2 + len(SITES) * (1 + len(SECTIONS))


def field(text, name):
    return next(line.split(":", 1)[1].strip() for line in text.splitlines()
                if line.startswith(name + ":"))


def reference(stage):
    """Resolve records and simulate assembly one stand at a time."""
    folder = BASE / stage / "inputs"
    instructions = (folder / "packing_order.txt").read_text(encoding="utf-8")
    order = field(instructions, "Order")
    sequence = [x.strip() for x in field(instructions, "Priority").split(">")]
    reserve = int(field(instructions, "Clip reserve"))
    clips = {"arc": 4, "grid": 6}
    expected = {}
    for site in SITES:
        ledger = (folder / (site + ".txt")).read_text(encoding="utf-8")
        targets = {s: int(field(ledger, "Target " + s)) for s in STYLES}
        current = {}
        for line in ledger.splitlines():
            if "|" not in line or line.startswith("bin "):
                continue
            bin_id, rev, item, units, damaged, status, _ = map(str.strip, line.split("|"))
            if bin_id not in current or current[bin_id][0] < int(rev):
                current[bin_id] = (int(rev), item, int(units) - int(damaged), status)
        stock = dict.fromkeys(ITEMS, 0)
        held = []
        for bin_id, (_, item, usable, status) in current.items():
            if status == "HOLD":
                held.append(bin_id)
            elif status == "OPEN":
                stock[item] += usable
            else:
                raise ValueError("Invalid status in fixture")
        left = stock.copy()
        packed = dict.fromkeys(STYLES, 0)
        demand = reserve
        for style in sequence:
            frame, foot = style + "_frame", style + "_foot"
            limit = min(targets[style], stock[frame], stock[foot] // 2)
            demand += clips[style] * limit
            for _ in range(targets[style]):
                if (left[frame] < 1 or left[foot] < 2 or
                        left["clip"] - clips[style] < reserve):
                    break
                left[frame] -= 1
                left[foot] -= 2
                left["clip"] -= clips[style]
                packed[style] += 1
        expected[site] = {
            "order": order, "priority": sequence, "clip_reserve": reserve,
            "depot": field(ledger, "Depot"), "held": sorted(held),
            "stock": stock, "packed": packed, "left": left,
            "short": {s: targets[s] - packed[s] for s in STYLES},
            "clip_gap": max(0, demand - stock["clip"]),
        }
    return expected


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate key")
        obj[key] = value
    return obj


def reject(token):
    raise ValueError("Invalid numeric token")


def ordinary(path, directory=False):
    info = path.lstat()
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return False
    return (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode)


def read_submission(path):
    try:
        if not ordinary(path):
            return {}
        value = json.loads(path.read_text(encoding="utf-8-sig"),
                           object_pairs_hook=unique, parse_constant=reject)
        return value if type(value) is dict else {}
    except (OSError, ValueError, RecursionError, OverflowError):
        return {}


def same_shape(actual, expected):
    if type(actual) is not type(expected):
        return False
    if type(actual) is dict:
        return (actual.keys() == expected.keys() and
                all(same_shape(actual[key], v) for key, v in expected.items()))
    if type(actual) is list:
        return all(type(item) is str for item in actual)
    return type(actual) is str or (type(actual) is int and actual >= 0)


def exact(actual, expected):
    return same_shape(actual, expected) and actual == expected


def grade(stage, directory):
    truth = reference(stage)
    failed = []
    delivered = {}

    def check(tag, good):
        if not good:
            failed.append(tag)

    try:
        names = set(os.listdir(directory)) if ordinary(directory, True) else set()
    except (OSError, ValueError):
        names = set()
    check("files", names == {s + ".json" for s in SITES})
    for site in SITES:
        filename = site + ".json"
        obj = read_submission(directory / filename) if filename in names else {}
        delivered[site] = obj
        want = truth[site]
        check(site + ".schema", set(obj) == KEYS and same_shape(obj, want))
        for section in SECTIONS:
            keys = (*SHARED, "depot") if section == "header" else (section,)
            check(site + "." + section, all(exact(obj.get(k), want[k]) for k in keys))
    first = delivered[SITES[0]]
    check("shared", all(exact(first.get(k), truth[SITES[0]][k])
                        and all(exact(obj.get(k), first[k]) for obj in delivered.values())
                        for k in SHARED))
    return {"passed": not failed, "hits": TOTAL - len(failed), "total": TOTAL, "failed": failed}


def main(args):
    if len(args) != 2 or args[0] not in ("A", "B", "C"):
        return {"passed": False, "hits": 0, "total": 1, "failed": ["arguments"]}
    return grade(args[0], Path(args[1]))


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1:]), separators=(",", ":")))
