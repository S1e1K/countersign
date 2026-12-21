"""Small host interface for Countersign. Local by default. No work is published."""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

# Isolated Python omits the script directory. Resolve only this trusted installation.
if __name__ == "__main__" and (sys.flags.isolated or getattr(sys.flags, "safe_path", False)):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import brief
import clients
import envelopes
import changes
import cross
import decisions
import delta
import plan
import quick
import triage
import recheck
import vault
import worker
from rules import decode, encode, need, safe_id


def load_text(name, limit):
    if str(name) == "-":
        data = sys.stdin.buffer.read(limit + 1)
        need(len(data) <= limit, "Input too large")
        return data.decode("utf-8-sig")
    return brief.text_file(name, limit)


def load(name, limit=100000):
    obj = decode(load_text(name, limit))
    encode(obj)
    return obj


def check():
    from uuid import uuid4

    with tempfile.TemporaryDirectory(prefix="countersign-") as tmp:
        root = Path(tmp).resolve()
        sample = {
            "project": "local",
            "goal": "Check installation",
            "jobs": [
                {"id": k, "goal": "Write the marker", "outputs": [k + ".json"]}
                for k in ("left", "right")
            ],
            "links": [
                {"id": "match", "left": ["left.json", "/id"], "right": ["right.json", "/id"]}
            ],
        }
        scope = brief.prepare(sample)
        d, _ = vault.create(
            root,
            "local",
            scope,
            *plan.choose(scope, ["peer=right"]),
            {"calls": 3, "bytes": 20000, "tokens": None},
        )
        marker = uuid4().hex[:10]

        def reply(view):
            name = view["jobs"][0]["outputs"][0]
            body = encode({"ticket": view["ticket"], "files": {name: {"id": marker}}})
            return body.decode("utf8")

        with vault.transaction(d) as (_, s):
            views = vault.issue(s, ["lead", "peer"], "offline")
            sample["jobs"][1]["goal"] = "Confirm the marker after a correction"
            delta = changes.replace_inputs(d, s, raw=sample, at=changes.revision(s))
            need(delta["revoked"] == ["peer"], "Incorrect correction scope")
            current = vault.issue(s, ["peer"], "offline")["peer"]
            try:
                vault.receive(d, s, "peer", reply(views["peer"]))
            except ValueError as exc:
                if "Stale" not in str(exc):
                    raise
            else:
                raise ValueError("Obsolete reply accepted")
            vault.receive(d, s, "peer", reply(current))
            vault.receive(d, s, "lead", reply(views["lead"]))
        with vault.transaction(d) as (_, s):
            files = vault.snapshot(d, s)
            need(
                len(files) == 2 and s["reviews"]["join:match"]["status"] == "pass",
                "Self-test failed",
            )
            vault.accept(d, s, s["stage"]["review"], "Checked random marker and file count")
        with vault.transaction(d, False) as (_, s):
            need(vault.snapshot(d, s) == files and s["accepted"], "Recovery failed")
    return {
        "ok": True,
        "offline": True,
        "model_calls": 0,
        "python": sys.version.split()[0],
        "verified": ["scoped_refresh", "stale_rejection", "join", "acceptance", "recovery"],
    }


def client_options(p):
    p.add_argument(
        "--client",
        action="append",
        metavar="ACTOR=codex[:medium]",
        help="Approve one text-only subscription call for this writer. Repeat up to four times.",
    )
    p.add_argument("--timeout", type=int, default=210)
    p.add_argument("--claude-model", choices=worker.ALLOWED_MODELS, default="sonnet")


def finishing_options(p):
    p.add_argument(
        "--finish",
        metavar="SLOT",
        help="Grant one separate closing slot to the first authorized writer to finish",
    )
    p.add_argument(
        "--finisher",
        action="append",
        metavar="ACTOR",
        help="Limit closing inputs to these initial writers. Repeat for each eligible writer.",
    )
    p.add_argument(
        "--after-all",
        action="store_true",
        help="Require all initial returns before starting the closing slot",
    )


