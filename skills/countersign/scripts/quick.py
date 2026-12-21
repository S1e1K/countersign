"""Compile a bounded file request locally. Untrusted text can never choose clients or paths."""

from __future__ import annotations

import re
from time import monotonic
from pathlib import Path

import brief
import clients
import experience
import envelopes
import plan
import vault
import worker
from rules import clean, digest, encode, folder, link, make_private, need, read, safe_id

# Only a declaration, never a random filename from a paragraph or from an input.
DECLARATION = re.compile(
    r"(?:^|[.!?。！？;；])[ \t]*(?:outputs?\s*[:：]|deliverables?\s*[:：]|"
    r"i need exactly\s+|(?:输出文件|交付文件|输出)\s*[:：])",
    re.I | re.M,
)
SEPARATOR = re.compile(r"[,，、和及&]|\band\b", re.I)
ASSIGN = plan.DIRECT


def add_command(commands):
    p = commands.add_parser(
        "work", help="Prepare a plain-text file request. Local preview unless --client is set."
    )
    p.add_argument("--request", default="-", help="UTF-8 request file, or - for stdin")
    p.add_argument(
        "--inputs", type=Path, required=True, help="Dedicated folder of approved text files"
    )
    p.add_argument(
        "--out", action="append", help="Exact outputs, comma-separated. Overrides a declaration."
    )
    p.add_argument("--shared", action="append", help="Grant this source to every output group")
    p.add_argument(
        "--records", help="Select one JSON object key per output stem from FILE or FILE#/path"
    )
    p.add_argument("--packets", type=Path, help="Issue local task files to a new private folder")
    p.add_argument(
        "--compare",
        action="store_true",
        help="Offline comparison of permitted writer counts. No calls or writes.",
    )
    p.add_argument(
        "--max-extra-percent",
        type=int,
        metavar="N",
        help="Allow at most N percent more request bytes than one writer",
    )
    p.add_argument(
        "--same", action="append", help="Require matching JSON pointer across all new JSON files"
    )
    p.add_argument(
        "--workers",
        type=int,
        choices=range(1, 5),
        default=1,
        help="Writer ceiling, including the lead",
    )
    p.add_argument(
        "--prefer",
        choices=("latency", "tokens", "balanced", "both"),
        help="Choose within the ceiling from approved local pairs. With no evidence use one.",
    )
    p.add_argument(
        "--cohort", default="default", help="Use a new name after model or checking policy changes"
    )
    p.add_argument(
        "--preview", action="store_true", help="Check the selected client's plan offline"
    )
    p.add_argument("--client", choices=envelopes.CLIENTS, help="Approve text-only subscription use")
    p.add_argument("--effort", choices=clients.EFFORTS, default="medium")
    p.add_argument("--timeout", type=int, default=210)
    p.add_argument(
        "--project", help="Local continuity key. Default derived from input path and output names."
    )
    p.add_argument("--root", type=Path, default=vault.ROOT)
    p.add_argument("--reuse", type=Path, help="Accepted run or latest")
    p.add_argument("--turn-budget", type=Path,
                   help="Offline per-turn inputs and matched solo total for a dispatch veto")
    p.add_argument("--dest", type=Path, help="New directory for review copies. Never overwrites.")
    p.add_argument("--max-bytes", type=int, default=160000)
    p.add_argument(
        "--max-calls",
        type=int,
        help="Optional lifetime cap including later, separately authorized corrections",
    )


def names(goal, explicit):
    if explicit:
        result = [v.strip() for item in explicit for v in item.split(",")]
    else:
        found = list(DECLARATION.finditer(goal))
        need(len(found) == 1, "List exact filenames after Outputs: or use --out name,name")
        line = (
            re.split(r"\.\s|[\r\n;；。！？!?]", goal[found[0].end() :], maxsplit=1)[0]
            .strip()
            .removesuffix(".")
        )
        result = [v.strip().strip("`") for v in SEPARATOR.split(line) if v.strip()]
    need(
        1 <= len(result) <= 8
        and len(set(brief.filename(v).lower() for v in result)) == len(result),
        "Use 1–8 distinct, flat output names",
    )
    return result


