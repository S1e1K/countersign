"""Lead-only decisions. A replacement invalidates conclusions, even if their text did not change."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from brief import fields, strings
from dispatch import exclusive, now, save
from rules import clean, digest, encode, folder, link, need, read, safe_id

BINDING = {"confirmed", "observed"}
STATES = BINDING | {"unknown", "withdrawn", "proposed"}


def current(project):
    pointer = folder(project) / "current.json"
    need(not link(pointer), "Invalid decision index")
    return read(pointer, 4_000_000) if pointer.exists() else {"revision": 0, "facts": {}}


def resolve(facts, key, job=None, trail=(), seen=None):
    if seen is None:
        seen = set()
    need(key in facts, "missing prerequisite: " + key)
    need(key not in trail and len(trail) < 32, "Invalid chain of prerequisites")
    row = facts[key]
    need(row["state"] in BINDING, f"{row['state']}: {key}")
    if job is not None:
        need(job in row["allow"], "Not released to job: " + job)
    if key in seen:
        return row
    for name, version in row["depends"].items():
        need(
            name in facts and facts[name]["version"] == version, "Superseded prerequisite: " + name
        )
        resolve(facts, name, None, (*trail, key), seen)
    seen.add(key)
    return row


def amend(book, change):
    fields(change, {"key", "state", "ref"}, {"value", "allow", "depends", "replaces"})
    key = safe_id(change["key"])
    state = change["state"]
    need(state in STATES, "Bad decision state")
    clean(change["ref"], 260)
    rows = book["facts"]
    prior = rows.get(key)
    current_id = prior["version"] if prior else None
    if "replaces" in change:
        need(prior and change["replaces"] == current_id, "Stale replacement target: " + key)
    event = dict(change)
    allowed, dependencies = [], {}
    if state in BINDING or state == "proposed":
        clean(change.get("value"), 2400)
        if state in BINDING:
            recipients = strings(change.get("allow"), 24)
            need(recipients, "Choose authorized job IDs")
            allowed = sorted(safe_id(k) for k in recipients)
        for dependency in strings(change.get("depends", []), 24):
            need(safe_id(dependency) != key, "Self dependency")
            dependencies[dependency] = resolve(rows, dependency)["version"]
    else:
        need(
            not ({"value", "allow", "depends"} & change.keys()),
            "Only active facts may carry a value",
        )
    if state == "proposed":
        need(
            not ({"replaces", "allow"} & change.keys()),
            "A proposal cannot release or override evidence",
        )
    if prior and state != "proposed" and "replaces" not in change:
        state = "conflict"
    if prior and state == "observed" and prior["state"] in ("confirmed", "conflict", "withdrawn"):
        state = "conflict"
    book["revision"] += 1
    event.update(sequence=book["revision"], prior=current_id, effective=state, basis=dependencies)
    version = digest(event)[:24]
    if state != "proposed":
        row = {"version": version, "state": state, "depends": {}, "allow": []}
        if state in BINDING:
            row.update(value=change["value"], depends=dependencies, allow=allowed)
        rows[key] = row
        if state in BINDING:
            resolve(rows, key)
    return event, {"key": key, "state": state, "version": version}


def record(root, project, changes):
    need(isinstance(changes, list) and 1 <= len(changes) <= 100, "Supply 1–100 decisions in order")
    base = folder(root, True)
    need(
        not base.resolve().is_relative_to(Path(__file__).resolve().parents[1]),
        "Store decisions outside the skill",
    )
    d = folder(base / safe_id(project), True)
    with exclusive(d):
        book = current(d)
        rows = [amend(book, c) for c in changes]
        need(len(encode(book)) < 4_000_000, "Decision index too large")
        history = folder(d / "history", True)
        entry = {"at": now(), "previous": book.get("head"), "events": [r[0] for r in rows]}
        book["head"] = digest(entry)
        p = history / (book["head"] + ".json")
        if not p.exists():
            save(p, entry)
        else:
            need(digest(read(p, 1_000_000)) == book["head"], "Changed history")
        save(d / "current.json", book)
    return {"revision": book["revision"], "changes": [r[1] for r in rows]}


def describe(root, project, key):
    facts = current(folder(folder(root) / safe_id(project)))["facts"]
    row = facts.get(safe_id(key))
    need(row, "Missing decision")
    try:
        resolve(facts, key)
        status = "active"
    except ValueError as exc:
        status = str(exc)
    return {
        "key": key,
        "version": row["version"],
        "state": row["state"],
        "status": status,
        "depends": row["depends"],
        "allow": row["allow"],
    }


def attach(project, scope):
    if not any(j.get("needs") for j in scope["jobs"].values()):
        return scope
    scope = deepcopy(scope)
    facts = current(project)["facts"]
    for job in scope["jobs"].values():
        for key in job.get("needs", []):
            data = resolve(facts, key, job["id"])
            job.setdefault("facts", {})[key] = data["value"]
            job.setdefault("versions", {})[key] = data["version"]
    return scope


def stale(project, scope):
    if not any(j.get("needs") for j in scope["jobs"].values()):
        return {}
    facts = current(project)["facts"]
    invalid = {}
    for job in scope["jobs"].values():
        for key in job.get("needs", []):
            try:
                row = resolve(facts, key, job["id"])
                need(
                    job["versions"][key] == row["version"] and job["facts"][key] == row["value"],
                    "Decision changed: " + key,
                )
            except ValueError as exc:
                invalid.setdefault(job["id"], []).append(str(exc))
    return invalid
