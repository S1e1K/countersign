"""Reconcile calls with deliveries before comparing time and tokens on the same trials."""

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "skills" / "countersign" / "scripts"))
from experience import joint, against_controls  # noqa: E402

ORDER = {
    "V": ("bundled", "parallel", "serial"),
    "U": ("confirmed",),
    "L": ("defer", "confirm", "serial"),
    "Q": (1, 2, 3),
    "G": (1, 2, 3),
    "H": (2, 1),
}
SCOPES = {
    1: {"lead": "changes retest routes"},
    2: {"lead": "changes retest", "partner": "routes"},
    3: {"lead": "changes", "partner": "routes", "other": "retest"},
}
METERS = ("input", "cached", "output", "tokens")


def check(ok):
    if not ok:
        raise ValueError("Inconsistent rotation, delivery, clock or usage")


def rows(path):
    words = {
        "trial",
        "actor",
        "effort",
        "modules",
        "share_pct",
        "arm",
        "status",
        "missed",
        "mutants_missed",
    }
    with path.open(encoding="utf-8", newline="") as data:
        reader = csv.DictReader(data)
        for row in reader:
            check(
                None not in row and None not in row.values() and len(row) == len(reader.fieldnames)
            )
            for k in row.keys() - words:
                v = row[k]
                if not v and k in ("reserved_ms", "changed_ms", "inflight", "editor_finished_ms"):
                    row[k] = None
                else:
                    check(v.isascii() and v.isdigit())
                    row[k] = int(v)
            check(row["ms"] > 0 and row["tokens"] == row["input"] + row["output"] > 0)
            check(row["cached"] <= row["input"])
            yield row


def release(r, calls):
    n = r["agents"]
    check(len(calls) == r["steps"] == n and r["followups"] == 0)
    check({c["actor"]: c["modules"] for c in calls} == SCOPES[n])
    for c in calls:
        check(c["start_ms"] + c["ms"] == c["received_ms"] <= r["ms"])
        check(
            (0 < c["schema_bytes"] < c["packet_bytes"])
            if r["trial"][0] in "GH"
            else c["schema_bytes"] == 0
        )
        check(c["role_bytes"] == (447 if r["trial"][0] == "H" else 0))
        check(c["role_bytes"] + c["schema_bytes"] < c["packet_bytes"])
        check(float(c["share_pct"]) == round(100 * c["tokens"] / r["tokens"], 2))
    check(r["checks"] == 50 and r["hits"] <= 50 and r["discovery"] in (0, 1))
    check(bool(r["passed"]) == (r["hits"] == 50 and r["discovery"] == 1))
    check(0 < r["external_ms"] <= r["offline_ms"])
    check(r["mutants_caught"] + r["mutants_unscored"] + len(r["mutants_missed"].split()) == 18)
    check((r["trial"] == "Q23") == (r["passed"] == 0))
    check(r["mutants_unscored"] == (0 if r["passed"] else 18))


def confirmation(r, calls):
    arm = r["arm"]
    early = arm in ("parallel", "bundled")
    owners = ["lead"] if arm in ("bundled", "defer") else ["editor", "lead"]
    check(r["cap"] == (24, 16, 20)[r["pair"] - 1])
    check(r["checks"] == 18 and r["hits"] <= 18)
    check(bool(r["passed"]) == (r["hits"] == 18 and not r["missed"]))
    check(len(calls) == r["calls"] == len(owners) + int(early))
    check(sorted(c["call"] for c in calls) == list(range(1, len(calls) + 1)))
    check(sorted(c["actor"] for c in calls if c["status"] == "received") == owners)
    obsolete = [c for c in calls if c["status"] == "superseded"]
    check(len(obsolete) == r["stale"] == int(early))
    check(sum(c["tokens"] for c in obsolete) == r["superseded_tokens"])
    if early:
        check(obsolete[0]["actor"] == ("editor" if arm == "parallel" else "lead"))
    check(0 < r["send_at_ms"] <= r["run_ms"] <= r["ms"])
    check(r["valid_clock"] == int(r["trial"] != "L21"))
    if r["valid_clock"]:
        check(r["inflight"] == (0 if arm == "defer" else 2 if arm == "parallel" else 1))
        check(0 < r["reserved_ms"] < r["changed_ms"] <= r["send_at_ms"])
    else:
        check(all(r[k] is None for k in ("changed_ms", "reserved_ms", "inflight")))