def inputs(base):
    paths = []
    for p in folder(base).iterdir():
        need(len(paths) < 24, "Select a dedicated folder of at most 24 files")
        brief.filename(p.name)
        need(
            p.is_file() and not link(p) and p.stat().st_nlink == 1,
            "Use only regular, unlinked input files",
        )
        paths.append(p.name)
    need(len(set(v.lower() for v in paths)) == len(paths), "Ambiguous input spelling")
    return sorted(paths)


def record_table(spec, shared, outputs):
    table, sep, prefix = spec.partition("#")
    brief.filename(table)
    need(
        table.endswith(".json") and (not sep or prefix.startswith("/")),
        "Use --records FILE.json or FILE.json#/parent",
    )
    listed = [table, *[brief.filename(s) for s in shared]]
    need(
        len(listed) <= 24 and len(set(x.lower() for x in listed)) == len(listed),
        "Keep the record table separate from explicitly shared material",
    )
    need(
        not {f.lower() for f in outputs} & {f.lower() for f in listed},
        "Write new outputs separate from record inputs",
    )
    return table, prefix


def compile_request(a, request):
    goal = clean(request, 3000)
    outputs = names(goal, a.out)
    shared = a.shared or []
    if a.records is not None:
        # Do not list the folder or fall back to its contents when one record is absent.
        folder(a.inputs)
        table, prefix = record_table(a.records, shared, outputs)
        sources = list(shared)
    else:
        sources = inputs(a.inputs)
    need(
        len(set(shared)) == len(shared) and set(shared) <= set(sources),
        "Use distinct, existing shared files",
    )
    need(
        all(n.lower() not in {s.lower() for s in sources} or n in sources for n in outputs),
        "Match input capitalization exactly",
    )
    project = (
        safe_id(a.project)
        if a.project
        else "work-" + digest([str(folder(a.inputs)), sorted(outputs)])[:16]
    )
    # Existing files form one edit unit. New outputs with the same stem have a single owner.
    buckets = {}
    for output in outputs:
        key = ("edits",) if output in sources else ("new", Path(output).stem)
        buckets.setdefault(key, []).append(output)
    used = set(shared)
    jobs = []
    for category, files in buckets.items():
        stems = {Path(f).stem for f in files}
        related = sorted({s for s in sources if Path(s).stem in stems} | set(shared))
        job = {
            "id": "job-" + digest(sorted(files))[:12],
            "outputs": files,
            "sources": related,
            "goal": ASSIGN,
        }
        if a.records is not None:
            job["sources"] = [*related, {"file": table, "pointer": prefix + "/" + category[1]}]
        if category == ("edits",):
            job["patch"] = {name: name for name in files}
        jobs.append(job)
        used.update(related)
    # A missing relationship is not permission to broadcast. The single writer sees the
    # dedicated directory as one unit. This also invalidates that whole unit on a change.
    orphan = a.records is None and any(not (set(job["sources"]) - set(shared)) for job in jobs)
    if set(sources) - used or (orphan and set(sources) - set(shared)):
        jobs = [
            {
                "id": "whole",
                "outputs": outputs,
                "sources": sources,
                "goal": ASSIGN,
                "patch": {n: n for n in outputs if n in sources},
            }
        ]
    raw = dict(project=project, goal=goal, jobs=jobs)
    if a.same:
        need(
            all(v.startswith("/") and not re.search(r"~(?![01])", v) for v in a.same),
            "Use JSON pointers starting with /",
        )
        files = [n for n in outputs if n.endswith(".json") and n not in sources]
        need(
            len(files) >= 2 and len(a.same) == len(set(a.same)),
            "Use distinct paths and 2+ new JSON files",
        )
        raw["links"] = [
            {"id": f"same-{i}-{j}", "left": [files[0], pointer], "right": [name, pointer]}
            for i, pointer in enumerate(a.same)
            for j, name in enumerate(files[1:])
        ]
    return project, brief.prepare(raw, a.inputs)


