"""Check the native trial schedule, compare the two clocks and aggregate usage by workflow."""

import csv
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
ARMS = ("solo", "superpowers", "countersign")
CODES = {"reference": "superpowers", "solo": "solo", "ours": "countersign"}


def check(ok):
    if not ok:
        raise ValueError("Inconsistent release measurements or timing")


def records(path, names):
    with path.open(encoding="utf-8", newline="") as stream:
        for r in csv.DictReader(stream):
            check(None not in r and None not in r.values())
            for k in r.keys() - set(names):
                if r[k]:
                    check(r[k].isascii() and r[k].isdigit())
                    r[k] = int(r[k])
                else:
                    r[k] = None
            yield r


def read(path, timing=None):
    times = {}
    for r in records(timing or path.with_name("timing.csv"), ("arm", "trial", "series")):
        check(r["series"] in ("repeatB", "repairs") and r["trial"] not in times)
        check(r["first_input"] + r["later_input"] + r["output"] == r["total"])
        check(r["actors"] >= 1 and r["lead_steps"] <= r["steps"])
        if r["actors"] > 1:
            check(0 <= r["pre_helper_ms"] <= r["last_start_ms"] <= r["ms"])
            check(0 <= r["tail_ms"] <= r["ms"])
        times[r["trial"]] = r
    check(len(times) == 18)
    rows = []
    for r in records(path, ("arm", "mutants_missed")):
        pair, position, arm = r["pair"], r["position"], r["arm"]
        check(1 <= pair <= 3 and 1 <= position <= 3)
        check(ARMS[(pair + position - 2) % 3] == arm)
        check(r["passed"] in (0, 1) and r["procedure"] in (0, 1))
        check(r["checks"] == 50 and r["hits"] <= 50 and (not r["passed"] or r["hits"] == 50))
        check(r["ms"] > 0 and r["external_ms"] > 0)
        check(r["tokens"] == r["input"] + r["output"])
        check(max(r["cached"], r["later_input"]) <= r["input"])
        check(0 < r["lead_tokens"] <= r["tokens"])
        check(r["mutants_caught"] + r["mutants_unscored"] + len(r["mutants_missed"].split()) == 18)
        if r["procedure"]:
            check(r["helpers"] == 0 if arm == "solo" else 1 <= r["helpers"] <= 3)
        t = times.pop(f"T{pair}{position}", None)
        check(t and t["series"] == "repeatB" and CODES[t["arm"]] == arm)
        check(t["actors"] == r["helpers"] + 1 and t["total"] == r["tokens"])
        check(all(t[k] == r[k] for k in ("later_input", "output", "steps", "ms")))
        rows.append(r)
    check(len(rows) == 9 and all(t["series"] == "repairs" for t in times.values()))
    return rows


def report(rows):
    result = {}
    for arm in ARMS:
        group = sorted((r for r in rows if r["arm"] == arm), key=lambda r: r["pair"])
        result[arm] = {
            "passed": sum(r["passed"] for r in group),
            "passed_with_procedure": sum(r["passed"] * r["procedure"] for r in group),
            "helpers": [r["helpers"] for r in group],
            "sum_ms": sum(r["ms"] for r in group),
            "sum_tokens": sum(r["tokens"] for r in group),
            "sum_excluding_cache": sum(r["tokens"] - r["cached"] for r in group),
            "sum_first_inputs": sum(r["input"] - r["later_input"] for r in group),
            "sum_later_inputs": sum(r["later_input"] for r in group),
            "sum_output": sum(r["output"] for r in group),
            "median_ms": median(r["ms"] for r in group),
            "median_tokens": median(r["tokens"] for r in group),
            "mutants_caught": sum(r["mutants_caught"] for r in group),
            "mutants_unscored": sum(r["mutants_unscored"] for r in group),
        }
    return result


if __name__ == "__main__":
    print(json.dumps(report(read(HERE / "measurements.csv")), indent=2))
