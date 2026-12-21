"""Project the minimum permitted text. A brief cannot grant access to a provider or a tool."""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from rules import FILE, RESERVED, checks, clean, decode, digest, encode, folder, link, need, safe_id

MAX_SOURCE = 2_000_000
MAX_PACKET = 72_000
MAX_TOTAL = 300_000
MAX_OUTPUT = 180_000


def fields(obj, required, optional=()):
    need(
        isinstance(obj, dict) and set(required) <= obj.keys() <= set(required) | set(optional),
        "Missing or unexpected fields. Check the brief format.",
    )


def filename(name):
    need(
        isinstance(name, str)
        and FILE.fullmatch(name)
        and not RESERVED.fullmatch(name.split(".")[0]),
        "Expected a flat, portable text filename",
    )
    return name


def strings(items, limit=12):
    need(isinstance(items, list) and len(items) <= limit, "Expected a short list")
    for s in items:
        clean(s, 600)
    need(len(items) == len(set(items)), "Duplicate constraint")
    return items


def text_file(path, maximum=MAX_SOURCE, *, keep_bom=False):
    p = Path(path)
    folder(p.parent)
    need(
        p.is_file() and not link(p) and p.stat().st_nlink == 1 and p.stat().st_size <= maximum,
        "Missing, linked or oversized input",
    )
    raw = p.read_bytes()
    need(len(raw) <= maximum, "Oversized input")
    return raw.decode("utf-8" if keep_bom else "utf-8-sig")


def projection(ref, base, cache):
    """Slice before inclusion and privacy screening. Unselected text stays in this process."""
    need(base is not None, "Supply --sources with a trusted directory")
    library = isinstance(ref, dict) and "view" in ref
    record = isinstance(ref, dict) and "pointer" in ref
    if isinstance(ref, str):
        name = filename(ref)
        span = None
    elif record:
        fields(ref, {"file", "pointer"})
        name = filename(ref["file"])
        need(name.endswith(".json"), "Select named records from JSON files only")
        span = None
    elif library:
        fields(ref, {"file", "view"})
        need(ref["view"] == "python-library", "Unknown source view")
        name = filename(ref["file"])
        span = None
    else:
        fields(ref, {"file", "lines"})
        name = filename(ref["file"])
        span = ref["lines"]
        need(
            isinstance(span, list) and len(span) == 2 and all(type(x) is int for x in span),
            "Use inclusive one-based line limits",
        )
    if name not in cache:
        need(len(cache) < 48, "Too many sources")
        cache[name] = (text_file(base / name, keep_bom=not name.endswith((".json", ".csv"))), {})
    data, memo = cache[name]
    if record:
        from record_view import select

        data = select(data, ref["pointer"], memo)
        name += "#" + ref["pointer"]
    if library:
        from library_view import project

        data = project(data, name)
        name += "#library"
    if span:
        lines = data.splitlines(keepends=True)
        a, b = span
        need(1 <= a <= b <= len(lines), "Line limits outside the source")
        data = "".join(lines[a - 1 : b])
        name = f"{name}#{a}-{b}"
    clean(data, MAX_PACKET)
    return name, data


def contract(rule, name):
    fields(rule, (), {"contains", "forbid", "keys", "header", "max_chars", "min_chars"})
    for key in ("contains", "forbid", "keys", "header"):
        strings(rule.get(key, []), 32)
    lo, hi = rule.get("min_chars", 1), rule.get("max_chars", 80000)
    need(type(lo) is type(hi) is int and 1 <= lo <= hi <= 80000, "Invalid character limits")
    need(not set(rule.get("contains", [])) & set(rule.get("forbid", [])), "Conflicting constraints")
    for key, ext in (("keys", ".json"), ("header", ".csv")):
        if key in rule:
            need(name.endswith(ext) and rule[key], "Declare keys on JSON or header on CSV only")


