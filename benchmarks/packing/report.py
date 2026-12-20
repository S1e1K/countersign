"""Verify the anonymized experiment table and recompute the summaries. Offline."""

from __future__ import annotations

from collections import defaultdict
import csv
import json
from pathlib import Path
from statistics import median

INSTALL = ("solo", "superpowers", "countersign")
DIRECT = ("ceiling-1", "ceiling-3")
ARMS = {"installed": INSTALL, "direct": DIRECT, "single-load": INSTALL[1:]}
METRICS = (
    "position",
    "pair",
    "passed",
    "hits",
    "checks",
    "agents",
    "steps",
    "followups",
    "ms",
    "input",
    "cached",
    "output",
    "tokens",
)


def require(value):
    if not value:
        raise ValueError("Missing, duplicate or inconsistent measurement")


def read(path):
    rows = []
    index = defaultdict(set)
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            require(
                set(row)
                == {
                    "interface",
                    "arm",
                    "stage",
                    "accepted_ms",
                    "workflow_read",
                    "later_input",
                    *METRICS,
                }
            )
            ui, tag, stage = row["interface"], row["arm"], row["stage"]
            require(ui in ARMS and tag in ARMS[ui] and stage in ("A", "B", "C"))
            for key in METRICS:
                row[key] = int(row[key])
                require(row[key] >= 0)
            require(row["ms"] > 0 and 1 <= row["agents"] <= row["steps"] and row["tokens"] > 0)
            require(row["tokens"] == row["input"] + row["output"] and row["cached"] <= row["input"])
            require(row["checks"] == 27 and row["hits"] <= 27 and row["passed"] in (0, 1))
            require(not row["passed"] or row["hits"] == row["checks"])
            if ui == "direct":
                require(
                    not row["later_input"]
                    and not row["workflow_read"]
                    and row["steps"] == row["agents"]
                )
                row["accepted_ms"] = int(row["accepted_ms"])
                require(row["accepted_ms"] >= row["ms"] and row["agents"] <= int(tag[-1]))
            else:
                require(0 <= int(row["later_input"]) <= row["input"])
                require(row["accepted_ms"] == "")
                require(row["workflow_read"] in ("0", "1") and row["agents"] <= 4)
                require(tag != "solo" or (row["agents"] == 1 and row["workflow_read"] == "0"))
                require(ui != "single-load" or row["workflow_read"] == "0")
            require(row["pair"] in (1, 2, 3) and 1 <= row["position"] <= len(ARMS[ui]))
            ids = index[ui, stage, row["pair"]]
            require(tag not in ids and row["position"] not in ids)
            ids.update([tag, row["position"]])
            rows.append(row)
    require(len(rows) == 63 and len(index) == 27)
    return rows


def summarize(rows):
    require(rows)
    return {
        "deliveries": len(rows),
        "passed": sum(x["passed"] for x in rows),
        "multi_actor": sum(x["agents"] > 1 for x in rows),
        "median_ms": median(x["ms"] for x in rows),
        "median_tokens": median(x["tokens"] for x in rows),
        "sum_ms": sum(x["ms"] for x in rows),
        "sum_tokens": sum(x["tokens"] for x in rows),
        "uncached_input_plus_output": sum(x["tokens"] - x["cached"] for x in rows),
        "followups": sum(x["followups"] for x in rows),
    }


def pairs(rows):
    """Compare paired trials without discarding failures from the aggregate."""
    groups = defaultdict(dict)
    for r in rows:
        groups[r["stage"], r["pair"]][r["arm"]] = r
    signs = {}
    for metric in ("ms", "tokens"):
        changes = []
        for trial in groups.values():
            x, y = trial["countersign"], trial["superpowers"]
            if x["passed"] and y["passed"]:
                changes.append(x[metric] - y[metric])
        signs[metric] = {
            "both_passed": len(changes),
            "lower": sum(x < 0 for x in changes),
            "tied": changes.count(0),
            "median_delta": median(changes) if changes else None,
        }
    return signs