def allocation_for(a, scope, retained):
    import allocation

    provider = None if a.packets else (a.client or "codex")
    return allocation.Search(scope, retained, provider)


def group(scope, limit, retained=None):
    """Local packet grouping for callers without client envelopes."""
    import allocation

    search = allocation.Search(scope, retained or {})
    return search.direct(min(limit, len(search.keys)), 2_000_000)


def destination(a):
    p = Path(a.dest).absolute()
    folder(p.parent)
    source, root = folder(a.inputs).resolve(), a.root.resolve()
    need(
        not p.exists()
        and not link(p)
        and not p.resolve().is_relative_to(source)
        and not p.resolve().is_relative_to(root)
        and not root.is_relative_to(p.resolve())
        and not p.resolve().is_relative_to(Path(__file__).resolve().parents[1]),
        "Use a new review folder outside the inputs, skill and record storage",
    )
    return p


def export_review(a, files):
    dest = destination(a)
    # Exclusive mkdir also protects a pre-existing empty directory on POSIX.
    make_private(dest)
    for name, body in files.items():
        with (folder(dest) / brief.filename(name)).open("xb") as f:
            f.write(body.encode("utf8"))
    need(vault_check(dest, files), "Review copy changed. Inspect the original stage.")
    return str(dest)


def vault_check(dest, files):
    return {p.name for p in folder(dest).iterdir()} == set(files) and all(
        brief.text_file(dest / n, brief.MAX_OUTPUT, keep_bom=True) == b
        and (dest / n).stat().st_size == len(b.encode("utf8"))
        for n, b in files.items()
    )


def pending(state):
    rights, packets = {}, []
    for actor, lane in state["lanes"].items():
        if lane["todo"]:
            packet = plan.packet(state, actor)
            packets.append(packet)
            rights[actor] = {"inputs": sorted(packet.get("sources", {})), "outputs": lane["todo"]}
    return rights, packets


def label(rights):
    return (
        "direct:reuse" if not rights else "direct:solo" if len(rights) == 1 else "direct:parallel"
    )


def charges(a, packets):
    schema = 0 if a.packets else sum(envelopes.size(v, a.client or "codex") for v in packets)
    role = 0 if a.packets else len(packets) * envelopes.role_bytes(a.client)
    return schema, role


def replay_budget(profile):
    """Price the full set of planned turns, including cached input. Never infer output costs."""
    if type(profile) is dict and "turn_budget" in profile:
        need(profile.get("both_pass") is True, "Only accepted paired measurements apply")
        profile = profile["turn_budget"]
    need(type(profile) is dict and set(profile) == {"solo_tokens", "inputs"},
         "Use solo_tokens and inputs grouped by team size")
    solo, options = profile["solo_tokens"], profile["inputs"]
    need(type(solo) is int and 0 < solo < 10**15 and type(options) is dict
         and set(options) <= {"2", "3", "4"}, "Invalid solo total or team sizes")
    result = {}
    for size, actors in options.items():
        need(type(actors) is list and len(actors) == int(size), "One turn list per actor")
        need(all(type(actor) is list and 1 <= len(actor) <= 256
                 and all(type(n) is int and 0 < n < 10**15 for n in actor)
                 for actor in actors), "Use positive input counts for each turn")
        booked = sum(sum(actor) for actor in actors)
        # Match the strict >5% saving used by the historical token selector.
        target = (95 * solo - 1) // 100
        result[int(size)] = dict(turns=sum(map(len, actors)), input_tokens=booked,
                                 solo_tokens=solo, max_total=target,
                                 output_room=target - booked)
    return result


