"""Score paired trials. Never turns synthetic packet sizes into billing estimates."""

import argparse
import sys
import json
import math
import statistics
from pathlib import Path

# Isolated Python omits the script directory. Resolve only this trusted installation.
if __name__ == "__main__" and (sys.flags.isolated or getattr(sys.flags, "safe_path", False)):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from rules import decode, link, need

ARMS = ("solo", "reference", "countersign")
MEASURES = ("seconds", "tokens", "interruptions", "revisions", "handoff_bytes")


def load_trials(path):
    need(
        not link(path) and path.is_file() and path.stat().st_size <= 4_000_000,
        "Supply a local JSONL file up to 4 MB",
    )
    return [decode(line) for line in path.read_text("utf-8-sig").splitlines() if line.strip()]


def validate(rows, allow_pair=False):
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
            if k == "handoff_bytes" and x is None:
                continue
            if (
                type(x) not in (float, int)
                or not 0 <= x < 10**15
                or not math.isfinite(x)
                or (k != "seconds" and type(x) is not int)
            ):
                raise ValueError("Expected finite nonnegative measurements")
        if row["seconds"] <= 0 or row["tokens"] <= 0:
            raise ValueError("Measure total elapsed time and tokens for every arm")
        group = cases.setdefault(case, {})
        if row["arm"] in group:
            raise ValueError("Duplicate arm in case")
        group[row["arm"]] = row
    expected = set(ARMS)
    if allow_pair and all("reference" not in t for t in cases.values()):
        expected.remove("reference")
    if not cases or any(set(t) != expected for t in cases.values()):
        raise ValueError("Each case requires solo, reference and countersign")
    return cases


def score(rows, allow_pair=False):
    cases = validate(rows, allow_pair)
    arms = tuple(a for a in ARMS if a in next(iter(cases.values())))
    metrics = {
        arm: {
            "passed": sum(t[arm]["passed"] for t in cases.values()),
            **{
                k: sum(t[arm][k] for t in cases.values())
                if all(t[arm][k] is not None for t in cases.values())
                else None
                for k in MEASURES
            },
        }
        for arm in arms
    }
    reports = {}
    for arm in arms[:-1]:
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
                k: statistics.median([b[k] - a[k] for a, b in eligible])
                if eligible and all(a[k] is not None and b[k] is not None for a, b in eligible)
                else None
                for k in MEASURES
            },
            "faster_without_extra_tokens_or_interruptions": sum(
                b["seconds"] < a["seconds"]
                and b["tokens"] <= a["tokens"]
                and b["interruptions"] <= a["interruptions"]
                for a, b in eligible
            ),
            "fewer_tokens_without_extra_time_or_interruptions": sum(
                b["tokens"] < a["tokens"]
                and b["seconds"] <= a["seconds"]
                and b["interruptions"] <= a["interruptions"]
                for a, b in eligible
            ),
        }
    return {
        "cases": len(cases),
        "totals_including_failures": metrics,
        "paired_vs": reports,
        "optional_delegation": policy(cases, metrics, reports["solo"]),
    }


def policy(cases, metrics, versus_solo):
    """Conservative default for repeated comparable tasks. Never starts workers."""
    reasons = []
    if len(cases) < 3 or versus_solo["both_passed"] < 3:
        reasons.append("need at least three matched successes")
    if versus_solo["quality_regressions"]:
        reasons.append("quality regression")
    if (
        2 * versus_solo["faster_without_extra_tokens_or_interruptions"]
        <= versus_solo["both_passed"]
    ):
        reasons.append("no majority of faster matched runs within budget")
    for metric in ("seconds", "tokens", "interruptions", "revisions"):
        if metrics["countersign"][metric] > metrics["solo"][metric]:
            reasons.append("higher total " + metric)
    return {"default": "solo" if reasons else "team", "reasons": reasons}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument(
        "--pair",
        action="store_true",
        help="allow matched solo and countersign runs without a reference",
    )
    args = parser.parse_args()
    try:
        print(json.dumps(score(load_trials(args.results), args.pair), indent=2, allow_nan=False))
    except (ValueError, OSError, OverflowError, TypeError, RecursionError) as exc:
        parser.error(str(exc))
