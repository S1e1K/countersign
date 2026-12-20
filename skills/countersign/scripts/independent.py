"""Collect independent expectations at first submission. No writer receives the other's draft."""

from brief import fields
from rules import clean, digest, encode, need, safe_id


def validate(scope):
    rows = scope.get("expect", [])
    need(isinstance(rows, list) and len(rows) <= 24, "Up to 24 independent questions")
    owners = {n: k for k, job in scope["jobs"].items() for n in job["outputs"]}
    ids = set()
    for r in rows:
        fields(r, {"id", "from", "target", "question"})
        name = safe_id(r["id"])
        need(name not in ids, "Duplicate question")
        ids.add(name)
        clean(r["question"], 600)
        key = safe_id(r["from"])
        p = r["target"]
        need(
            key in scope["jobs"]
            and isinstance(p, list)
            and len(p) == 2
            and isinstance(p[0], str)
            and p[0] in owners
            and owners[p[0]] != key
            and p[0].endswith((".json", ".csv"))
            and isinstance(p[1], str)
            and len(p[1]) <= 250,
            "Use another job's JSON pointer or CSV column",
        )


def verify_assignments(scope, groups):
    authors = {j: a for a, keys in groups.items() for j in keys}
    destinations = {n: authors[k] for k, job in scope["jobs"].items() for n in job["outputs"]}
    for r in scope.get("expect", []):
        need(
            authors[r["from"]] != destinations[r["target"][0]],
            "Independent checks need separate writers. Do not silently turn them into self-checks.",
        )


def questions(s, lane):
    scope = s["scope"]
    return {
        r["id"]: r["question"]
        for r in scope.get("expect", [])
        if r["id"] not in s["predictions"]
        and r["from"] in lane["jobs"]
        and set(scope["jobs"][r["from"]]["outputs"]) & set(lane["todo"])
    }


def answers(s, actor, reply):
    expected = questions(s, s["lanes"][actor])
    received = reply.get("expect", {})
    need(
        isinstance(received, dict) and received.keys() == expected.keys(),
        "Include the requested independent answers, using null for uncertainty",
    )
    new = {}
    for name, value in received.items():
        data = encode(value)
        need(len(data) <= 1800, "Use compact independent answers")
        clean(data.decode("utf8"), 1800)
        new[name] = {"by": actor, "answer": value}
    return new


def check(s, files):
    from cross import matches, owner_map, select
    import csv

    authors = owner_map(s)
    for r in s["scope"].get("expect", []):
        name = r["id"]
        target, pointer = r["target"]
        proof = s["predictions"].get(name)
        need(proof, "Missing independent observation")
        outcome = "unknown"
        if proof["answer"] is not None and authors[target] != proof["by"]:
            try:
                value = select(files[target], target, pointer)
                outcome = "pass" if matches(value, proof["answer"], "equal") else "fail"
            except (LookupError, TypeError, ValueError, StopIteration, RecursionError, csv.Error):
                outcome = "fail"
        s["reviews"]["expect:" + name] = {
            "kind": "expect",
            "status": outcome,
            "by": proof["by"],
            "files": [target],
            "observation": digest(proof["answer"]),
            "question": r["question"],
        }
