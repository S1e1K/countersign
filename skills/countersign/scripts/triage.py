"""Local evidence triage and paired routing replay. No dispatch or release authority."""

from collections import Counter
from fractions import Fraction
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
import re

from rules import digest, need, safe_id


def fields(row, keys):
    need(type(row) is dict and set(row) == set(keys.split()), "Check the input fields")


def integer(n, lo=0):
    need(type(n) is int and lo <= n <= 10**9, "Invalid cost, budget or priority")
    return n


def subset(items, units, empty=False):
    need(type(items) is list and (empty or items), "Expected a list of unit IDs")
    need(all(safe_id(key) in units for key in items), "Unknown unit")
    need(len(items) == len(set(items)), "Duplicate unit")
    return items


def setup(board):
    fields(board, "project units evidence probes")
    project = safe_id(board["project"])
    units = board["units"]
    need(type(units) is dict and 1 <= len(units) <= 512, "Expected 1 to 512 units")
    graph = {}
    for name, unit in units.items():
        safe_id(name)
        fields(unit, "owner version needs priority")
        safe_id(unit["owner"])
        safe_id(unit["version"])
        integer(unit["priority"], 1)
        graph[name] = sorted(subset(unit["needs"], units, True))
    stamps = {}
    try:
        for name in TopologicalSorter(graph).static_order():
            parents = {key: stamps[key] for key in graph[name]}
            stamps[name] = digest([project, name, units[name]["version"], parents])
    except CycleError:
        raise ValueError("Resolve circular prerequisites first") from None
    return units, graph, stamps


def independent(actor, kind, owner):
    safe_id(actor)
    need(kind in ("program", "reviewer"), "Unknown check type")
    return kind == "program" or actor != owner


def triage(board, budget=None, owner=None):
    """Propose at most one additional check, then re-evaluate on its actual result."""
    units, graph, stamps = setup(board)
    if budget is not None:
        integer(budget)
    if owner is not None:
        safe_id(owner)
        need(any(u["owner"] == owner for u in units.values()), "Unknown owner")
    records, probes = board["evidence"], board["probes"]
    need(type(records) is list and len(records) <= 4096, "Expected a list of evidence")
    need(type(probes) is dict and len(probes) <= 256, "Expected a map of probes")
    events = {key: set() for key in units}
    rejected = Counter()
    attempted = set()
    for row in records:
        fields(row, "unit stamp actor kind result source")
        key = safe_id(row["unit"])
        need(key in units, "Evidence refers to an unknown unit")
        safe_id(row["source"])
        valid = independent(row["actor"], row["kind"], units[key]["owner"])
        verdict = row["result"]
        need(verdict in ("pass", "fail", "missing"), "Unknown observation")
        mark = row["stamp"]
        need(type(mark) is str and re.fullmatch("[0-9a-f]{64}", mark), "Invalid stamp")
        if mark != stamps[key]:
            rejected["stale"] += 1
        elif verdict == "missing":
            rejected["missing"] += 1
        elif not valid and verdict == "pass":
            rejected["self_pass"] += 1
        else:
            # A writer's own failure is actionable even though self-approval is insufficient.
            events[key].add(verdict)
            attempted.add((row["source"], key))
    state = {}
    for key in stamps:
        hits = events[key]
        if len(hits) > 1:
            state[key] = "disputed"
        elif "fail" in hits:
            state[key] = "repair"
        elif any(state[parent] != "retain" for parent in graph[key]):
            state[key] = "waiting"
        else:
            state[key] = "retain" if "pass" in hits else "open"
    pending = {k for k, v in state.items() if v in ("open", "disputed")}
    options = []
    available = set()
    affordable = set()
    for name, probe in probes.items():
        safe_id(name)
        fields(probe, "actor kind covers cost")
        actor, kind = probe["actor"], probe["kind"]
        cost = integer(probe["cost"], 1)
        covers = subset(probe["covers"], units)
        eligible = [k for k in covers if independent(actor, kind, units[k]["owner"])]
        # A single reader must be independent for every unit in its proposed scope.
        if len(covers) != len(eligible):
            continue
        useful = sorted(k for k in pending.intersection(eligible) if (name, k) not in attempted)
        available.update(useful)
        if not useful or (budget is not None and cost > budget):
            continue
        affordable.update(useful)
        value = sum(units[k]["priority"] for k in useful)
        # Stable tie break. One step, no claim of an optimal multistep plan.
        options.append((-Fraction(value, cost), cost, kind != "program", name, useful, value))
    if owner is not None:
        return {"owner": owner, "units": {k: state[k] for k in state if units[k]["owner"] == owner}}
    choice = None
    if options:
        _, cost, _, name, useful, value = min(options)
        choice = dict(probe=name, cost=cost, adds=useful, priority=value)
    return dict(
        states=state,
        stamps=stamps,
        repairs={k: units[k]["owner"] for k in state if state[k] == "repair"},
        discounted=dict(rejected),
        next_check=choice,
        no_new_probe=sorted(pending - available),
        over_budget=sorted(available - affordable),
        unresolved=sum(v != "retain" for v in state.values()),
    )