def parser():
    app = argparse.ArgumentParser(description=__doc__)
    commands = app.add_subparsers(required=True, dest="action")
    quick.add_command(commands)
    p = commands.add_parser("layout", help="Compare legal local assignments before issuing a brief")
    p.add_argument("--brief", required=True)
    p.add_argument("--sources", type=Path)
    p.add_argument("--allow", action="append", required=True, metavar="HELPER=JOB,JOB")
    p.add_argument("--max-bytes", type=int, default=160000)
    p.add_argument("--root", type=Path, default=vault.ROOT)
    triage.commands(commands)
    p = commands.add_parser("recheck", help="Plan a bounded check after one row changes")
    p.add_argument("board", type=Path)
    p.add_argument("--method", choices=("forward", "relative"), default="forward")
    delta.add_command(commands)
    commands.add_parser(
        "doctor", help="Offline correction, stale reply, join, acceptance and recovery checks"
    )
    for name in ("record", "fact"):
        p = commands.add_parser(name, help="Update or check a lead-only decision")
        p.add_argument("project")
        p.add_argument("--root", type=Path, default=vault.ROOT)
        if name == "record":
            p.add_argument("--changes", required=True)
        else:
            p.add_argument("key")
    p = commands.add_parser(
        "resume", help="Recover the newest run of a project without reading history"
    )
    p.add_argument("project")
    p.add_argument("--root", type=Path, default=vault.ROOT)
    p = commands.add_parser("start", help="Prepare an assignment or run approved clients")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--brief", help="JSON file or - for stdin")
    source.add_argument("--goal", help="One small assignment, no JSON setup")
    p.add_argument("--source", action="append", help="FILE or FILE.json#/key with --goal")
    p.add_argument(
        "--preview", action="store_true", help="Check writer views and bytes without dispatch"
    )
    p.add_argument("--out", action="append")
    p.add_argument("--sources", type=Path)
    p.add_argument("--root", type=Path, default=vault.ROOT)
    p.add_argument("--reuse", type=Path)
    p.add_argument("--team", action="append", metavar="ACTOR=JOB,JOB")
    p.add_argument("--allow", action="append", metavar="HELPER=JOB,JOB")
    p.add_argument("--history")
    p.add_argument("--profile", action="append", metavar="ACTOR=PROFILE")
    p.add_argument(
        "--objective", default="balanced", choices=("balanced", "latency", "tokens", "both")
    )
    p.add_argument("--ready", action="store_true")
    p.add_argument("--max-calls", type=int, default=4)
    p.add_argument("--max-bytes", type=int, default=160000)
    p.add_argument("--stop-tokens", type=int)
    p.add_argument("--deadline-ms", type=int)
    p.add_argument("--plan-tokens", type=int)
    client_options(p)
    finishing_options(p)
    for name, desc in {
        "refresh": "Recheck changed sources and decisions on an open contract",
        "available": "List pending jobs for one permitted helper",
        "claim": "Atomically assign one permitted job and issue its view",
        "cost": "Measured usage by role, client and effort",
        "handoff": "Replace a writer on pending work only",
        "status": "Read compact status",
        "send": "Use explicitly selected clients",
        "issue": "Issue exactly one view",
        "bundle": "Issue ready writers directly to a new local folder",
        "collect": "Collect checked local writer replies without printing their contents",
        "revoke": "Invalidate an outstanding writer ticket",
        "receive": "Check a ticket and stage files",
        "revise": "Reopen named files",
        "inspect": "Run approved independent checks",
        "review": "Issue a limited independent check",
        "report": "Record peer evidence",
        "peers": "Show end-only peer assignments",
        "accept": "Approve a checked snapshot",
        "verify": "Verify the accepted bytes",
        "gate": "Apply a trusted Colophon installation",
        "resolve": "Record independent resolution of a disputed peer claim",
        "serve": "Open one short-lived loopback view",
    }.items():
        p = commands.add_parser(name, help=desc)
        p.add_argument("run", type=Path)
        if name in ("bundle", "collect"):
            p.add_argument("folder", type=Path)
        if name == "bundle":
            p.add_argument("--writer", action="append")
        if name in ("available", "claim"):
            p.add_argument("actor")
        if name == "claim":
            p.add_argument("--job")
        if name == "refresh":
            client_options(p)
            p.set_defaults(finish=None, after_all=False, finisher=None)
            p.add_argument("--contract", required=True)
            p.add_argument("--sources", type=Path)
            p.add_argument("--brief")
        if name == "status":
            p.add_argument("--detail", action="store_true")
        if name == "handoff":
            p.add_argument("--to", required=True)
        if name in ("issue", "revoke", "receive", "handoff"):
            p.add_argument("actor")
        if name == "send":
            finishing_options(p)
        if name in ("send", "inspect"):
            client_options(p)
        if name in ("receive", "report"):
            p.add_argument("--reply", default="-")
        if name in ("accept", "revise", "review", "inspect", "resolve", "gate"):
            p.add_argument("--at", required=True, help="Current review ID")
        if name in ("accept", "resolve"):
            p.add_argument("--evidence", required=True)
        if name == "resolve":
            p.add_argument("--claim", required=True)
            p.add_argument("--by", required=True)
        if name == "revise":
            p.add_argument(
                "--fix", required=True, help="JSON array of {files,note}, one per writer"
            )
        if name in ("review", "inspect"):
            p.add_argument("--spec", required=True)
        if name == "collect":
            p.add_argument(
                "--summary",
                action="store_true",
                help="Keep exceptions and stage checks, omit closed lanes",
            )
            p.add_argument(
                "--wait",
                type=int,
                default=0,
                metavar="SECONDS",
                help="Wait locally for file replies",
            )
        if name in ("gate", "collect"):
            p.add_argument(
                "--colophon", type=Path, required=name == "gate", help="Trusted skill directory"
            )
            p.add_argument("--strict", action="store_true")
            p.add_argument("--base-path", default="/")
        if name == "serve":
            role = p.add_mutually_exclusive_group(required=True)
            role.add_argument("--writer")
            role.add_argument("--reviewer", help="Trusted review spec")
            role.add_argument("--supervise", nargs="+", help="Read-only status for named actors")
            p.add_argument("--at")
            p.add_argument("--ttl", type=int, default=300)
    return app


