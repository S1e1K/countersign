"""Choose the smallest measured assignment for a repeat job. Offline, advisory only."""

import argparse
import sys
from collections import Counter
import json
from pathlib import Path
from statistics import median

# Isolated Python omits the script directory. Resolve only this trusted installation.
if __name__ == "__main__" and (sys.flags.isolated or getattr(sys.flags, "safe_path", False)):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from experience import against_controls
from rules import FILE, RESERVED, need, read, safe_id

FIELDS = {
    "receipt",
    "accepted",
    "valid_clock",
    "elapsed_ms",
    "setup_ms",
    "arrivals_ms",
    "tokens",
    "interruptions",
    "revisions",
}


def count(n, positive=False):
    need(type(n) is int and int(positive) <= n < 10**15, "Expected a bounded count")
    return n


def fields(value, expected):
    need(isinstance(value, dict) and set(value) == expected, "Missing or unexpected fields")


def check_plans(plans, lead, controls=("solo",)):
    need(
        isinstance(plans, dict) and "solo" in plans and 1 <= len(plans) <= 32,
        "Supply one solo baseline and up to 31 alternatives",
    )
    need(set(controls) <= set(plans), "Unknown control")
    scopes = {}
    profiles = {}
    for label, writers in plans.items():
        safe_id(label)
        need(
            isinstance(writers, dict) and lead in writers and 1 <= len(writers) <= 32,
            "Each assignment needs the same working lead",
        )
        need(
            (label in controls) == (len(writers) == 1),
            "Each solo control must have exactly one writer",
        )
        files = {}
        for actor, assignment in writers.items():
            safe_id(actor)
            fields(assignment, {"profile", "owns"})
            profile = safe_id(assignment["profile"])
            need(
                profiles.setdefault(actor, profile) == profile,
                "Use distinct actor IDs for different access or effort profiles",
            )
            names = assignment["owns"]
            need(isinstance(names, list) and 1 <= len(names) <= 256, "Missing file scope")
            for f in names:
                need(
                    isinstance(f, str)
                    and FILE.fullmatch(f)
                    and not RESERVED.fullmatch(f.split(".")[0]),
                    "Invalid output file name",
                )
                need(f.casefold() not in files, "One writer per file")
                files[f.casefold()] = f
        scopes[label] = files
    need(all(files == scopes["solo"] for files in scopes.values()), "Different deliverables")


def validate(data, multiple=False):
    fields(
        data,
        {"lead", "plans", "trials"}
        | (
            {"solo_controls"}
            if multiple and isinstance(data, dict) and "solo_controls" in data
            else set()
        ),
    )
    extra = data.get("solo_controls", [])
    need(isinstance(extra, list) and len(extra) <= 31, "Invalid solo controls")
    controls = ["solo"] + [safe_id(k) for k in extra]
    need(len(controls) == len(set(controls)), "Duplicate solo control")
    lead, plans, trials = safe_id(data["lead"]), data["plans"], data["trials"]
    check_plans(plans, lead, controls)
    need(isinstance(trials, list) and 1 <= len(trials) <= 512, "Expected 1 to 512 pairs")
    pairs, receipts = set(), set()
    for pair in trials:
        fields(pair, {"id", "workload", "checks", "results"})
        key = safe_id(pair["id"])
        safe_id(pair["workload"])
        safe_id(pair["checks"])
        need(key not in pairs, "Duplicate pair")
        pairs.add(key)
        fields(pair["results"], set(plans))
        for label, row in pair["results"].items():
            fields(row, FIELDS)
            receipt = safe_id(row["receipt"])
            need(receipt not in receipts, "Duplicate observation")
            receipts.add(receipt)
            need(
                type(row["accepted"]) is bool and type(row["valid_clock"]) is bool,
                "Expected boolean acceptance and clock status",
            )
            elapsed = count(row["elapsed_ms"], True)
            for k in ("interruptions", "revisions"):
                count(row[k])
            if row["tokens"] is not None:
                count(row["tokens"], True)
            if row["setup_ms"] is not None:
                count(row["setup_ms"])
            arrivals = row["arrivals_ms"]
            need(
                isinstance(arrivals, dict) and set(arrivals) <= set(plans[label]),
                "Unknown writer or invalid arrivals",
            )
            if row["accepted"]:
                need(set(arrivals) == set(plans[label]), "Accepted without all contributors")
            for ms in arrivals.values():
                need(count(ms, True) <= elapsed, "A return follows verification")


