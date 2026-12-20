"""Recompute the three-way repair comparison without invoking any model."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from statistics import median

ARMS = ("solo", "superpowers", "countersign")
FIELDS = (
    "pair",
    "position",
    "passed",
    "procedure",
    "hits",
    "checks",
    "helpers",
    "steps",
    "followups",
    "ms",
    "input",
    "cached",
    "output",
    "tokens",
    "later_input",
    "lead_tokens",
    "helper_tokens",
    "waits",
)


def check(condition):
    if not condition:
        raise ValueError("Invalid repair measurement")


def read(path):
    rows = []
    seen = set()
    with path.open(encoding="utf-8", newline="") as source:
        for record in csv.DictReader(source):
            check(set(record) == {"arm", *FIELDS})
            for key in FIELDS:
                record[key] = int(record[key])
                check(record[key] >= 0)
            pair, slot = record["pair"], record["position"]
            check(pair in (1, 2, 3) and slot in (1, 2, 3) and (pair, slot) not in seen)
            seen.add((pair, slot))
            check(ARMS[(pair + slot - 2) % 3] == record["arm"])
            check(record["passed"] in (0, 1) and record["procedure"] in (0, 1))
            check(record["checks"] == 28 and record["hits"] <= 28)
            check(bool(record["passed"]) == (record["hits"] == 28))
            if record["procedure"]:
                check(
                    record["helpers"] == 0
                    if record["arm"] == "solo"
                    else 1 <= record["helpers"] <= 3
                )
            check(bool(record["helpers"]) == bool(record["helper_tokens"]))
            check(
                record["ms"] > 0
                and record["lead_tokens"] > 0
                and record["steps"] > record["helpers"]
            )
            check(record["tokens"] == record["input"] + record["output"])
            check(record["tokens"] == record["lead_tokens"] + record["helper_tokens"])
            check(max(record["cached"], record["later_input"]) <= record["input"])
            rows.append(record)
    check(len(rows) == 9)
    return rows


def report(rows):
    result = {}
    for arm in ARMS:
        block = sorted((r for r in rows if r["arm"] == arm), key=lambda r: r["pair"])
        item = {
            "passed": sum(r["passed"] for r in block),
            "passed_with_procedure": sum(r["passed"] * r["procedure"] for r in block),
            "helpers": [r["helpers"] for r in block],
            "median_ms": median(r["ms"] for r in block),
            "median_tokens": median(r["tokens"] for r in block),
            "uncached_input_plus_output": sum(r["tokens"] - r["cached"] for r in block),
        }
        for metric in (
            "ms",
            "tokens",
            "lead_tokens",
            "helper_tokens",
            "followups",
            "steps",
            "waits",
        ):
            item["sum_" + metric] = sum(r[metric] for r in block)
        result[arm] = item
    return result


if __name__ == "__main__":
    print(json.dumps(report(read(Path(__file__).with_name("measurements.csv"))), indent=2))
