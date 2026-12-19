"""Score paired trials. Never turns synthetic packet sizes into billing estimates."""

import argparse
import json
import math
import statistics
from pathlib import Path

ARMS = ("solo", "reference", "countersign")
MEASURES = ("seconds", "tokens", "interruptions", "revisions", "handoff_bytes")


def validate(rows):
    cases = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"case", "arm", "passed", *MEASURES}:
            raise ValueError("Invalid row fields")
        case = row["case"]
        if (
            not isinstance(case, str)
            or not case.strip()
            or row["arm"] not in ARMS
            or type(row["passed"]) is not bool
        ):
            raise ValueError("Invalid trial identity or outcome")
        for k in MEASURES:
            x = row[k]
            if (
                type(x) not in (float, int)
                or not math.isfinite(x)
                or x < 0
                or (k != "seconds" and type(x) is not int)
            ):
                raise ValueError("Expected finite nonnegative measurements")
        if row["seconds"] <= 0 or row["tokens"] <= 0:
            raise ValueError("Measure total elapsed time and tokens for every arm")
        group = cases.setdefault(case, {})
        if row["arm"] in group:
            raise ValueError("Duplicate arm in case")
        group[row["arm"]] = row
    if not cases or any(set(t) != set(ARMS) for t in cases.values()):
        raise ValueError("Each case requires solo, reference and countersign")
    return cases


def score(rows):
    cases = validate(rows)
    metrics = {
        arm: {
            "passed": sum(t[arm]["passed"] for t in cases.values()),
            **{k: sum(t[arm][k] for t in cases.values()) for k in MEASURES},
        }
        for arm in ARMS
    }
    reports = {}
    for arm in ARMS[:-1]:
        pairs = [(c[arm], c["countersign"]) for c in cases.values()]
        eligible = [(a, b) for a, b in pairs if a["passed"] and b["passed"]]
        reports[arm] = {
            "quality_regressions": [
                key
                for key, t in cases.items()
                if t[arm]["passed"] and not t["countersign"]["passed"]
            ],
            "both_passed": len(eligible),
            "median_delta_on_paired_passes": {
                k: statistics.median([b[k] - a[k] for a, b in eligible]) if eligible else None
                for k in MEASURES
            },
            "faster_without_extra_tokens_or_interruptions": sum(
                b["seconds"] < a["seconds"]
                and b["tokens"] <= a["tokens"]
                and b["interruptions"] <= a["interruptions"]
                for a, b in eligible
            ),
        }
    return {"cases": len(cases), "totals_including_failures": metrics, "paired_vs": reports}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    try:
        lines = args.results.read_text("utf-8-sig").splitlines()
        print(json.dumps(score([json.loads(x) for x in lines if x.strip()]), indent=2))
    except (ValueError, OSError, OverflowError, TypeError) as exc:
        parser.error(str(exc))