def report(rows):
    primary = {
        a: [x for x in rows if x["interface"] == "single-load" and x["arm"] == a]
        for a in INSTALL[1:]
    }
    by_arm = {
        a: [x for x in rows if x["interface"] != "single-load" and x["arm"] == a]
        for a in INSTALL + DIRECT
    }
    single = [
        {(r["stage"], r["pair"]) for r in by_arm[a] if r["agents"] == 1}
        for a in ("superpowers", "countersign")
    ]
    paired = single[0] & single[1]
    sensitivity = (
        {
            a: summarize([r for r in by_arm[a] if (r["stage"], r["pair"]) in paired])
            for a in ("superpowers", "countersign")
        }
        if paired
        else {}
    )
    chains = {}
    for a in DIRECT:

        def totals(metric):
            return [sum(r[metric] for r in by_arm[a] if r["pair"] == p) for p in range(1, 4)]

        chains[a] = {
            "median_accepted_ms": median(totals("accepted_ms")),
            "median_tokens": median(totals("tokens")),
            "by_stage": {s: summarize([r for r in by_arm[a] if r["stage"] == s]) for s in "ABC"},
        }
    single_primary = set.intersection(
        *({(r["stage"], r["pair"]) for r in rs if r["agents"] == 1} for rs in primary.values())
    )
    same_loading = {
        (r["stage"], r["pair"]) for r in by_arm["superpowers"] if r["workflow_read"] == "1"
    }
    return {
        "single_load": {a: summarize(primary[a]) for a in INSTALL[1:]},
        "single_load_paired": pairs(primary["superpowers"] + primary["countersign"]),
        "single_load_no_helper": {
            a: summarize([r for r in rs if (r["stage"], r["pair"]) in single_primary])
            for a, rs in primary.items()
        }
        if single_primary
        else {},
        "installed": {a: summarize(by_arm[a]) for a in INSTALL},
        "installed_literal_read_only": {
            a: summarize([r for r in by_arm[a] if (r["stage"], r["pair"]) in same_loading])
            for a in INSTALL[1:]
        },
        "matched_no_helper": sensitivity,
        "direct_chains": chains,
    }


def live(path):
    with path.open(encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f))
    require(len(rows) == 6)
    for r in rows:
        require(
            set(r)
            == {
                "arm",
                "pair",
                "position",
                "inflight",
                "updated_ms",
                "ms",
                "hits",
                "checks",
                "passed",
                "calls",
                "stale_ignored",
                "input",
                "cached",
                "output",
                "tokens",
            }
        )
        if r["passed"] == "1":
            require(
                (r["calls"], r["stale_ignored"])
                == (("4", "1") if r["arm"] == "refresh" else ("6", "0"))
            )
            require(int(r["tokens"]) > 0)
    summary = {}
    for i in ("1", "2", "3"):
        require({r["position"] for r in rows if r["pair"] == i} == {"1", "2"})
    for arm in ("refresh", "restart"):
        group = [r for r in rows if r["arm"] == arm]
        require(len(group) == 3 and {r["pair"] for r in group} == {"1", "2", "3"})
        for r in group:
            require(
                all(int(v) >= 0 for k, v in r.items() if k != "arm")
                and int(r["calls"]) > 0
                and int(r["stale_ignored"]) <= int(r["calls"])
            )
            require(0 < int(r["updated_ms"]) < int(r["ms"]) and int(r["inflight"]) == 3)
            require(
                int(r["input"]) + int(r["output"]) == int(r["tokens"])
                and int(r["cached"]) <= int(r["input"])
            )
            require(int(r["checks"]) == 26 and int(r["hits"]) <= 26)
            require(r["passed"] in ("0", "1") and (not int(r["passed"]) or int(r["hits"]) == 26))
        summary[arm] = {
            k: median(int(r[k]) for r in group) for k in ("calls", "ms", "tokens", "stale_ignored")
        }
        summary[arm]["passed"] = sum(int(r["passed"]) for r in group)
    return summary


if __name__ == "__main__":
    result = report(read(Path(__file__).with_name("measurements.csv")))
    result["mid_order_correction"] = live(Path(__file__).with_name("refresh.csv"))
    print(json.dumps(result, indent=2))
