"""Replay the public direct trials through the skill's preference rule. No model calls."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from report import read

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "skills" / "countersign" / "scripts"))
import experience  # noqa: E402


def replay(data):
    result = {}
    for policy in ("latency", "tokens", "balanced", "both"):
        plan = {}
        for stage in "ABC":
            records = [
                {
                    "run": f"{stage}-{r['arm']}-{r['pair']}",
                    "input": stage,
                    "workers": r["agents"],
                    "ok": bool(r["passed"]),
                    "ms": r["accepted_ms"],
                    "tokens": r["tokens"],
                }
                for r in data
                if r["interface"] == "direct" and r["stage"] == stage
            ]
            # Only one depot changes at B. Both ceilings used one writer.
            cap = 1 if stage == "B" else 3
            plan[stage] = experience.compare(records, cap, policy)["workers"]
        result[policy] = plan
    return result


if __name__ == "__main__":
    rows = read(HERE / "measurements.csv")
    print(json.dumps(replay(rows), indent=2))