def outcomes(rows):
    """Point-identified gains for observed differences and bounds for unobserved ones."""
    counts = Counter()
    lo = hi = 0
    for row in rows:
        fields(row, "left right solo split")
        left, right, solo, split = (row[k] for k in ("left", "right", "solo", "split"))
        need(type(left) is bool and type(right) is bool, "Routing decisions must be boolean")
        need(all(v is None or type(v) is bool for v in (solo, split)), "Use boolean or null")
        counts["left"] += left
        counts["right"] += right
        counts["changed"] += left != right
        if solo is None or split is None:
            counts["incomplete"] += 1
        elif solo != split:
            counts["split_better" if split else "solo_better"] += 1
            if not left and not right and split:
                counts["both_missed"] += 1
            if left and right and solo:
                counts["both_harmed"] += 1
        for side, route in (("a", left), ("b", right)):
            used = split if route else solo
            counts[side + "_missing"] += used is None
            counts[side + "_passed"] += used is True
            counts[side + "_rescued"] += route and solo is False and split is True
            counts[side + "_harmed"] += route and solo is True and split is False
        if left != right:
            counts["changed_unknown"] += solo is None or split is None
            possibilities = [(int(left) - int(right)) * (b - a)
                             for a in (range(2) if solo is None else [int(solo)])
                             for b in (range(2) if split is None else [int(split)])]
            lo += min(possibilities)
            hi += max(possibilities)
    need(counts["left"] == counts["right"], "Match slot counts inside each group")
    def side(code):
        return dict(passed=None if counts[code+"_missing"] else counts[code+"_passed"],
                    missing=counts[code+"_missing"], observed_rescues=counts[code+"_rescued"],
                    observed_regressions=counts[code+"_harmed"])
    return dict(n=len(rows), slots=counts["left"], changed=counts["changed"],
                missing_pairs=counts["incomplete"], missing_changes=counts["changed_unknown"],
                left=side("a"), right=side("b"), left_minus_right=[lo, hi],
                per_100=[100 * lo / len(rows), 100 * hi / len(rows)],
                observed_solo_better=counts["solo_better"], observed_split_better=counts["split_better"],
                observed_both_missed=counts["both_missed"], observed_both_harmed=counts["both_harmed"])


def replay(data):
    fields(data, "groups")
    groups = data["groups"]
    need(type(groups) is dict and 1 <= len(groups) <= 256, "Expected paired groups")
    result = {}
    all_rows = []
    for name, cases in groups.items():
        safe_id(name)
        need(type(cases) is dict and cases, "Expected cases per group")
        for key in cases:
            safe_id(key)
        result[name] = outcomes(list(cases.values()))
        all_rows.extend(cases.values())
    return {"groups": result, "pooled_by_case": outcomes(all_rows)}


def commands(cli):
    t = cli.add_parser("triage", help="Find unresolved work and the next independent check")
    t.add_argument("board", type=Path)
    t.add_argument("--budget", type=int)
    t.add_argument("--owner")
    r = cli.add_parser("replay", help="Compare two equal-slot allocations on the same cases")
    r.add_argument("board", type=Path)