def read(table, ledger, series):
    pending = {
        f"{s}{pair}{pos}": order[(pos - pair if s in "VL" else pos + pair - 2) % len(order)]
        for s in series
        for order in (ORDER[s],)
        for pair in range(1, 4)
        for pos in range(1, len(order) + 1)
    }
    calls = defaultdict(list)
    for c in rows(ledger):
        check(c["effort"] == "medium" and c["reasoning"] <= c["output"])
        calls[c["trial"]].append(c)
    result = {}
    for r in rows(table):
        code = r["trial"]
        check(code in pending and code[1:] == f"{r['pair']}{r['position']}")
        check(r["passed"] in (0, 1))
        check(pending.pop(code) == r.get("arm", r.get("agents")))
        group = calls.pop(code, [])
        check(all(sum(c[k] for c in group) == r[k] for k in METERS))
        (release if code[0] in "QGH" else confirmation)(r, group)
        result[code] = r
    check(not calls and not pending)
    return result


def compare(data, series, baseline, team):
    def group(arm):
        return sorted(
            (r for k, r in data.items() if k[0] == series and r.get("arm", r.get("agents")) == arm),
            key=lambda r: r["pair"],
        )

    a, b = group(baseline), group(team)
    check(len(a) == len(b) == 3)
    pairs = []
    for left, right in zip(a, b):
        check(left["pair"] == right["pair"])
        if all(r["passed"] and r.get("valid_clock", 1) for r in (left, right)):
            pairs.append((left["ms"], right["ms"], left["tokens"], right["tokens"]))
        else:
            pairs.append((None,) * 4)
    return joint(pairs)


def report(data):
    results = {}
    comparisons = {}
    for s, arms in ORDER.items():
        for arm in arms:
            rs = [r for k, r in data.items() if k[0] == s and r.get("arm", r.get("agents")) == arm]
            clock = [r["ms"] for r in rs if r.get("valid_clock", 1)]
            results[f"{s}/{arm}"] = {
                "passed": sum(r["passed"] for r in rs),
                "median_tokens": median(r["tokens"] for r in rs),
                "all_tokens": sum(r["tokens"] for r in rs),
                "valid_clocks": len(clock),
                "median_ms": median(clock) if len(clock) == len(rs) else None,
            }
        if s in "VL":
            for control in (arms[0], arms[2]):
                comparisons[f"{s}/{arms[1]} vs {control}"] = compare(data, s, control, arms[1])
        elif s in "QGH":
            for n in sorted(set(arms) - {1}):
                comparisons[f"{s}/{n} vs 1"] = compare(data, s, 1, n)
    blocked = {}
    for s in ("V", "L"):
        first, candidate, other = ORDER[s]

        def readings(arm):
            ordered = sorted(
                (r for k, r in data.items() if k[0] == s and r["arm"] == arm),
                key=lambda r: r["pair"],
            )
            return [
                (r["ms"], r["tokens"]) if r["valid_clock"] and r["passed"] else (None, None)
                for r in ordered
            ]

        blocked[s] = against_controls(
            readings(candidate), {arm: readings(arm) for arm in (first, other)}
        )
    return {"measurements": results, "same_batch": comparisons, "all_controls": blocked}


if __name__ == "__main__":
    change = HERE / "confirmation"
    files = HERE / "release"
    v = read(change / "measurements.csv", change / "calls.csv", "VUL")
    g = read(files / "returns.csv", files / "calls.csv", "QGH")
    print(json.dumps(report(v | g), indent=2))
