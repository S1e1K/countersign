"""Single-owner journal with revision-bound views, staged output and explicit acceptance."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import cross
import independent
import decisions

from brief import MAX_OUTPUT, apply_edits, fingerprint, parse_reply, text_file, validate_body
from dispatch import exclusive, now, save
from plan import initialize, outputs, packet
from rules import clean, digest, encode, folder, make_private, need, read, safe_id

MAX_ROUNDS = 3
ROOT = Path.home() / ".countersign" / "work"


def snapshot(d, s):
    stage = s["stage"]
    need(stage, "All jobs must be present and checked first")
    need(
        stage["folder"].startswith("stage-") and Path(stage["folder"]).name == stage["folder"],
        "Invalid stage folder",
    )
    path = folder(d / stage["folder"])
    members = list(path.iterdir())
    need({p.name for p in members} == set(merged(s)), "Stage file set changed")
    files = {p.name: text_file(p, MAX_OUTPUT, keep_bom=True) for p in members}
    need(
        all(p.stat().st_size == len(files[p.name].encode("utf8")) for p in members), "Stage changed"
    )
    need(digest(files) == stage["digest"], "Stage changed. Do not accept or reuse it.")
    return files


def merged(s):
    return {f: body for lane in s["lanes"].values() for f, body in lane["drafts"].items()}


def assemble(d, s):
    if s["stage"] or any(v["status"] != "complete" for v in s["lanes"].values()):
        return
    files = merged(s)
    need(set(files) == set(outputs(s["scope"], s["scope"]["jobs"])), "Output set changed")
    tag = uuid4().hex[:12]
    path = d / ("stage-" + tag)
    make_private(path)
    for name, body in files.items():
        with (path / name).open("xb") as f:
            f.write(body.encode("utf8"))
    identity = digest(files)
    s["reviews"] = cross.interfaces(s["scope"], files)
    s["stage"] = {
        "folder": path.name,
        "digest": identity,
        "review": digest([s["run"], tag, identity])[:24],
    }
    independent.check(s, files)
    cross.restore(s, files)
    if s.get("site_gate"):
        s["reviews"]["site"] = {"kind": "local", "status": "due"}


def persist(d, state, update_index=True):
    need(len(encode(state)) < 18_000_000, "Run too large. Split the work.")
    save(d / "lead" / "record.json", state)
    if state.get("observation"):
        from experience import outcome

        save(d / "lead" / "outcome.json", outcome(state))
    if state["accepted"] and update_index:
        save(d.parent / "latest.json", {"run": state["run"]})


@contextmanager
def transaction(directory, write=True, historical=False):
    d = folder(directory)
    lead = folder(d / "lead")
    with exclusive(d.parent), exclusive(lead):
        s = read(lead / "record.json", 18_000_000)
        need(s.get("schema") == 1 and s.get("run") == d.name, "Invalid run directory")
        if not historical:
            stale = decisions.stale(d.parent, s["scope"])
            need(
                not stale,
                "Outdated decisions for "
                + ", ".join(stale)
                + ". Refresh the brief and reuse accepted work.",
            )
        previously_accepted = bool(s["accepted"])
        yield d, s
        if write:
            persist(d, s, update_index=not previously_accepted)


def resolve_prior(base, project, reuse):
    """Pin 'latest' once, so a subsequent acceptance cannot redirect the request."""
    if str(reuse) != "latest":
        return reuse
    parent = folder(Path(base).absolute() / safe_id(project))
    key = read(parent / "latest.json", 200)["run"]
    need(
        isinstance(key, str) and len(key) == 32 and all(c in "0123456789abcdef" for c in key),
        "Invalid project index",
    )
    return parent / key


def reusable(base, project, scope, reuse):
    """Preview and execution share the same accepted-work checks."""
    base = Path(base).absolute()
    retained, authors, proofs, predictions = {}, {}, {}, {}
    required, policy = {}, None
    if reuse:
        reuse = resolve_prior(base, project, reuse)
        with transaction(reuse, False, historical=True) as (old_dir, old):
            need(
                old["project"] == project and old["accepted"],
                "Reuse requires an accepted run of the same project",
            )
            previous = snapshot(old_dir, old)
            proofs = old.get("proofs", {})
            required, policy = old.get("required", {}), old.get("site_gate")
            available = set(outputs(scope, scope["jobs"]))
            need(
                all(set(spec["files"]) <= available for spec in required.values()),
                "The prior review covers removed files. Start a new order without reuse.",
            )
            original = cross.owner_map(old)
            for k, job in scope["jobs"].items():
                if old["fingerprints"].get(k) == fingerprint(scope, job):
                    for r in scope.get("expect", []):
                        if r["from"] == k:
                            predictions[r["id"]] = old["predictions"][r["id"]]
                    for name in job["outputs"]:
                        need(
                            not validate_body(
                                name, previous[name], job.get("require", {}).get(name, {})
                            ),
                            "Retained output no longer passes",
                        )
                        retained[name] = previous[name]
                        authors[name] = original[name]
    return retained, authors, proofs, predictions, required, policy


def create(root, project, scope, groups, decision, limits, reuse=None, pool=None):
    base = Path(root).absolute()
    need(
        not base.resolve().is_relative_to(Path(__file__).resolve().parents[1]),
        "Store runs outside the skill",
    )
    scope = decisions.attach(base / safe_id(project), scope)
    retained, authors, proofs, predictions, required, policy = reusable(base, project, scope, reuse)
    run = uuid4().hex
    s = initialize(run, scope, groups, decision, retained, limits)
    s["predictions"] = predictions
    if decision in ("direct:solo", "direct:parallel"):
        writers = sum(bool(lane["todo"]) for lane in s["lanes"].values())
        s["decision"] = (
            "direct:reuse" if not writers else "direct:solo" if writers == 1 else decision
        )
    if pool:
        s["pool"] = pool
    s.update(
        project=safe_id(project),
        created=now(),
        log=[],
        authors=authors,
        proofs=proofs,
        required=required,
    )
    if policy:
        s["site_gate"] = policy
    folder(base, True)
    parent = folder(base / project, True)
    d = parent / run
    make_private(d)
    make_private(d / "lead")
    assemble(d, s)
    persist(d, s)
    save(parent / "active.json", {"run": run})
    return d, s


def resume(root, project):
    parent = folder(folder(root) / safe_id(project))
    key = read(parent / "active.json", 200)["run"]
    need(
        isinstance(key, str) and len(key) == 32 and all(c in "0123456789abcdef" for c in key),
        "Invalid project index",
    )
    with transaction(parent / key, False, historical=True) as (d, s):
        need(s["project"] == project, "Incorrect project")
        if s["stage"]:
            snapshot(d, s)
        stale = decisions.stale(parent, s["scope"])
        if stale:
            return {"run": str(d), "phase": "stale", "invalidated": stale}
        result = status(d, s)
        result["goal"] = s["scope"]["goal"]
        result["rules"] = s["scope"]["rules"]
        return result


def handoff(s, actor, replacement):
    """Rotate the role, cancel the old ticket, preserve attribution and current dependencies."""
    lane = s["lanes"].get(actor)
    need(replacement not in s.get("pool", {}), "Replacement is an existing helper")
    need(lane and lane["status"] in ("out", "ready", "paused"), "Only unfinished work can move")
    used = set(s["lanes"]) | set(s["authors"].values()) | {m["actor"] for m in s["metrics"]}
    need(safe_id(replacement) not in used, "Choose a fresh, distinct writer")
    count = lane.get("changes", 0)
    need(count < 2, "Replacement cap reached. Keep the result for local adjudication.")
    if lane["status"] == "out":
        expire(s, actor)
    for name in lane["drafts"]:
        s["authors"].setdefault(name, actor)
    s.get("pool", {}).pop(actor, None)
    s["lanes"][replacement] = s["lanes"].pop(actor)
    lane.update(round=1, changes=count + 1, status="ready")
    lane.pop("metric", None)
    packet(s, replacement)
    s["log"].append(
        {
            "event": "handoff",
            "at": now(),
            "from": actor,
            "to": replacement,
            "scope": list(lane["todo"]),
        }
    )


def meter(s):
    rows = s["metrics"]
    complete = all(m.get("tokens") is not None for m in rows)
    known = sum(m.get("tokens") or 0 for m in rows)
    return {
        "calls": len(rows),
        "request_bytes": sum(m["bytes"] for m in rows),
        "reply_bytes": sum(m.get("reply_bytes", 0) for m in rows),
        "known_tokens": known,
        "tokens": known if complete else None,
        "unmetered": sum(m.get("tokens") is None for m in rows),
    }


def accounting(s):
    """No transcripts. Keep provider-specific cache counters distinct."""
    rows = {}
    for m in s["metrics"]:
        key = (
            m["actor"],
            m.get("role", "review" if m["transport"] == "peer" else "work"),
            m["transport"],
            m.get("effort"),
        )
        rows.setdefault(key, []).append(m)
    totals = meter(s)
    parts = []
    for (actor, role, client, effort), events in rows.items():
        stats = meter({"metrics": events})
        part = dict(actor=actor, role=role, client=client, effort=effort, **stats)
        if client in ("codex", "codex-text", "claude"):
            keys = ["input_tokens", "output_tokens"]
            keys += (
                ["cached_input_tokens", "reasoning_output_tokens"]
                if client in ("codex", "codex-text")
                else ["cache_read_input_tokens", "cache_creation_input_tokens"]
            )
            for k in keys:
                values = [m.get("counts", {}).get(k) for m in events]
                part[k] = sum(values) if all(type(v) is int for v in values) else None
        part["token_share_pct"] = (
            round(100 * stats["tokens"] / totals["tokens"], 2) if totals["tokens"] else None
        )
        part["failed_or_replaced"] = sum(
            m["status"] in ("failed", "expired", "superseded", "revoked", "invalid") for m in events
        )
        parts.append(part)
    return {
        "run": s["run"],
        "dispatch_only": True,
        "total": totals,
        "by_role": parts,
        "reused_files": sum(len(v["reused"]) for v in s["lanes"].values()),
        "reused_peer_claims": sum(1 for v in s["reviews"].values() if v.get("reused")),
    }


def budget(s, packets, *, extra_bytes=0):
    used, cap = meter(s), s["limits"]
    need(used["calls"] + len(packets) <= cap["calls"], "Call cap reached. Finish locally.")
    need(
        used["request_bytes"] + extra_bytes + sum(len(encode(p)) for p in packets) <= cap["bytes"],
        "Byte cap reached. Narrow the work or finish locally.",
    )
    if cap["tokens"] is not None:
        need(
            used["tokens"] is not None and used["tokens"] < cap["tokens"] and len(packets) == 1,
            "Token stop requires metered, sequential calls below the threshold",
        )


def issue(s, actors, transport, *, schema_bytes=None, role_bytes=None):
    need(
        actors and len(actors) == len(set(actors)) and all(a in s["lanes"] for a in actors),
        "Unknown or duplicate actor",
    )
    packets = {a: packet(s, a) for a in actors}
    schema_bytes = schema_bytes or {}
    role_bytes = role_bytes or {}
    for sizes in (schema_bytes, role_bytes):
        need(
            sizes.keys() <= packets.keys()
            and all(type(v) is int and v >= 0 for v in sizes.values()),
            "Invalid auxiliary request sizes",
        )
    budget(s, packets.values(), extra_bytes=sum(schema_bytes.values()) + sum(role_bytes.values()))
    for actor, data in packets.items():
        lane = s["lanes"][actor]
        lane.update(status="out", ticket=data["ticket"], metric=len(s["metrics"]))
        s["metrics"].append(
            {
                "actor": actor,
                "transport": transport,
                "issued": now(),
                "bytes": len(encode(data)) + schema_bytes.get(actor, 0) + role_bytes.get(actor, 0),
                **({"role_bytes": role_bytes[actor]} if role_bytes.get(actor) else {}),
                **({"schema_bytes": schema_bytes[actor]} if schema_bytes.get(actor) else {}),
                "status": "out",
                "round": lane["round"],
            }
        )
    return packets


def expire(s, actor):
    lane = s["lanes"].get(actor)
    need(lane and lane["status"] == "out", "No outstanding view")
    s["metrics"][lane["metric"]]["status"] = "revoked"
    lane.update(status="ready", round=lane["round"] + 1)
    if lane.get("deferred"):
        lane["todo"] = sorted(set(lane["todo"]) | set(lane.pop("deferred")))
    lane.pop("ticket")


def materialize(job, name, value, evidence):
    if name in job.get("patch", {}):
        return apply_edits(evidence[job["patch"][name]], value)
    if name in job.get("bind", {}):
        from rules import decode

        if isinstance(value, str):
            value = decode(value)
        need(isinstance(value, dict), "Expected an object for bound fields")
        for key, source in job["bind"][name].items():
            locked = decode(evidence[source])
            need(
                key not in value or encode(value[key]) == encode(locked),
                "Contradictory shared field",
            )
            value[key] = locked
    if name.endswith(".json") and not isinstance(value, str):
        return encode(value).decode("utf8") + "\n"
    return value


def receive(d, s, actor, text, usage=None):
    lane = s["lanes"].get(actor)
    need(lane and lane["status"] == "out", "No outstanding view for this writer")
    reply = parse_reply(text)
    need(reply["ticket"] == lane["ticket"], "Stale or wrong ticket")
    claims = independent.answers(s, actor, reply)
    files = reply["files"]
    need(set(files) == set(lane["todo"]), "Wrong set of files. Return only requested outputs.")
    spec = outputs(s["scope"], lane["jobs"])
    valid, problems = {}, {}
    for name, value in files.items():
        job = spec[name]
        try:
            body = materialize(job, name, value, s["scope"]["evidence"])
            errors = validate_body(name, body, job.get("require", {}).get(name, {}))
        except (ValueError, TypeError, RecursionError, OverflowError):
            errors = ["Invalid, oversized or sensitive result, or ambiguous edit"]
        if errors:
            problems[name] = errors[:4]
        else:
            valid[name] = body
    total_bytes = sum(len(v.encode("utf8")) for v in merged(s).values())
    need(
        total_bytes + sum(len(b.encode("utf8")) for b in valid.values()) <= 4_000_000,
        "Combined work exceeds 4 MB. Divide this run.",
    )
    s["predictions"].update(claims)
    lane["drafts"].update(valid)
    rest = lane.pop("deferred", [])
    lane["todo"] = list(problems) + rest
    lane["fix"] = problems
    lane.pop("ticket")
    metric = s["metrics"][lane["metric"]]
    metric.update(usage or {})
    metric.update(
        completed=now(),
        reply_bytes=len(text.encode("utf8")),
        status="invalid" if problems else "received",
    )
    if problems or rest:
        lane["round"] += 1
        lane["status"] = "ready" if not problems or lane["round"] <= MAX_ROUNDS else "paused"
    else:
        lane["status"] = "complete"
    assemble(d, s)


def current(d, s, review):
    need(not s["accepted"], "Already accepted")
    need(s["stage"] and s["stage"]["review"] == review, "Review the current stage first")
    return snapshot(d, s)


def withdraw(d, s, review, names, note):
    files = current(d, s, review)
    need(
        isinstance(names, list)
        and names
        and set(names) <= files.keys()
        and len(names) == len(set(names)),
        "Invalid repair scope",
    )
    note = clean(note, 1200)
    owners = {a for a, v in s["lanes"].items() if set(v["drafts"]) & set(names)}
    need(len(owners) == 1, "Use separate per-writer notes with the revise command")
    return next(iter(owners)), note


def revise(d, s, review, corrections):
    changes = {}
    for names, note in corrections:
        actor, note = withdraw(d, s, review, names, note)
        need(actor not in changes, "Consolidate this writer's corrections")
        changes[actor] = (names, note)
    need(changes, "Specify at least one correction")
    for actor, (names, note) in changes.items():
        lane = s["lanes"][actor]
        need(lane["round"] < MAX_ROUNDS, "Revision cap reached. Resolve locally in a new run.")
        for name in names:
            lane["drafts"].pop(name)
            s["authors"].pop(name, None)
            if name in lane["reused"]:
                lane["reused"].remove(name)
        lane.update(
            todo=names,
            fix={name: [note] for name in names},
            status="ready",
            round=lane["round"] + 1,
        )
    for row in s["reviews"].values():
        if row["status"] == "out":
            s["metrics"][row["index"]]["status"] = "superseded"
    s["log"].append({"review": review, "reviews": s["reviews"], "event": "revise", "at": now()})
    s.update(stage=None, reviews={})


def accept(d, s, review, evidence):
    current(d, s, review)
    need(
        all(v["status"] == "pass" for v in s["reviews"].values()),
        "Outstanding review or unresolved finding. Resolve it before acceptance.",
    )
    s["accepted"] = {"review": review, "evidence": clean(evidence, 1800), "at": now()}


def status(d, s, detail=False):
    from changes import revision

    result = {
        "run": str(d),
        "route": s["decision"],
        "contract": revision(s),
        "usage": meter(s),
        "phase": "accepted" if s["accepted"] else "review" if s["stage"] else "working",
        "actors": {},
    }
    for actor, lane in s["lanes"].items():
        row = {"status": lane["status"], "pending": lane["todo"], "reused": lane["reused"]}
        if lane.get("deferred"):
            row["deferred"] = lane["deferred"]
        if lane.get("fix"):
            row["fix"] = lane["fix"]
        if lane["status"] == "ready":
            row["next_bytes"] = len(encode(packet(s, actor)))
        result["actors"][actor] = row
    if s["stage"]:
        result.update(
            stage=str(d / s["stage"]["folder"]),
            review=s["stage"]["review"],
            checks={k: v["status"] for k, v in s["reviews"].items()},
        )
    closing = next((row for row in reversed(s["log"]) if row.get("event") == "finish"), None)
    if closing:
        result["finish"] = {k: closing[k] for k in ("by", "slot", "after_all", "pending")}
    if detail:
        result.update(
            records=s["metrics"],
            checks=s["reviews"],
            limits=s["limits"],
            prior=s["log"],
            acceptance=s["accepted"],
        )
    return result
