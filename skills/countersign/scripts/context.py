"""Route current evidence to one writer. Restore only from an acknowledged view."""

import argparse
import re
import sys
from copy import deepcopy
from pathlib import Path

# Isolated Python omits the script directory. Resolve only this trusted installation.
if __name__ == "__main__" and (sys.flags.isolated or getattr(sys.flags, "safe_path", False)):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from rules import FILE, RESERVED, clean, digest, encode, folder, link, need, read, safe_id

LIMIT = 160_000
HEX = re.compile(r"[0-9a-f]{64}\Z")


def shape(obj, fields):
    need(isinstance(obj, dict) and set(obj) == set(fields), "Unexpected fields in context data")


def name_ok(name):
    need(
        isinstance(name, str)
        and FILE.fullmatch(name)
        and not RESERVED.fullmatch(name.split(".")[0]),
        "Use a flat, supported text filename",
    )


def strings(items, n, chars):
    need(isinstance(items, list) and 1 <= len(items) <= n, "Invalid list length")
    for text in items:
        clean(text, chars)
    need(len(set(items)) == len(items), "Repeated entry")


def validate_header(view):
    for k in ("project", "owner"):
        safe_id(view[k])
    strings(view["rules"], 24, 2000)
    job = view["job"]
    shape(job, ("goal", "outputs", "checks"))
    clean(job["goal"], 3000)
    strings(job["checks"], 24, 1200)
    strings(job["outputs"], 32, 96)
    for filename in job["outputs"]:
        name_ok(filename)
    need(len({s.casefold() for s in job["outputs"]}) == len(job["outputs"]), "Repeated output")


def validate_view(view):
    shape(view, ("project", "owner", "job", "rules", "facts"))
    validate_header(view)
    facts = view["facts"]
    need(isinstance(facts, dict) and len(facts) <= 512, "Too many facts")
    for key, evidence in facts.items():
        safe_id(key)
        shape(evidence, ("source", "text"))
        clean(evidence["source"], 240)
        clean(evidence["text"], 80_000)
    need(
        len(encode(view)) <= LIMIT, "View too large. Split the job without truncating requirements."
    )
    return view


def _location(filename, lines):
    name_ok(filename)
    need(type(lines) is list and len(lines) == 2 and all(type(n) is int for n in lines)
         and 1 <= lines[0] <= lines[1] <= 2_000_000, "Invalid inclusive line range")
    return f"{filename}#L{lines[0]}-L{lines[1]}"


def _read_source(root, filename, lines=None):
    need(root is not None, "A reviewed source directory is required")
    path = folder(root) / filename
    maximum = LIMIT if lines is None else 2_000_000
    need(not link(path) and path.is_file() and path.stat().st_size <= maximum,
         "Missing, linked or oversized evidence")
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    need(len(data) <= maximum, "Oversized evidence")
    value = data.decode("utf-8-sig")
    if lines is None:
        return dict(source=filename, text=value)
    locator = _location(filename, lines)
    # Only LF and CRLF end a line. Preserve the selected text and line endings.
    start = 0
    for _ in range(lines[0] - 1):
        start = value.find("\n", start) + 1
        need(start > 0, "Range outside source")
    end = start
    for _ in range(lines[1] - lines[0] + 1):
        need(end < len(value), "Range outside source")
        offset = value.find("\n", end)
        end = len(value) if offset < 0 else offset + 1
    return dict(source=locator, text=value[start:end])


def pin(path, lines, owners):
    """Make a board entry for explicitly reviewed lines. No content in the receipt."""
    path = Path(path)
    _location(path.name, lines)
    strings(owners, 32, 48)
    for owner in owners:
        safe_id(owner)
    entry = _read_source(path.parent, path.name, lines)
    clean(entry["text"], 80_000)
    return dict(to=owners, file=path.name, lines=lines, pin=digest(entry))


