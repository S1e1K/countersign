"""Replay additional checks against labeled cases. Reads local data and never approves work."""

import argparse
import sys
from collections import Counter
import json
import math
from pathlib import Path
from statistics import median

# Isolated Python omits the script directory. Resolve only this trusted installation.
if __name__ == "__main__" and (sys.flags.isolated or getattr(sys.flags, "safe_path", False)):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from rules import need, read, safe_id


def fields(row, names):
    need(type(row) is dict and set(row) == set(names.split()), "Unexpected or missing field")


def number_list(values, integer=False):
    if values is None:
        return None
    need(type(values) is list and 0 < len(values) <= 10000, "Supply measurements or null")
    need(
        all(
            type(x) in ((int,) if integer else (float, int))
            and 0 <= x < 10**15
            and math.isfinite(x)
            for x in values
        ),
        "Expected nonnegative measurements",
    )
    return {
        "n": len(values),
        "median": median(values),
        "p90": sorted(values)[math.ceil(0.9 * len(values)) - 1],
    }


def decision(value):
    need(value in ("pass", "flag", "missing"), "Expected pass, flag or missing")
    return value


def measure(data):
    fields(data, "author cases options")
    author = safe_id(data["author"])
    cases, options = data["cases"], data["options"]
    need(type(cases) is dict and 1 <= len(cases) <= 4096, "Expected labeled cases")
    need(type(options) is dict and 1 <= len(options) <= 64, "Expected additional checks")
    bad, good, blocked, missing, groups = set(), set(), set(), set(), set()
    for key, row in cases.items():
        safe_id(key)
        fields(row, "group truth baseline")
        groups.add(safe_id(row["group"]))
        need(row["truth"] in ("fault", "valid"), "Adjudicate cases independently first")
        (bad if row["truth"] == "fault" else good).add(key)
        label = decision(row["baseline"])
        if label == "flag":
            blocked.add(key)
        if label == "missing":
            missing.add(key)

    eligible = set(cases) - blocked - missing
    open_faults = bad & eligible
    open_valid = good & eligible
    report = {}
    gains = {}
    missing_counts = Counter()
    for name, option in options.items():
        safe_id(name)
        fields(option, "kind actor outcomes seconds tokens")
        kind, actor = option["kind"], safe_id(option["actor"])
        need(kind in ("program", "reviewer", "author"), "Unexpected option kind")
        if kind == "author":
            need(actor == author, "Author id mismatch")
        if kind == "reviewer":
            need(actor != author, "An author cannot count as an independent reviewer")
        outcomes = option["outcomes"]
        need(type(outcomes) is dict and set(outcomes) == set(cases), "Use identical cases")
        flags = {k for k, value in outcomes.items() if decision(value) == "flag"}
        gaps = {k for k, v in outcomes.items() if v == "missing"}
        missing_counts.update(gaps & open_faults)
        caught = open_faults & flags
        gains[name] = caught
        false_alarms = open_valid & flags
        risks = set()
        if missing or gaps:
            risks.add("incomplete")
        if not good or not bad:
            risks.add("missing-control-class")
        if not open_valid:
            risks.add("no-valid-case-reached")
        if not open_faults:
            risks.add("no-escaped-fault-reached")
        if good & blocked:
            risks.add("check-baseline")
        if false_alarms:
            risks.add("new-false-alarm")
        if len(groups) == 1:
            risks.add("one-task-group")
        if not caught:
            risks.add("no-added-detection")
        if option["seconds"] is None or option["tokens"] is None:
            risks.add("unknown-cost")
        report[name] = {
            "kind": kind,
            "actor": actor,
            "additional_detections": sorted(caught),
            "groups_with_gain": sorted({cases[k]["group"] for k in caught}),
            "redundant_detections": len(flags & bad & blocked),
            "new_false_alarms": sorted(false_alarms),
            "repeats_false_alarm": sorted(good & blocked & flags),
            "disputes_false_alarm": sorted((good & blocked) - flags - gaps),
            "still_missed": sorted(open_faults - flags - gaps),
            "unresolved": sorted(missing | (eligible & gaps)),
            "missing_results": sorted(gaps),
            "seconds": number_list(option["seconds"]),
            "tokens": number_list(option["tokens"], integer=True),
            "cautions": sorted(risks),
        }

    hits = Counter(k for s in gains.values() for k in s)
    incomplete = set(missing_counts)
    absent = {k for k, n in missing_counts.items() if n == len(options)}
    for name, row in report.items():
        row["only_observed_here"] = sorted(
            k for k in gains[name] if hits[k] == 1 and k not in incomplete and len(options) > 1
        )
    return {
        "groups": len(groups),
        "baseline": {
            "faults": len(bad),
            "valid": len(good),
            "caught": len(blocked & bad),
            "escaped": sorted(open_faults),
            "false_alarms": sorted(blocked & good),
            "missing": sorted(missing),
            "valid_reaching_review": len(open_valid),
        },
        "options": report,
        "no_option_detected": sorted(open_faults - set(hits) - incomplete),
        "all_options_missing": sorted(absent),
        "partial_comparisons": sorted(incomplete - absent),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    try:
        args = parser.parse_args()
        print(json.dumps(measure(read(args.record, 8000000)), indent=2, allow_nan=False))
    except (ValueError, TypeError, OSError, RecursionError, OverflowError) as error:
        parser.error(str(error) if type(error) is ValueError else "Invalid review record")
