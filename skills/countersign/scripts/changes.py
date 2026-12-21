"""Reroute only affected units of an open run. Control-plane calls are lead-only."""

from copy import deepcopy

import decisions
import independent
import plan
import vault
from brief import fingerprint, prepare
from rules import digest, encode, need, safe_id


def revision(s):
    """Version of the assignment contract, independent of the order of incoming replies."""
    return digest([s["run"], s.get("epoch", 0), s["fingerprints"]])[:24]


def replace_inputs(d, s, sources=None, raw=None, at=None):
    """The project lock covers this update. A receipt already being sent keeps its old ID."""
    need(not s["accepted"], "Use a new run with --reuse for accepted work")
    need(at == revision(s), "Contract changed. Inspect current status first.")
    old = s["scope"]
    if raw is None:
        scope = deepcopy(old)
        for job in scope["jobs"].values():
            job.pop("facts", None)
            job.pop("versions", None)
        if sources is not None:
            # Reconstruct only the original grants, including exact inclusive line spans.
            def selector(name):
                file, sep, span = name.partition("#")
                if not sep:
                    return name
                if span.startswith("/"):
                    return {"file": file, "pointer": span}
                if span == "library":
                    return {"file": file, "view": "python-library"}
                return {"file": file, "lines": list(map(int, span.split("-")))}

            raw = {k: v for k, v in scope.items() if k not in ("jobs", "evidence")}
            raw["project"] = s["project"]
            raw["jobs"] = [
                dict(j, sources=[selector(x) for x in j["sources"]]) for j in scope["jobs"].values()
            ]
    if raw is not None:
        scope = prepare(raw, sources)
        need(raw["project"] == s["project"], "Wrong project")
    need(old["jobs"].keys() == scope["jobs"].keys(), "Changed job set requires a new run")
    for k, j in old["jobs"].items():
        updated = scope["jobs"][k]
        for field in ("outputs", "sources", "needs"):
            need(
                j.get(field, []) == updated.get(field, []),
                "Changing access or owners requires a new run",
            )
    for field in ("expect", "links", "sums"):
        need(
            scope.get(field, []) == old.get(field, []),
            "Changed verification rules require a new run",
        )
    scope = decisions.attach(d.parent, scope)
    current = {k: fingerprint(scope, j) for k, j in scope["jobs"].items()}
    dirty = {k for k in current if s["fingerprints"][k] != current[k]}
    if s["stage"]:
        vault.snapshot(d, s)
    if not dirty:
        return {"changed": [], "revoked": [], "retained": sorted(vault.merged(s))}
    changed = set(plan.outputs(scope, sorted(dirty)))
    revoked = []
    # A packet is the atomic unit of a receipt. If it included any changed evidence,
    # its whole pending ticket expires. Separate packets may still finish in any order.
    for actor, lane in s["lanes"].items():
        affected = set(plan.outputs(scope, lane["jobs"])) & changed
        if not affected:
            continue
        was_revoked = lane["status"] == "out" and bool(affected.intersection(lane["todo"]))
        if was_revoked:
            vault.expire(s, actor)
            revoked.append(actor)
        if lane["status"] == "out":
            # An unaffected rework packet is still in flight. Queue the correction behind it.
            lane["deferred"] = sorted(set(lane.get("deferred", [])) | affected)
        else:
            if not was_revoked:
                lane["round"] += 1
            lane["status"] = "ready"
            lane["todo"] = sorted(set(lane["todo"]) | affected | set(lane.pop("deferred", [])))
        for f in affected:
            lane["drafts"].pop(f, None)
            s["authors"].pop(f, None)
            lane.get("fix", {}).pop(f, None)
        lane["reused"] = [f for f in lane["reused"] if f not in affected]
    for question in scope.get("expect", []):
        if question["from"] in dirty:
            s["predictions"].pop(question["id"], None)
    for row in s["reviews"].values():
        if row.get("status") == "out":
            s["metrics"][row["index"]]["status"] = "superseded"
    s.update(scope=scope, fingerprints=current, reviews={}, stage=None, epoch=s.get("epoch", 0) + 1)
    for actor, lane in s["lanes"].items():
        if lane["status"] == "ready":
            plan.packet(s, actor)
    result = {
        "changed": sorted(changed),
        "revoked": sorted(revoked),
        "retained": sorted(vault.merged(s)),
    }
    s["log"].append(
        {"event": "refresh", "at": vault.now(), "before": at, "after": revision(s), **result}
    )
    return result


