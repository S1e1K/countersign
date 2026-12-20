"""Data-only Lantern grader. Usage: python judge.py STAGE [base|variant|global]."""

import itertools
import json
import stat
import sys
from pathlib import Path

VERSIONS = ("base", "variant", "global")
TEAMS = ("tickets", "staff", "tech")
SESSIONS = ("E1", "E2", "W1", "W2")


def clock(minutes):
    return "%02d:%02d" % divmod(minutes, 60)


def minutes(hhmm):
    return int(hhmm[:2]) * 60 + int(hhmm[-2:])


def booking(version):
    # Post-amendment venue records: day, opening, gross capacity, reach, hire.
    sites = {
        "A": (3, "09:30", 15, 88, 6), "B": (4, "10:00", 16, 93, 8),
        "C": (5, "09:00", 13, 96, 7), "D": (6, "10:00", 18, 100, 9),
        "K": (7, "10:00", 16, 91, 8), "L": (8, "09:30", 15, 96, 8),
        "M": (9, "10:30", 17, 93, 9), "N": (10, "09:30", 12, 99, 7),
    }
    transfer = [[4, 3, 1, 2], [1, 3, 5, 1], [2, 6, 2, 6],
                [1, 2, 2, 3 if version == "global" else None]]
    pairs = []
    for i, a in enumerate("ABCD"):
        for j, b in enumerate("KLMN"):
            east, west = sites[a], sites[b]
            fare = transfer[i][j]
            if fare is None or not 3 <= west[0] - east[0] <= 5:
                continue
            total = east[4] + west[4] + fare
            if total <= 19:
                pairs.append((-min(east[3], west[3]), -east[3] - west[3], total, a + b))
    pairs.sort()
    floor, reach, cost, best = pairs[0]
    return {
        "pair": best, "days": [sites[k][0] for k in best],
        "opens": [sites[k][1] for k in best], "seats": [sites[k][2] for k in best],
        "floor": -floor, "reach": -reach, "credits": cost, "ranked": [p[3] for p in pairs],
    }


def tickets(tour, version):
    # Priority order after intake. Choices are zero-based session indices.
    parties = [
        ("P1", 5, (0, 2)), ("P2", 6, (2, 3)), ("P3", 7, (0, 1)),
        ("P4", 4, (1, 0)), ("K1", 4, (2, 0)), ("K2", 6, (3, 1)),
        ("K3", 4, (1, 3)), ("K4", 4 if version == "variant" else 5, (3, 2)),
        ("K5", 4, (2, 0)), ("R1", 3, (0, 1)), ("R2", 4, (1, 2)),
        ("R3", 3, (3, 0)), ("R4", 2, (2, 1)), ("R5", 2, (0, 3)),
        ("R6", 1, (3, 2)),
    ]
    cancelled = ["P2", "P5"] if version == "variant" else ["P5"]
    waiting = [row for row in parties if row[0] not in cancelled]
    free = [n - hold for n in tour["seats"] for hold in (0, 2)]
    protected = [2] * 4
    groups = {key: [] for key in SESSIONS}
    released = []
    for sweep in (1, 2):
        deferred = []
        for code, size, choices in waiting:
            for idx in choices:
                reserve = 0 if sweep == 2 or code in ("P1", "K2") else protected[idx]
                if free[idx] - reserve < size:
                    continue
                if code in ("P1", "K2"):
                    protected[idx] = max(0, protected[idx] - size)
                free[idx] -= size
                groups[SESSIONS[idx]].append(code)
                if sweep == 2:
                    released.append(code)
                break
            else:
                deferred.append((code, size, choices))
        waiting = deferred
    return dict(tour=tour, groups=groups, free=free, released=released,
                standby=[party[0] for party in waiting], cancelled=cancelled)


def staff(tour):
    # Roles, certified, earliest start, latest finish, regional fees, day off.
    directory = {
        "A": ("H", 1, 510, 840, 11, 9, 0), "B": ("S", 0, 540, 900, 6, 7, 0),
        "C": ("HS", 1, 480, 870, 12, 10, 0), "D": ("S", 1, 510, 870, 9, 8, 6),
        "E": ("H", 0, 510, 900, 10, 12, 10), "F": ("HS", 0, 510, 840, 8, 10, 9),
        "G": ("S", 0, 480, 870, 4, 5, 10), "H": ("H", 1, 540, 870, 8, 11, 5),
    }
    duties, pools = [], []
    for side, day in enumerate(tour["days"]):
        opening = minutes(tour["opens"][side])
        start, end = opening - 30, opening + 240
        duties.append([clock(start), clock(end)])
        pool = {}
        eligible = [key for key, r in directory.items()
                    if r[2] <= start and r[3] >= end and r[6] != day]
        for host, aide in itertools.permutations(eligible, 2):
            a, b = directory[host], directory[aide]
            if "H" not in a[0] or "S" not in b[0] or not (a[1] or b[1]):
                continue
            if {host, aide} in ({"A", "G"}, {"C", "D"}):
                continue
            pool[host + aide] = a[4 + side] + b[4 + side]
        pools.append(pool)

    def select(exclude=None):
        options = []
        for east, west in itertools.product(*pools):
            overlap = set(east) & set(west)
            if len(overlap) != 1 or (exclude and exclude in east + west):
                continue
            member = overlap.pop()
            if member not in "ACDFH":
                continue
            rebate = 4 if east.index(member) == west.index(member) else 1
            options.append((pools[0][east] + pools[1][west] - rebate, east + west, member))
        cost, code, member = min(options)
        return {"code": code, "returning": member, "cost": cost}

    primary = select()
    return dict(tour=tour, duties=duties, options=list(map(len, pools)),
                primary=primary, relief=select(primary["returning"]))