def start(a):
    from record_view import shorthand

    need(
        not a.preview or not (a.client or a.finish),
        "Preview the local assignment without clients or a closing slot",
    )
    need(a.finisher is None or a.finish, "Use --finisher only with --finish")
    need(not a.after_all or a.finish, "Use --after-all only with --finish")
    need(
        not a.finish or (a.client and not a.history and not a.reuse and not a.allow),
        "Closing work needs explicit clients and a new assignment",
    )
    if a.brief:
        need(not a.source and not a.out, "Use --source and --out only with --goal")
        raw = load(a.brief)
    else:
        raw = {
            "project": "task",
            "goal": a.goal,
            "jobs": [
                {
                    "id": "main",
                    "goal": "Deliver the requested result",
                    "outputs": a.out or ["result.md"],
                    "sources": [shorthand(s) for s in a.source or []],
                }
            ],
        }
    scope = brief.prepare(raw, a.sources)
    history = load(a.history, 2000000) if a.history else None
    groups, decision = plan.choose(
        scope, a.team, history, a.profile, a.objective, a.ready, a.deadline_ms, a.plan_tokens
    )
    need(
        1 <= a.max_calls <= 64
        and 300 <= a.max_bytes <= 2000000
        and (a.stop_tokens is None or a.stop_tokens > 0),
        "Invalid budget limits",
    )
    limits = {"calls": a.max_calls, "bytes": a.max_bytes, "tokens": a.stop_tokens}
    pool = changes.grants(a.allow, groups)
    if a.preview:
        scope = decisions.attach(a.root / raw["project"], scope)
        retained = vault.reusable(a.root, raw["project"], scope, a.reuse)[0]
        state = plan.initialize("preview", scope, groups, decision, retained, limits)
        rights, packets = quick.pending(state)
        need(len(packets) <= limits["calls"], "Initial writers exceed the call cap")
        return None, {
            "preview": True,
            "project": raw["project"],
            "grants": rights,
            "route": decision,
            "retained": sorted(retained),
            "planned_calls": len(packets),
            "model_calls": 0,
            "footprint": plan.footprint(dict(zip(rights, packets))),
        }
    return vault.create(
        a.root,
        raw["project"],
        scope,
        groups,
        decision,
        limits,
        a.reuse,
        pool,
    )