def grants(values, groups):
    """A lead preauthorizes jobs for optional helpers, never new sources or tools."""
    result = {}
    for spec in values or []:
        actor, sep, text = spec.partition("=")
        safe_id(actor)
        keys = text.split(",")
        need(
            sep and actor not in groups and actor not in result and actor != "lead",
            "Use a distinct helper=job,job per grant",
        )
        need(
            set(keys) <= set(groups.get("lead", [])) and len(keys) == len(set(keys)),
            "Grant only jobs held by the lead",
        )
        need(len(result) < 24, "Limit the helper pool to 24")
        result[actor] = keys
    return result


def available(s, actor):
    """Expose only authorized pending IDs, no project listing or other workers' results."""
    allow = s.get("pool", {}).get(safe_id(actor))
    need(allow, "No grant for this actor")
    holder = s["lanes"].get("lead")
    worker = s["lanes"].get(actor)
    if not holder or holder["status"] != "ready" or (worker and worker["status"] != "complete"):
        return []
    pending = set(holder["todo"])
    options = []
    for key in allow:
        if key not in holder["jobs"]:
            continue
        job = s["scope"]["jobs"][key]
        if not set(job["outputs"]) <= pending or any(
            f in holder.get("fix", {}) for f in job["outputs"]
        ):
            continue
        if len(holder["jobs"]) == 1:
            continue
        groups = {a: list(lane["jobs"]) for a, lane in s["lanes"].items()}
        groups["lead"].remove(key)
        groups.setdefault(actor, []).append(key)
        try:
            independent.verify_assignments(s["scope"], groups)
        except ValueError:
            continue
        weight = sum(len(encode(s["scope"]["evidence"][n])) for n in job["sources"])
        options.append((key, weight))
    return [k for k, _ in sorted(options, key=lambda pair: (-pair[1], pair[0]))]


def _assign(s, actor, job=None):
    """Choose and issue under the same lock. A lost race never sends a second copy."""
    options = available(s, actor)
    need(options and (job is None or job in options), "No eligible unclaimed work")
    key = job or options[0]
    lead = s["lanes"]["lead"]
    todo = list(s["scope"]["jobs"][key]["outputs"])
    lead["jobs"].remove(key)
    lead["todo"] = [f for f in lead["todo"] if f not in todo]
    if not lead["todo"]:
        lead.update(status="complete")
    lane = s["lanes"].setdefault(actor, {"jobs": [], "round": 0, "drafts": {}, "reused": []})
    lane["jobs"].append(key)
    lane.update(status="ready", todo=todo, round=lane["round"] + 1)
    lane.pop("fix", None)
    s["log"].append({"event": "claim", "at": vault.now(), "by": actor, "job": key})
    # Reserve space for all remaining first returns, even though only this writer is dispatched now.
    packets = [plan.packet(s, a) for a, entry in s["lanes"].items() if entry["status"] == "ready"]
    if s["limits"]["tokens"] is not None:
        need(len(packets) == 1, "Token stop cannot guarantee room for another writer")
    vault.budget(s, packets)
    return vault.issue(s, [actor], "host")[actor]


def claim(s, actor, job=None):
    """Even in direct library use, a rejected split must leave the lead's assignment intact."""
    proposed = deepcopy(s)
    view = _assign(proposed, actor, job)
    s.update(proposed)
    return view