def recommend(data, goal="balanced", ready=False):
    """Cohorts are supplied by the caller. Do not pool incompatible clients or tasks."""
    need(
        goal in ("balanced", "latency", "tokens", "both") and type(ready) is bool,
        "Invalid objective",
    )
    validate(data, multiple=goal == "both")
    plans = data["plans"]
    trials = data["trials"]
    size = len(trials)
    report = {}
    candidates = {}

    def elapsed(row):
        if not row["valid_clock"] or (not ready and row["setup_ms"] is None):
            return None
        return row["elapsed_ms"] + (0 if ready else row["setup_ms"])

    def rows_for(label):
        return [t["results"][label] for t in trials]

    def readings(rows):
        return [(elapsed(r), r["tokens"]) if r["accepted"] else (None, None) for r in rows]

    solo = rows_for("solo")
    controls = {"solo": solo, **{k: rows_for(k) for k in data.get("solo_controls", [])}}
    baseline = {name: readings(group) for name, group in controls.items()}
    for label in sorted(plans):
        rows = rows_for(label)
        reject = []
        totals = [elapsed(r) for r in rows]
        valid = all(t is not None for t in totals)
        complete = all(r["tokens"] is not None for r in rows)
        last = Counter()
        for row in rows:
            if row["accepted"] and row["valid_clock"]:
                finish = max(row["arrivals_ms"].values())
                last.update(k for k, ms in row["arrivals_ms"].items() if ms == finish)
        ratios = [
            elapsed(r) / elapsed(s)
            for r, s in zip(rows, solo)
            if r["accepted"] and s["accepted"] and elapsed(r) and elapsed(s)
        ]
        wins = sum(x < 0.95 for x in ratios)
        costs = [
            r["tokens"] / s["tokens"]
            for r, s in zip(rows, solo)
            if r["accepted"] and s["accepted"] and r["tokens"] and s["tokens"]
        ]
        cheaper = sum(x < 0.95 for x in costs)
        together = against_controls(readings(rows), baseline)
        total = sum(r["tokens"] for r in rows) if complete else None
        eligible = len(ratios) == size and size >= 3
        if label not in controls:
            if not eligible:
                reject.append("need three or more complete accepted pairs with valid timing")
            if any(not r["accepted"] for r in rows):
                reject.append("failed acceptance")
            if goal == "both" and not together["qualifies"]:
                reject.append("need repeatable paired savings in both time and tokens")
            if goal == "tokens":
                if len(costs) != size:
                    reject.append("incomplete token accounting or acceptance")
                elif (
                    3 * cheaper < 2 * size
                    or median(costs) >= 0.95
                    or total >= sum(s["tokens"] for s in solo)
                ):
                    reject.append("no repeatable token advantage over solo")
            elif eligible and (3 * wins < 2 * size or median(ratios) >= 0.95):
                reject.append("no repeatable time advantage over solo")
            for key in ("interruptions", "revisions"):
                if sum(r[key] for r in rows) > min(
                    sum(s[key] for s in base) for base in controls.values()
                ):
                    reject.append("more " + key)
            if goal == "balanced":
                if not complete or any(s["tokens"] is None for s in solo):
                    reject.append("incomplete token accounting")
                elif total > sum(s["tokens"] for s in solo):
                    reject.append("more total tokens")
            if not reject:
                candidates[label] = (
                    together["median_worse_ratio"]
                    if goal == "both"
                    else median(costs if goal == "tokens" else ratios)
                )
        report[label] = {
            "writers": len(plans[label]),
            "control": label in controls,
            "both": together,
            "accepted": sum(r["accepted"] for r in rows),
            "usable_pairs": len(ratios),
            "faster_by_over_five_percent": wins,
            "lower_tokens_by_over_five_percent": cheaper,
            "paired_median_token_ratio": round(median(costs), 5) if len(costs) == size else None,
            "median_ms": median(totals) if valid else None,
            "paired_median_ratio": round(median(ratios), 5) if ratios else None,
            "last_to_return": dict(sorted(last.items())),
            "tokens": total,
            "reasons": reject,
        }
    selected = "solo"
    if candidates:
        best = min(candidates.values())
        close = [k for k, v in candidates.items() if v <= best * 1.05]
        selected = min(close, key=lambda k: (len(plans[k]), candidates[k], k))
    distinct = len({(t["workload"], t["checks"]) for t in trials})
    return {
        "lead": data["lead"],
        "goal": goal,
        "clients_ready": ready,
        "pairs": size,
        "distinct_workload_check_pairs": distinct,
        "scope": "one repeated setting" if distinct == 1 else "supplied matched settings",
        "recommendation": selected,
        "assignment": plans[selected],
        "measured_team_advantage": selected != "solo",
        "all_token_totals_known": all(v["tokens"] is not None for v in report.values()),
        "routes": report,
    }