def project(board, owner, root=None):
    """Only open evidence explicitly routed to this owner. No chat or repository scan."""
    shape(board, ("project", "rules", "jobs", "facts"))
    jobs = board["jobs"]
    need(isinstance(jobs, dict) and 1 <= len(jobs) <= 32 and owner in jobs, "Unknown owner")
    taken = set()
    for role, job in jobs.items():
        validate_header(dict(project=board["project"], rules=board["rules"], owner=role, job=job))
        for filename in job["outputs"]:
            need(filename.casefold() not in taken, "Each output needs exactly one writer")
            taken.add(filename.casefold())
    facts = board["facts"]
    need(isinstance(facts, dict) and len(facts) <= 512, "Invalid facts")
    chosen = {}
    for key, fact in facts.items():
        safe_id(key)
        need(isinstance(fact, dict), "Expected a routed fact")
        inline = "text" in fact
        scoped = "lines" in fact or "pin" in fact
        if scoped:
            shape(fact, ("to", "file", "lines", "pin"))
            _location(fact["file"], fact["lines"])
            need(isinstance(fact["pin"], str) and HEX.fullmatch(fact["pin"]), "Invalid range pin")
        else:
            shape(fact, ("to", "source", "text") if inline else ("to", "file"))
        audience = fact["to"]
        strings(audience, 32, 48)
        need(all(person in jobs for person in audience), "Unknown recipient")
        if not inline:
            name_ok(fact["file"])
        if owner not in audience:
            continue
        if inline:
            entry = dict(source=fact["source"], text=fact["text"])
        else:
            entry = _read_source(root, fact["file"], fact.get("lines"))
            if scoped:
                need(digest(entry) == fact["pin"], "Source excerpt changed. Review before dispatch.")
        chosen[key] = entry
    return validate_view(
        dict(
            project=board["project"],
            owner=owner,
            job=deepcopy(jobs[owner]),
            rules=list(board["rules"]),
            facts=chosen,
        )
    )


def payload(view, base=None, ack=None, budget=200_000):
    """Every delivery includes all current constraints. Only evidence can be differential."""
    validate_view(view)
    need(type(budget) is int and 0 < budget <= 200_000, "Invalid wire byte limit")
    header = {k: view[k] for k in ("project", "owner", "job", "rules")}
    full = dict(**header, id=digest(view), base=None, drop=[], facts=view["facts"])
    send = full
    if base is not None or ack is not None:
        need(
            base is not None and isinstance(ack, str),
            "Both the retained view and acknowledgement are required",
        )
        validate_view(base)
        need(ack == digest(base), "Retained view does not match the acknowledgement")
        need(all(view[k] == base[k] for k in ("project", "owner")), "Different project or writer")
        # A role change invalidates implied access to the prior assignment.
        if base["job"] == view["job"]:
            previous = base["facts"]
            delta = dict(
                **header,
                id=full["id"],
                base=ack,
                drop=sorted(previous.keys() - view["facts"].keys()),
                facts={k: v for k, v in view["facts"].items() if previous.get(k) != v},
            )
            if len(encode(delta)) < len(encode(full)):
                send = delta
    need(
        len(encode(send)) <= budget,
        "Context exceeds budget. Narrow the assignment or raise its limit.",
    )
    return send


def restore(packet, retained=None):
    shape(packet, ("project", "owner", "job", "rules", "id", "base", "drop", "facts"))
    validate_header(packet)
    need(isinstance(packet["id"], str) and HEX.fullmatch(packet["id"]), "Invalid view ID")
    patch = packet["facts"]
    removed = packet["drop"]
    need(isinstance(patch, dict) and isinstance(removed, list), "Invalid change set")
    facts = {}
    if packet["base"] is None:
        need(not removed, "Unexpected removals in full context")
    else:
        need(retained is not None, "Missing retained view. Request the current full view.")
        validate_view(retained)
        need(digest(retained) == packet["base"], "Stale base. Request the current full view.")
        need(all(retained[k] == packet[k] for k in ("project", "owner", "job")), "Wrong assignment")
        facts = retained["facts"].copy()
        for key in removed:
            safe_id(key)
            need(key in facts and key not in patch, "Invalid withdrawal")
            del facts[key]
    facts.update(patch)
    result = validate_view(
        {**{k: packet[k] for k in ("project", "owner", "job", "rules")}, "facts": facts}
    )
    need(digest(result) == packet["id"], "Incomplete or altered view")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    select = actions.add_parser("pin", help="bind a reviewed, inclusive line range to a fact")
    select.add_argument("source", type=Path)
    select.add_argument("first", type=int)
    select.add_argument("last", type=int)
    select.add_argument("--to", action="append", required=True)
    make = actions.add_parser("view")
    make.add_argument("board", type=Path)
    make.add_argument("owner")
    make.add_argument("--sources", type=Path)
    make.add_argument("--retained", type=Path)
    make.add_argument("--ack")
    make.add_argument("--budget", type=int, default=200_000, help="maximum compact UTF-8 bytes")
    apply = actions.add_parser("restore")
    apply.add_argument("packet", type=Path)
    apply.add_argument("--retained", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "pin":
            result = pin(args.source, [args.first, args.last], args.to)
            sys.stdout.buffer.write(encode(result))
            return
        base = read(args.retained) if args.retained else None
        if args.action == "view":
            view = project(read(args.board, 2_000_000), args.owner, args.sources)
            result = payload(view, base, args.ack, args.budget)
        else:
            result = restore(read(args.packet), base)
        sys.stdout.buffer.write(encode(result))
    except (OSError, TypeError, ValueError, RecursionError, OverflowError) as error:
        parser.error(
            str(error) if type(error) is ValueError else "Cannot read or validate context input"
        )


if __name__ == "__main__":
    main()
