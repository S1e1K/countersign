"""Recalculate medians and denominators from the published per-run record."""

from collections import defaultdict
import csv
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent


def summarize(rows):
    groups = defaultdict(list)
    seen = set()
    for row in rows:
        if row["id"] in seen:
            raise ValueError("Repeated run")
        seen.add(row["id"])
        groups[row["lane"], row["arm"]].append(row)
        first, later, inp, out, cached, total, fresh = (
            int(row[key])
            for key in (
                "first_input",
                "later_input",
                "input_tokens",
                "output_tokens",
                "cached_input_tokens",
                "total_tokens",
                "noncached_total",
            )
        )
        if not (
            0 <= cached <= inp
            and min(first, later, out) >= 0
            and first + later == inp
            and inp + out == total
            and total - cached == fresh
        ):
            raise ValueError("Inconsistent counts in " + row["id"])
    recap = {}
    for (lane, arm), runs in sorted(groups.items()):

        def total(key):
            return sum(int(r[key]) for r in runs)

        report = {
            "n": len(runs),
            "passed": sum(r["passed"] == "True" for r in runs),
            "median_seconds": median(float(r["seconds"]) for r in runs),
            "median_tokens": median(int(r["total_tokens"]) for r in runs),
            "median_uncached_plus_output": median(int(r["noncached_total"]) for r in runs),
            "input_sum": total("input_tokens"),
            "tokens_sum": total("total_tokens"),
        }
        if lane == "F":
            report.update(
                decisions=total("decisions"), verified=total("verified"), questions=total("out_of")
            )
        else:
            report.update(
                detected=total("mutants"), scored=total("scored"), omitted=total("omitted")
            )
            if all(r["adjusted_mutants"] for r in runs):
                report["secondary_detected"] = total("adjusted_mutants")
        recap[lane + "/" + arm] = report
    return recap


if __name__ == "__main__":
    with (HERE / "results.csv").open(encoding="utf8", newline="") as f:
        print(json.dumps(summarize(csv.DictReader(f)), indent=2))
