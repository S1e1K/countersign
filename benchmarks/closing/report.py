"""Recompute all four schedules and verify the call ledger using only local CSV files."""

from __future__ import annotations

from collections import defaultdict
import csv
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
ORDER = (
    ("solo", "barrier", "first", "fixed"),
    ("first", "solo", "fixed", "barrier"),
    ("fixed", "first", "barrier", "solo"),
)
COUNTS = {"solo": (1, 1), "fixed": (2, 2), "barrier": (2, 3), "first": (2, 3)}
VOLUME = ("input", "cached", "output", "tokens")


def check(ok):
    if not ok:
        raise ValueError("Inconsistent schedule, timing, grade or token count")


def parse(path, text):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        for row in reader:
            check(None not in row and len(row) == len(reader.fieldnames))
            for key in row.keys() - set(text):
                if row[key] == "" and key in ("closing_at_ms", "closing_end_ms"):
                    row[key] = None
                else:
                    check(row[key] and row[key].isascii() and row[key].isdigit())
                    row[key] = int(row[key])
            check(row["input"] + row["output"] == row["tokens"] > 0)
            check(row["cached"] <= row["input"])
            yield row


def calls_match(row, calls):
    arm = row["arm"]
    check(len(calls) == row["calls"])
    check(all(sum(c[k] for c in calls) == row[k] for k in VOLUME))
    for c in calls:
        check(c["arm"] == arm and c["effort"] == "high")
        check(c["start_ms"] <= c["received_ms"] <= row["run_ms"])
        check(c["reasoning"] <= c["output"] and c["role"] in ("primary", "finish"))
        check(round(100 * c["tokens"] / row["tokens"], 2) == float(c["share_pct"]))
    primary = [c for c in calls if c["role"] == "primary"]
    closing = [c for c in calls if c["role"] == "finish"]
    check(len(primary) == row["agents"])
    expected = {"lead": "tickets tech"}
    if arm == "solo":
        expected["lead"] += " staff manifest"
    else:
        expected["partner"] = "staff manifest" if arm == "fixed" else "staff"
    check({c["actor"]: c["files"] for c in primary} == expected)
    first = min(p["received_ms"] for p in primary)
    last = max(p["received_ms"] for p in primary)
    check((first, last) == (row["first_ms"], row["last_ms"]))
    start, end = row["closing_at_ms"], row["closing_end_ms"]
    if arm in ("first", "barrier"):
        check(len(closing) == 1 and closing[0]["files"] == "manifest")
        call = closing[0]
        check(row["closing_by"] == call["actor"])
        check(any(c["actor"] == call["actor"] and c["received_ms"] == first for c in primary))
        check(start == call["start_ms"] and end == call["received_ms"])
        check(start >= (first if arm == "first" else last))
        check(row["overlap_ms"] == max(0, min(last, end) - start))
    else:
        check(not closing and not row["closing_by"] and start is None and end is None)
        check(row["overlap_ms"] == 0)


def read(path, ledger=None):
    ledger = path.with_name("calls.csv") if ledger is None else ledger
    records = defaultdict(list)
    for c in parse(ledger, ("trial", "arm", "actor", "role", "files", "effort", "share_pct")):
        records[c["trial"]].append(c)
    rows = []
    for row in parse(path, ("arm", "closing_by", "failed")):
        p, slot, arm = row["pair"], row["position"], row["arm"]
        check(1 <= p <= 3 and 1 <= slot <= 4 and ORDER[p - 1][slot - 1] == arm)
        check((row["agents"], row["calls"]) == COUNTS[arm] and row["unmetered"] == 0)
        check(0 < row["run_ms"] <= row["ms"])
        check(row["checks"] == 30 and row["hits"] <= 30 and row["passed"] in (0, 1))
        check(not row["passed"] or (row["hits"] == row["checks"] and not row["failed"]))
        calls_match(row, records.pop(f"F{p}{slot}", []))
        rows.append(row)
    check(len(rows) == 12 and not records)
    return rows


def report(rows):
    result = {}
    for arm in COUNTS:
        group = [r for r in rows if r["arm"] == arm]
        result[arm] = {
            "passed": sum(r["passed"] for r in group),
            "sum_ms": sum(r["ms"] for r in group),
            "sum_tokens": sum(r["tokens"] for r in group),
            "median_ms": median(r["ms"] for r in group),
            "median_tokens": median(r["tokens"] for r in group),
            "median_excluding_cache": median(r["tokens"] - r["cached"] for r in group),
            "median_overlap_ms": median(r["overlap_ms"] for r in group)
            if arm in ("first", "barrier")
            else None,
        }
    return result


if __name__ == "__main__":
    print(json.dumps(report(read(HERE / "measurements.csv")), indent=2))
