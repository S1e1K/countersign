"""Local selection from first-pass receipts. Never create extra calls for calibration."""

from __future__ import annotations

import re
from collections import defaultdict
from statistics import median

from rules import digest, encode, folder, link, need, read

WINDOW = 64


def keys(scope, client, effort, label, remaining):
    """Match scope, configuration and input scale. Within each pair require identical bytes."""
    exact = digest([scope, sorted(remaining)])
    contract = {k: v for k, v in scope.items() if k != "evidence"}
    lengths = {k: len(encode(v)).bit_length() for k, v in scope["evidence"].items()}
    group = digest(["direct-1", label, client, effort, contract, lengths, sorted(remaining)])
    return group, exact


def collect(project, group):
    """Bound the search to compact outcomes in one project. Do not open full records."""
    if not project.exists():
        return []
    entries = []
    for p in folder(project).iterdir():
        if not re.fullmatch("[a-f0-9]{32}", p.name) or link(p) or not p.is_dir():
            continue
        entries.append((p.stat().st_mtime_ns, p.name, p))
    rows = []
    for _, _, d in sorted(entries, reverse=True)[:WINDOW]:
        lead = d / "lead"
        if link(lead) or not lead.is_dir():
            continue
        path = lead / "outcome.json"
        if not path.exists():
            continue
        need(not link(path) and path.stat().st_nlink == 1, "Invalid outcome file")
        row = read(path, 3000)
        need(isinstance(row, dict) and row.get("run") == d.name, "Invalid local outcome")
        if row.get("group") == group:
            rows.append(row)
    return rows


def joint(pairs):
    """Only simultaneous, like-for-like improvements count. Inputs are already paired."""
    rows = list(pairs)
    return against_controls([(r[1], r[3]) for r in rows], {"solo": [(r[0], r[2]) for r in rows]})


def against_controls(team, controls):
    """Beat every solo policy in the same rounds. Never pool or re-pair controls."""
    n = len(team)
    need(controls and all(len(base) == n for base in controls.values()), "Unmatched controls")
    ratios, gaps = [], []
    for measured, *others in zip(team, *controls.values()):
        if not all(type(v) is int and v > 0 for row in (measured, *others) for v in row):
            continue
        # Each observed result must clear both bars. Minima are thresholds, not a fictitious run.
        bounds = [min(axis) for axis in zip(*others)]
        ratios.append(max(x / y for x, y in zip(measured, bounds)))
        gaps.append(tuple(max(0, x - (19 * y - 1) // 20) for x, y in zip(measured, bounds)))
    complete = len(gaps) == n and n > 0
    wins = gaps.count((0, 0))

    def lower(axis, aggregate):
        return complete and aggregate(row[axis] for row in team) < min(
            aggregate(row[axis] for row in base) for base in controls.values()
        )

    faster, cheaper = lower(0, sum), lower(1, sum)
    medians = lower(0, median) and lower(1, median)
    return {
        "controls": sorted(controls),
        "wins": wins,
        "time_only": sum(t == 0 and k > 0 for t, k in gaps),
        "tokens_only": sum(t > 0 and k == 0 for t, k in gaps),
        "neither": sum(t > 0 and k > 0 for t, k in gaps),
        "comparable": len(gaps),
        "median_ms_to_cut": median(t for t, k in gaps) if complete else None,
        "median_tokens_to_cut": median(k for t, k in gaps) if complete else None,
        "median_worse_ratio": round(median(ratios), 6) if complete else None,
        "lower_total_time": faster,
        "lower_total_tokens": cheaper,
        "lower_medians": medians,
        "qualifies": n >= 3 and faster and cheaper and medians and 3 * wins >= 2 * n,
    }


def compare(rows, cap, objective):
    """Use the newest solo and team outcomes per identical input. Unpaired losses stay visible."""
    need(objective in ("balanced", "latency", "tokens", "both"), "Unknown preference")
    tracks = defaultdict(lambda: defaultdict(list))
    seen = set()
    for r in rows:
        need(
            r["run"] not in seen
            and type(r["ok"]) is bool
            and type(r["workers"]) is int
            and 1 <= r["workers"] <= 4
            and type(r["ms"]) is int
            and r["ms"] > 0
            and (r["tokens"] is None or (type(r["tokens"]) is int and r["tokens"] >= 0)),
            "Invalid or duplicate outcome",
        )
        seen.add(r["run"])
        tracks[r["workers"]][r["input"]].append(r)
    report = {}
    candidates = {}
    for count in range(2, cap + 1):
        samples = tracks[count]
        pairs = [(single, team) for h in samples for single, team in zip(tracks[1][h], samples[h])]
        reasons = []
        if len(pairs) < 3:
            reasons.append("need three identical-input pairs")
        if any(not r["ok"] for sequence in samples.values() for r in sequence) or any(
            not s["ok"] for s, _ in pairs
        ):
            reasons.append("missing first-pass approval or failed checks")
        valid = all(s["tokens"] and t["tokens"] for s, t in pairs)
        if not valid:
            reasons.append("unknown usage")
        cost_base = sum(s["tokens"] or 0 for s, _ in pairs)
        cost_team = sum(t["tokens"] or 0 for _, t in pairs)
        times = [t["ms"] / s["ms"] for s, t in pairs]
        costs = [t["tokens"] / s["tokens"] for s, t in pairs] if valid else []
        together = joint(
            (s["ms"], t["ms"], s["tokens"], t["tokens"])
            if s["ok"] and t["ok"]
            else (None, None, None, None)
            for s, t in pairs
        )
        if objective == "both" and not together["qualifies"]:
            reasons.append("need repeatable paired savings in both time and tokens")
        primary = costs if objective == "tokens" else times
        if primary and (
            median(primary) >= 0.95 or 3 * sum(v < 0.95 for v in primary) < 2 * len(primary)
        ):
            reasons.append("no repeatable advantage on the requested measure")
        if (
            pairs
            and valid
            and (
                objective == "balanced"
                and cost_team > cost_base
                or objective == "tokens"
                and cost_team >= cost_base
            )
        ):
            reasons.append("total usage misses target")
        if not reasons:
            candidates[count] = (
                together["median_worse_ratio"] if objective == "both" else median(primary)
            )
        report[str(count)] = {
            "pairs": len(pairs),
            "both": together,
            "distinct_inputs": len({s["input"] for s, _ in pairs}),
            "median_time_ratio": round(median(times), 4) if times else None,
            "total_token_ratio": round(cost_team / cost_base, 4) if valid and cost_base else None,
            "reasons": reasons,
        }
    choice = 1
    if candidates:
        best = min(candidates.values())
        choice = min(k for k in candidates if candidates[k] <= best * 1.05)
    return {
        "workers": choice,
        "preference": objective,
        "observations": len(rows),
        "alternatives": report,
    }


def outcome(state):
    data = state["observation"]
    # A future repair may recover delivery, but does not turn this first pass into a win.
    ok = bool(
        data["review"]
        and state["accepted"]
        and state["accepted"]["review"] == data["review"]
        and len(state["metrics"]) == data["workers"]
        and not state.get("log")
    )
    return {k: v for k, v in data.items() if k != "review"} | {"run": state["run"], "ok": ok}
