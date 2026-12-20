"""Attribute accepted outcomes separately from model usage. Local, no session access."""

import argparse
import json
import math
from collections import Counter
from fractions import Fraction
from pathlib import Path

from rules import need, read, safe_id

TOKEN_FIELDS = {"input", "cached", "output", "reasoning"}
KINDS = {
    "assignment",
    "return",
    "question",
    "revision",
    "relay",
    "repeat",
    "status",
    "user_request",
}


def share(x, total):
    return round(100 * float(x / total), 2) if total else None


def number(x):
    return type(x) in (int, float) and 0 <= x < 10**15 and math.isfinite(x)


def usage(row):
    need(
        isinstance(row, dict) and set(row) == TOKEN_FIELDS | {"spans"},
        "Expected token counts and spans",
    )
    for k in TOKEN_FIELDS:
        n = row[k]
        need(
            n is None or (type(n) is int and 0 <= n < 10**15),
            "Use nonnegative integer token counts or null",
        )
    src, cached, out, reasoning = (row[k] for k in ("input", "cached", "output", "reasoning"))
    if cached is not None:
        need(src is not None and cached <= src, "Cached tokens are part of input")
    if reasoning is not None:
        need(out is not None and reasoning <= out, "Reasoning tokens are part of output")
    total = src + out if src is not None and out is not None else None
    return {
        **{k: row[k] for k in sorted(TOKEN_FIELDS)},
        "tokens": total,
        "uncached_input": src - cached if cached is not None else None,
        "uncached_plus_output": total - cached
        if total is not None and cached is not None
        else None,
    }


def overlap(actors, duration):
    events = Counter()
    seconds = {}
    for name, row in actors.items():
        spans = row["spans"]
        if spans is None:
            seconds[name] = None
            continue
        need(isinstance(spans, list) and spans, "Supply ordered time spans or null")
        previous = value = 0
        for pair in spans:
            need(isinstance(pair, list) and len(pair) == 2, "Expected a start and end")
            a, b = pair
            need(
                number(a) and number(b) and previous <= a < b <= duration,
                "Invalid or overlapping spans for one actor",
            )
            value += b - a
            previous = b
            events[a] += 1
            events[b] -= 1
        seconds[name] = round(value, 4)
    if None in seconds.values():
        return seconds, None, None
    active = peak = elapsed = previous = 0
    for t in sorted(events):
        if active >= 2:
            elapsed += t - previous
        active += events[t]
        peak = max(peak, active)
        previous = t
    return seconds, peak, round(elapsed, 4)


def handoff_clock(actors, lead, duration, target=None):
    """Partition time on the wall. Do not sum concurrent spans or label them idle."""
    helpers = [row["spans"] for name, row in actors.items() if name != lead]
    if not helpers or any(spans is None for spans in helpers):
        return None
    windows = sorted(pair for spans in helpers for pair in spans)
    first = end = windows[0][0]
    covered = 0
    for start, stop in windows:
        covered += max(0, stop - max(start, end))
        end = max(end, stop)
    item = {
        "before_first_seconds": round(first, 4),
        "start_spread_seconds": round(max(spans[0][0] for spans in helpers) - first, 4),
        "with_helpers_seconds": round(covered, 4),
        "between_seconds": round(max(0, end - first - covered), 4),
        "after_last_seconds": round(duration - end, 4),
    }
    if target is not None:
        # If all non-helper intervals are held fixed, this is what remains for parallel work.
        item.update(
            target_seconds=target,
            margin_seconds=round(target - duration, 4),
            window_budget_seconds=round(target - (duration - covered), 4),
        )
    return item


def audit(data, target=None):
    need(target is None or (number(target) and target > 0), "Invalid time target")
    need(
        isinstance(data, dict) and set(data) == {"lead", "seconds", "actors", "messages", "checks"},
        "Expected lead, seconds, actors, messages and checks",
    )
    actors = data["actors"]
    lead = safe_id(data["lead"])
    duration = data["seconds"]
    need(number(duration) and duration > 0, "Provide a positive measured duration")
    need(
        isinstance(actors, dict) and lead in actors and len(actors) <= 64,
        "Unknown lead or invalid actor set",
    )
    detail = {safe_id(name): usage(row) for name, row in actors.items()}
    totals = {}
    for key in detail[lead]:
        values = [row[key] for row in detail.values()]
        totals[key] = sum(values) if None not in values else None
    seconds, peak, concurrent = overlap(actors, duration)
    checks = data["checks"]
    need(isinstance(checks, dict) and checks, "Provide independent checks")
    gained = passed = unassigned = 0
    lost = []
    credit = Counter()
    impacts = Counter()
    for name, row in checks.items():
        need(
            isinstance(name, str)
            and name.strip()
            and isinstance(row, dict)
            and set(row) == {"before", "after", "lost_without"},
            "Invalid check",
        )
        pre, post, missing = row["before"], row["after"], row["lost_without"]
        need(type(pre) is bool and type(post) is bool, "Use boolean outcomes")
        need(
            isinstance(missing, list)
            and all(isinstance(a, str) and a in actors for a in missing)
            and len(set(missing)) == len(missing),
            "List each known contributor at most once",
        )
        need(post or not missing, "Failed checks cannot be lost again")
        passed += int(post)
        if pre and not post:
            lost.append(name)
        if post and not pre:
            gained += 1
            if not missing:
                unassigned += 1
            for actor in missing:
                credit[actor] += Fraction(1, len(missing))
                impacts[actor] += 1
    for name, row in detail.items():
        row.update(
            span_seconds=seconds[name],
            token_share_pct=share(row["tokens"], totals["tokens"]) if totals["tokens"] else None,
            lost_gains=impacts[name],
            credited_gains=round(float(credit[name]), 6),
            gain_share_pct=share(credit[name], gained),
        )
    msgs = data["messages"]
    need(
        msgs is None
        or (
            isinstance(msgs, dict)
            and set(msgs) <= KINDS
            and all(type(n) is int and n >= 0 for n in msgs.values())
        ),
        "Invalid message counts",
    )
    return {
        "lead": lead,
        "seconds": duration,
        "usage": totals,
        "actors": detail,
        "peak_participants": peak,
        "overlap_seconds": concurrent,
        "handoff_clock": handoff_clock(actors, lead, duration, target),
        "messages": msgs,
        "checks": {
            "passed": passed,
            "total": len(checks),
            "gained": gained,
            "regressions": sorted(lost),
            "unattributed": unassigned,
            "unattributed_pct": share(unassigned, gained),
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument(
        "--target-seconds",
        type=float,
        help="Optional matched baseline or deadline for the helper time window",
    )
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                audit(read(args.record, 2_000_000), args.target_seconds),
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
        )
    except (OSError, TypeError, ValueError, OverflowError, RecursionError) as exc:
        parser.error(str(exc))