def dispatch(site, opening, west):
    blocks = {
        "A": ("B", 3, 4, ""), "B": ("A", 2, 3, ""),
        "C": ("B", 4, 5, ""), "D": ("AB", 5, 6, "S"),
        "K": ("AB", 3, 4, ""), "L": ("B", 4, 5, ""),
        "M": ("A", 2, 4, "P"), "N": ("B", 2, 4, "X"),
    }
    blocked, begin, end, extra = blocks[site]
    jobs = [
        ("W", "AB", 1, "LP"), ("S", "B", 2 if west else 3, "L"),
        ("T", "A", 2, "P"), ("M", "B", 1, "S"), ("X", "A", 2, "TW"),
        ("R", "A", 1, "P"), ("Y", "B", 2, "W"), ("Q", "AB", 1, "MXYR"),
        ("L", "B", 2, ""), ("P", "A", 2, ""),
    ]
    reserved = {(crew, t) for crew in blocked for t in range(begin, end)}
    finishes, log = {}, []
    for tick in range(100):
        for job, crews, length, deps in jobs:
            if job in finishes or any(finishes.get(d, 1000) > tick for d in deps):
                continue
            finish = tick + length + int(job == extra)
            needed = {(crew, t) for crew in crews for t in range(tick, finish)}
            if needed & reserved:
                continue
            reserved.update(needed)
            finishes[job] = finish
            log.append([job, tick, finish])
        if "Q" in finishes:
            break
    assert len(finishes) == len(jobs)
    slack = 130 - 10 * finishes["Q"]
    return {"jobs": log, "ready": clock(minutes(opening) - slack), "slack": slack}


def expected(version):
    tour = booking(version)
    tech = {"tour": tour}
    for index, side in enumerate(("east", "west")):
        tech[side] = dispatch(tour["pair"][index], tour["opens"][index], index == 1)
    return {"tickets": tickets(tour, version), "staff": staff(tour), "tech": tech}


def reject(_):
    raise ValueError("unsupported numeric literal")


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def regular(info):
    return not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def read_object(stage, team):
    # Read only fixed names, bounded regular files, and never follow submitted links.
    try:
        parent = stage.lstat()
        if not stat.S_ISDIR(parent.st_mode) or not regular(parent):
            return {}
        path = stage / (team + ".json")
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or not regular(info) or info.st_size > 65536:
            return {}
        with path.open("rb") as src:
            raw = src.read(65537)
        if len(raw) > 65536:
            return {}
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                         parse_float=reject, parse_constant=reject)
        return obj if isinstance(obj, dict) else {}
    except (ValueError, OSError, OverflowError, RecursionError):
        return {}


def same(actual, ref):
    # Do not let Python conflate true with 1 or false with 0.
    if type(actual) is not type(ref):
        return False
    if isinstance(ref, dict):
        return actual.keys() == ref.keys() and all(same(actual[k], v) for k, v in ref.items())
    if isinstance(ref, list):
        return len(actual) == len(ref) and all(same(a, b) for a, b in zip(actual, ref))
    return actual == ref


def grade(stage, version):
    ref = expected(version)
    data = {team: read_object(stage, team) for team in TEAMS}
    checks = {}
    for team in TEAMS:
        record = data[team]
        checks[team + ".keys"] = record.keys() == ref[team].keys()
        for key, value in ref[team].items():
            label = team + "." + key
            actual = record.get(key)
            if team == "tech" and key in ("east", "west"):
                field = actual if isinstance(actual, dict) else {}
                checks[label + ".keys"] = field.keys() == value.keys()
                for subkey, subvalue in value.items():
                    checks[label + "." + subkey] = same(field.get(subkey), subvalue)
            else:
                checks[label] = same(actual, value)
    for first, second in itertools.combinations(TEAMS, 2):
        left, right = data[first].get("tour"), data[second].get("tour")
        # A valid link needs two complete, correct objects, including all tour fields.
        checks[first + "-" + second] = same(left, ref[first]["tour"]) and same(right, left)
    failed = [key for key, ok in checks.items() if not ok]
    passed = not failed and same(data, ref)
    if not passed and not failed:
        failed.append("exact")
    return dict(passed=passed, hits=len(checks) - len(failed), total=len(checks), failed=failed)


if __name__ == "__main__":
    version = sys.argv[2] if len(sys.argv) == 3 else "base"
    if len(sys.argv) not in (2, 3) or version not in VERSIONS:
        result = dict(passed=False, hits=0, total=1, failed=["arguments"])
    else:
        result = grade(Path(sys.argv[1]), version)
    print(json.dumps(result, separators=(",", ":")))