def compare_counts(a, scope, retained, limits, choice):
    """Measure actual candidate packets, keeping authorization and observed quality separate."""
    cap = a.max_extra_percent
    need(cap is None or 0 <= cap <= 10000, "Choose 0–10000 percent extra request bytes")
    active = sum(bool(set(job["outputs"]) - retained.keys()) for job in scope["jobs"].values())
    rows, solo = [], None
    budget = replay_budget(read(a.turn_budget)) if a.turn_budget else None
    search = allocation_for(a, scope, retained)
    plans = {}
    for count in range(1, min(a.workers, max(1, active)) + 1):
        request_cap = limits["bytes"]
        if cap is not None and solo is not None:
            request_cap = min(request_cap, (100 + cap) * solo // 100)
        try:
            groups = search.direct(count, request_cap)
            plans[count] = groups
            state = plan.initialize(
                "compare", scope, groups, "preview", retained, dict(limits, bytes=2000000)
            )
        except ValueError as e:
            if "One view exceeds" not in str(e):
                raise
            rows.append(dict(writers=count, feasible=False, reasons=["view_limit"]))
            continue
        grants, packets = pending(state)
        cost = plan.footprint(dict(zip(grants, packets)))
        schema, role = charges(a, packets)
        total = cost["packet_bytes"] + schema + role
        if count == 1:
            solo = total
        reasons = []
        if len(packets) > limits["calls"]:
            reasons.append("call_cap")
        if total > limits["bytes"]:
            reasons.append("byte_cap")
        if cap is not None and (solo is None or 100 * total > (100 + cap) * solo):
            reasons.append("unknown_solo" if solo is None else "overhead_cap")
        if choice and count not in (1, choice["workers"]):
            reasons.append("history")
        forecast = None
        if budget is not None and len(packets) > 1:
            forecast = budget.get(len(packets))
            if forecast is None:
                reasons.append("missing_turn_cost")
            elif forecast["output_room"] <= 0:
                reasons.append("turn_cost")
        rows.append(
            dict(
                writers=len(packets),
                feasible=not reasons,
                reasons=reasons,
                request_bytes=total,
                max_packet_bytes=max((v["bytes"] for v in cost["by_writer"].values()), default=0),
                repeated_source_bytes=cost["repeated_source_bytes"],
                extra_bytes=total - solo if solo is not None else None,
                **({"turn_budget": forecast} if forecast else {}),
            )
        )
    allowed = [row for row in rows if row["feasible"]]
    return {
        "options": rows,
        "max_feasible_writers": max((r["writers"] for r in allowed), default=None),
    }, plans


def execute(a, request):
    started = monotonic()
    need(300 <= a.max_bytes <= 2000000 and 20 <= a.timeout <= 600, "Invalid byte or time limit")
    need(a.max_calls is None or 1 <= a.max_calls <= 64, "Use a call limit between 1 and 64")
    need(
        not a.root.resolve().is_relative_to(folder(a.inputs).resolve()),
        "Keep records outside the input directory",
    )
    if a.dest:
        destination(a)
    if a.packets is not None:
        import local_files

        need(
            not (a.client or a.dest or a.prefer),
            "Use local packets without a client, destination or client history",
        )
        local_files.destination(a.packets, a.root, a.inputs)
    project, scope = compile_request(a, request)
    prior = vault.resolve_prior(a.root, project, a.reuse)
    retained = vault.reusable(a.root, project, scope, prior)[0]
    remaining = set(plan.outputs(scope, scope["jobs"])) - retained.keys()
    cohort, exact = experience.keys(
        scope, a.client or "codex", a.effort, safe_id(a.cohort), remaining
    )
    choice = None
    if a.prefer:
        rows = experience.collect(a.root / project, cohort)
        active = sum(bool(set(j["outputs"]) & remaining) for j in scope["jobs"].values())
        ceiling = min(a.workers, a.max_calls or a.workers, max(1, active))
        choice = experience.compare(rows, ceiling, a.prefer)
    limits = {"calls": a.max_calls or a.workers, "bytes": a.max_bytes, "tokens": None}
    target = choice["workers"] if choice else a.workers
    if a.compare or a.max_extra_percent is not None or a.turn_budget:
        measured, plans = compare_counts(a, scope, retained, limits, choice)
        fitted = measured["max_feasible_writers"]
        if a.compare:
            return {
                "preview": True,
                "project": project,
                "model_calls": 0,
                "retained": sorted(retained),
                "selection": choice,
                **measured,
            }, int(fitted is None)
        need(fitted is not None, "No measured plan fits. Inspect --compare before sending.")
        target = max(1, fitted)
        if choice and choice["workers"] != target:
            choice = dict(choice, workers=target, limited_by_request_budget=True)
        groups = plans[target]
        if a.turn_budget:
            choice = dict(choice or {}, workers=target, turn_options=measured["options"])
    else:
        search = allocation_for(a, scope, retained)
        groups = search.direct(min(target, len(search.keys)), limits["bytes"])
    decision = "direct:solo" if len(groups) == 1 else "direct:parallel"
    if not a.client or a.preview:
        state = plan.initialize("preview", scope, groups, decision, retained, limits)
        rights, packets = pending(state)
        extra_bytes, role_bytes = charges(a, packets)
        if packets:
            vault.budget(state, packets, extra_bytes=extra_bytes + role_bytes)
        if a.packets is not None and not a.preview:
            d, issued = vault.create(a.root, project, scope, groups, decision, limits, prior)
            grants, payloads = pending(issued)
            return local_files.bundle(d, a.packets, approved=dict(zip(grants, payloads))), 0
        return {
            "preview": True,
            "project": project,
            "grants": rights,
            "route": label(rights),
            "selection": choice,
            "model_calls": 0,
            "planned_calls": len(rights),
            "retained": sorted(retained),
            "request_bytes": sum(len(encode(v)) for v in packets) + extra_bytes + role_bytes,
            "footprint": plan.footprint(dict(zip(rights, packets))),
            "role_bytes": role_bytes,
            "schema_bytes": extra_bytes,
        }, 0
    d, state = vault.create(a.root, project, scope, groups, decision, limits, prior)
    rights, packets = pending(state)
    try:
        errors = clients.deliver(
            d,
            {k: (a.client, a.effort) for k in groups},
            a.timeout,
            approved=dict(zip(rights, packets)),
        )
    except (ValueError, worker.WorkerError, OSError) as exc:
        return {
            "run": str(d),
            "error": str(exc) if not isinstance(exc, OSError) else "Local client failed",
        }, 2
    with vault.transaction(d) as (_, s):
        result = vault.status(d, s)
        if choice is not None:
            result["selection"] = choice
        if rights:
            s["observation"] = {
                "group": cohort,
                "input": exact,
                "workers": len(rights),
                "ms": max(1, round((monotonic() - started) * 1000)),
                "tokens": result["usage"]["tokens"],
                "review": None,
            }
        result.update(
            project=project,
            route=label(rights),
            grants=rights,
            usage_by_role=vault.accounting(s)["by_role"],
        )
        if errors:
            result["failures"] = errors
            return result, 2
        if not s["stage"] or any(x != "pass" for x in result["checks"].values()):
            return result, 1
        files = vault.snapshot(d, s)
        if a.dest:
            try:
                result["review_copy"] = export_review(a, files)
            except (OSError, ValueError):
                result["error"] = (
                    "Copy blocked or incomplete. Use the verified stage, no need to resend."
                )
                return result, 2
        if rights:
            s["observation"].update(
                ms=max(1, round((monotonic() - started) * 1000)), review=result["review"]
            )
        result["notice"] = "Unaccepted draft. Check substance independently before use."
        return result, 0