def assigned_clients(a):
    options = {}
    for part in a.client or []:
        actor, sep, rest = part.partition("=")
        safe_id(actor)
        provider, _, effort = rest.partition(":")
        need(
            sep and actor not in options and provider in envelopes.CLIENTS,
            "Use actor=codex, actor=codex-text or actor=claude",
        )
        options[actor] = (provider, effort or "medium")
    return options


def send(a, d, approved=None):
    options = assigned_clients(a)
    if a.action == "start" and a.history:
        with vault.transaction(d, False) as (_, state):
            options = {k: v for k, v in options.items() if k in state["lanes"]}
        if not options:
            return vault.status(d, state), 0
    try:
        if a.action == "inspect":
            faults = clients.review(d, a.at, load(a.spec), options, a.timeout, a.claude_model)
        else:
            faults = clients.deliver(
                d,
                options,
                a.timeout,
                a.claude_model,
                finish=a.finish,
                after_all=a.after_all,
                eligible=a.finisher,
                approved=approved,
            )
    except (ValueError, worker.WorkerError) as exc:
        return {"run": str(d), "error": str(exc)}, 2
    with vault.transaction(d, False) as (_, s):
        result = vault.status(d, s)
        if faults:
            result["failures"] = faults
            return result, 2
        if a.action == "inspect":
            return result, int(any(v != "pass" for v in result["checks"].values()))
        if (a.finish and not s["stage"]) or (
            (a.finish or a.action == "refresh")
            and any(v["status"] != "pass" for v in s["reviews"].values())
        ):
            return result, 1
        return result, int(any(s["lanes"][k]["status"] != "complete" for k in options))