def prepare(brief, sources=None):
    fields(brief, {"project", "goal", "jobs"}, {"rules", "links", "sums", "expect"})
    safe_id(brief["project"])
    clean(brief["goal"], 3000)
    strings(brief.get("rules", []))
    need(isinstance(brief["jobs"], list) and 1 <= len(brief["jobs"]) <= 24, "Supply 1–24 jobs")
    root = folder(sources) if sources is not None else None
    names, cache, jobs, evidence = set(), {}, {}, {}
    total = 0
    for raw in brief["jobs"]:
        fields(
            raw,
            {"id", "goal", "outputs"},
            {"sources", "checks", "require", "patch", "bind", "needs"},
        )
        key = safe_id(raw["id"])
        need(key not in jobs, "Duplicate job")
        clean(raw["goal"], 3000)
        job = dict(raw)
        strings(job.get("checks", []))
        for fact in strings(job.get("needs", []), 24):
            safe_id(fact)
        out = job["outputs"]
        need(isinstance(out, list) and 1 <= len(out) <= 8, "Supply 1–8 outputs per job")
        for name in out:
            need(filename(name).lower() not in names, "One writer per output")
            names.add(name.lower())
        fields(job.get("require", {}), (), out)
        for name, rule in job.get("require", {}).items():
            contract(rule, name)
        refs = raw.get("sources", [])
        need(isinstance(refs, list) and len(refs) <= 24, "Supply at most 24 source selections")
        job["sources"] = []
        for ref in refs:
            name, text = projection(ref, root, cache)
            need(name not in job["sources"], "Duplicate source selection")
            job["sources"].append(name)
            if name not in evidence:
                evidence[name] = text
                total += len(encode(text))
                need(total <= MAX_TOTAL, "Selected material exceeds 300 KB. Narrow the sources.")
        fields(job.get("patch", {}), (), out)
        for name, base in job.get("patch", {}).items():
            need(
                filename(base) in job["sources"] and name.split(".")[-1] == base.split(".")[-1],
                "Patch needs a complete selected source with the same extension",
            )
        fields(job.get("bind", {}), (), out)
        for name, bindings in job.get("bind", {}).items():
            need(
                name.endswith(".json")
                and name not in job.get("patch", {})
                and isinstance(bindings, dict)
                and 1 <= len(bindings) <= 12,
                "Bind fields only in new JSON objects",
            )
            for field, source in bindings.items():
                clean(field, 120)
                need(
                    filename(source).endswith(".json") and source in job["sources"],
                    "Bind only selected whole JSON sources",
                )
                encode(decode(evidence[source]))
                keys = job.get("require", {}).get(name, {}).get("keys")
                need(keys is None or field in keys, "Bound field outside output contract")
        jobs[key] = job
    scope = dict(goal=brief["goal"], rules=brief.get("rules", []), jobs=jobs, evidence=evidence)
    if "expect" in brief:
        import independent

        scope["expect"] = brief["expect"]
        independent.validate(scope)
    if "sums" in brief:
        from cross import validate_sums

        scope["sums"] = brief["sums"]
        validate_sums(scope)
    if "links" in brief:
        from cross import policies

        scope["links"] = brief["links"]
        policies(scope)
    need(len(encode(scope)) <= MAX_TOTAL + 64_000, "Brief too large")
    return scope


def fingerprint(scope, job):
    questions = [r for r in scope.get("expect", []) if r["from"] == job["id"]]
    return digest(
        [
            scope["goal"],
            scope["rules"],
            job,
            questions,
            {s: scope["evidence"][s] for s in job["sources"]},
        ]
    )


def validate_body(name, body, rule):
    need(
        isinstance(body, str) and body.removeprefix("\ufeff").strip() and body != "<UTF-8 text>",
        "Blank or placeholder result",
    )
    clean(body, 80000)
    need(len(body.encode("utf8")) <= MAX_OUTPUT, "Result too large")
    problems = checks({name: body}, {"outputs": {name: {"max_chars": 80000, **rule}}})
    try:
        if name.endswith(".json"):
            value = decode(body)
            encode(value)  # reject infinity from a valid but overflowing numeric literal
            if "keys" in rule and (not isinstance(value, dict) or set(value) != set(rule["keys"])):
                problems.append("JSON keys differ")
        if name.endswith(".csv"):
            rows = csv.reader(io.StringIO(body, newline=""), strict=True)
            header = next(rows)
            if (
                not header
                or header != rule.get("header", header)
                or any(len(r) != len(header) for r in rows)
            ):
                problems.append("CSV header or column count differs")
    except (ValueError, OverflowError, StopIteration, RecursionError, csv.Error):
        problems.append("Invalid structured data")
    return problems


def apply_edits(base, edits):
    """Resolve every old string against the same original. Never cascade edits."""
    need(isinstance(edits, list) and len(edits) <= 40, "Expected up to 40 exact edits")
    spans = []
    for pair in edits:
        need(
            isinstance(pair, list) and len(pair) == 2 and all(isinstance(v, str) for v in pair),
            "Expected pairs of old and new text",
        )
        old, new = pair
        pos = base.find(old)
        need(old and pos >= 0 and base.find(old, pos + 1) < 0, "Anchor missing or ambiguous")
        spans.append((pos, pos + len(old), new))
    end = 0
    parts = []
    for start, stop, replacement in sorted(spans):
        need(start >= end, "Overlapping edits")
        parts.extend((base[end:start], replacement))
        end = stop
    return "".join(parts) + base[end:]


def parse_reply(text):
    need(isinstance(text, str) and len(text.encode("utf8")) <= MAX_OUTPUT, "Reply exceeds 180 KB")
    text = text.strip()
    if text.startswith("\x60\x60\x60") and text.endswith("\x60\x60\x60"):
        text = re.sub(r"^\x60{3}(?:json)?\s*", "", text[:-3], count=1, flags=re.I)
    obj = decode(text)
    encode(obj)
    fields(obj, {"ticket", "files"}, {"expect"})
    need(isinstance(obj["files"], dict), "Missing files")
    return obj