def quote(data, deadline_ms, token_limit=None, ready=False, profiles=None):
    """Cheapest historically feasible route, using complete delivery cost including setup.

    This is a worst-observed filter over matched runs, not a deadline guarantee.
    A request for a deadline explicitly permits trading extra tokens for lower latency.
    """
    validate(data)
    count(deadline_ms, True)
    if token_limit is not None:
        count(token_limit, True)
    need(type(ready) is bool, "Invalid readiness")
    rows = data["trials"]
    report, eligible = {}, []
    for name, plan in data["plans"].items():
        tests = [p["results"][name] for p in rows]
        reasons = []
        if len(tests) < 3:
            reasons.append("insufficient pairs")
        if profiles is not None and any(profiles.get(k) != v["profile"] for k, v in plan.items()):
            reasons.append("profile unavailable")
        if not all(t["accepted"] for t in tests):
            reasons.append("failed delivery")
        if any(
            t["interruptions"] > p["results"]["solo"]["interruptions"]
            or t["revisions"] > p["results"]["solo"]["revisions"]
            for t, p in zip(tests, rows)
        ):
            reasons.append("more interruptions or revisions")
        times = [
            t["elapsed_ms"] + (0 if ready else t["setup_ms"])
            for t in tests
            if t["valid_clock"] and (ready or t["setup_ms"] is not None)
        ]
        costs = [t["tokens"] for t in tests if t["tokens"] is not None]
        if len(times) != len(rows):
            reasons.append("unknown delivery time")
        if len(costs) != len(rows):
            reasons.append("unknown token cost")
        observed = len(times) == len(costs) == len(rows)
        if observed and max(times) > deadline_ms:
            reasons.append("outside time target")
        if observed and token_limit is not None and max(costs) > token_limit:
            reasons.append("outside token target")
        info = {
            "writers": len(plan),
            "passed": sum(t["accepted"] for t in tests),
            "median_ms": median(times) if len(times) == len(rows) else None,
            "slowest_ms": max(times) if len(times) == len(rows) else None,
            "median_tokens": median(costs) if len(costs) == len(rows) else None,
            "highest_tokens": max(costs) if len(costs) == len(rows) else None,
            "reasons": reasons,
        }
        report[name] = info
        if not reasons:
            eligible.append((max(costs), median(costs), len(plan), max(times), name))
    selected = min(eligible)[-1] if eligible else None
    base = report["solo"]
    for info in report.values():
        if all(x[k] is not None for x in (base, info) for k in ("median_ms", "median_tokens")):
            info["median_ms_saved"] = base["median_ms"] - info["median_ms"]
            info["median_extra_tokens"] = info["median_tokens"] - base["median_tokens"]
    return {
        "target_ms": deadline_ms,
        "target_tokens": token_limit,
        "basis": "worst observed accepted run, no guarantee",
        "pairs": len(rows),
        "distinct_workloads": len({r["workload"] for r in rows}),
        "lead": data["lead"],
        "recommendation": selected,
        "assignment": data["plans"].get(selected),
        "routes": report,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument(
        "--goal", choices=("balanced", "latency", "tokens", "both"), default="balanced"
    )
    parser.add_argument("--ready", action="store_true", help="clients are already open and ready")
    parser.add_argument("--deadline-ms", type=int)
    parser.add_argument("--plan-tokens", type=int)
    args = parser.parse_args()
    if args.goal == "both" and args.deadline_ms is not None:
        parser.error("Use --goal both without a deadline quote")
    try:
        data = read(args.input, 2_000_000)
        need(
            args.deadline_ms is not None or args.plan_tokens is None,
            "Use --plan-tokens with --deadline-ms",
        )
        result = (
            quote(data, args.deadline_ms, args.plan_tokens, args.ready)
            if args.deadline_ms is not None
            else recommend(data, args.goal, args.ready)
        )
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        parser.error(str(exc)[:200])
    print(json.dumps(result, sort_keys=True, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