def execute(a):
    op = a.action
    if op == "recheck":
        return recheck.pick(load(a.board, 2000000), a.method), 0
    if op == "triage":
        return triage.triage(load(a.board, 2000000), a.budget, a.owner), 0
    if op == "replay":
        return triage.replay(load(a.board, 2000000)), 0
    if op == "diff":
        return delta.inspect(a), 0
    if op == "layout":
        import allocation

        raw = load(a.brief)
        scope = brief.prepare(raw, a.sources)
        scope = decisions.attach(a.root / raw["project"], scope)
        row = allocation.layouts(scope, a.allow, a.max_bytes)
        return row, int(not row["feasible"])
    if op == "work":
        return quick.execute(a, load_text(a.request, 12000))
    if op == "doctor":
        return check(), 0
    if op == "record":
        data = decisions.record(a.root, a.project, load(a.changes))
        return data, int(any(c["state"] == "conflict" for c in data["changes"]))
    if op == "fact":
        result = decisions.describe(a.root, a.project, a.key)
        return result, int(result["status"] != "active")
    if op == "resume":
        return vault.resume(a.root, a.project), 0
    if op == "start":
        d, s = start(a)
        if a.preview:
            return s, 0
        return send(a, d) if a.client else (vault.status(d, s), 0)
    if op in ("bundle", "collect"):
        import local_files

        if op == "bundle":
            return local_files.bundle(a.run, a.folder, a.writer), 0
        result, code = local_files.collect(
            a.run, a.folder, wait=a.wait, colophon=a.colophon, prefix=a.base_path, strict=a.strict
        )
        return (local_files.summary(result) if a.summary else result), code
    if op in ("send", "inspect"):
        return send(a, a.run)
    if op == "serve":
        from window import serve

        return serve(a), 0
    raw = load_text(a.reply, brief.MAX_OUTPUT) if op in ("receive", "report") else None
    request = load(a.spec) if op == "review" else load(a.fix) if op == "revise" else None
    if op == "refresh":
        raw_brief = load(a.brief) if a.brief else None
        selected = assigned_clients(a)
        with vault.transaction(a.run, historical=True) as (d, s):
            if selected:
                need(
                    len(selected) <= 4 and all(e in clients.EFFORTS for _, e in selected.values()),
                    "Choose up to four valid clients for pending writers",
                )
                for actor in selected:
                    lane = s["lanes"].get(actor)
                    need(
                        lane
                        and lane["status"] == "ready"
                        and lane["todo"]
                        and not lane["drafts"]
                        and not lane.get("changes")
                        and "metric" not in lane
                        and not lane.get("fix")
                        and not any(m["actor"] == actor for m in s["metrics"]),
                        "Only start an untouched assignment at confirmation. Use send for a retry.",
                    )
            update = changes.replace_inputs(d, s, a.sources, raw_brief, a.contract)
            if not selected:
                return dict(vault.status(d, s), delta=update), 0
            approved = {actor: plan.packet(s, actor) for actor in selected}
        # The lock is released for login and client work. Recheck the grant on dispatch.
        result, code = send(a, d, approved)
        return dict(result, delta=update), code
    if op in ("available", "claim"):
        with vault.transaction(a.run, op == "claim") as (_, s):
            if op == "available":
                return {"jobs": changes.available(s, a.actor)}, 0
            return changes.claim(s, a.actor, a.job), 0
    if op == "cost":
        with vault.transaction(a.run, False, historical=True) as (_, s):
            return vault.accounting(s), 0
    with vault.transaction(a.run, op not in ("status", "verify", "peers")) as (d, s):
        if op == "issue":
            return vault.issue(s, [a.actor], "host")[a.actor], 0
        if op == "handoff":
            vault.handoff(s, a.actor, a.to)
        if op == "revoke":
            vault.expire(s, a.actor)
        if op == "receive":
            vault.receive(d, s, a.actor, raw)
        if op == "revise":
            need(isinstance(request, list), "Expected a list of per-writer corrections")
            for row in request:
                brief.fields(row, {"files", "note"})
            vault.revise(d, s, a.at, [(row["files"], row["note"]) for row in request])
        if op == "review":
            return cross.request(s, vault.current(d, s, a.at), request), 0
        if op == "peers":
            return {"peers": cross.ring(s)}, 0
        if op == "report":
            vault.snapshot(d, s)
            cross.report(s, raw)
        if op == "resolve":
            vault.current(d, s, a.at)
            cross.resolve(s, a.claim, a.by, a.evidence)
        if op == "gate":
            from gate import colophon

            result = colophon(d, s, a.at, a.colophon, a.base_path, a.strict)
            return result, int(result["status"] != "pass")
        if op == "accept":
            vault.accept(d, s, a.at, a.evidence)
        if op == "verify" or op == "status" and s["stage"]:
            vault.snapshot(d, s)
            if op == "verify":
                need(s["accepted"], "Complete acceptance first")
        info = vault.status(d, s, getattr(a, "detail", False))
        return info, int(op == "receive" and s["lanes"][a.actor]["status"] != "complete")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        obj, code = execute(parser().parse_args())
    except (
        OSError,
        UnicodeError,
        RecursionError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
    ):
        obj, code = (
            {"error": "Invalid, inaccessible or oversized data. Check paths and the brief."},
            2,
        )
    except (ValueError, worker.WorkerError) as exc:
        obj, code = {"error": str(exc)[:300]}, 2
    print(encode(obj).decode("utf8"))
    return code


if __name__ == "__main__":
    sys.exit(main())
