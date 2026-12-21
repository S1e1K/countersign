"""Compare two local input snapshots. Never replay superseded content to a fresh reader."""

from __future__ import annotations

import hashlib
from pathlib import Path

import brief
import quick
from rules import clean, encode, folder, need


def add_command(commands):
    p = commands.add_parser("diff", help="Find affected files before reading a prior order")
    p.add_argument("previous", type=Path)
    p.add_argument("inputs", type=Path)
    p.add_argument("--delivery", type=Path, help="Folder of previously approved filenames")
    p.add_argument(
        "--independent",
        action="store_true",
        help="Assert one same-stem source per output and all unmatched sources shared",
    )
    p.add_argument("--shared", action="append", help="Additional sources used by every output")
    p.add_argument(
        "--records", help="Compare a named JSON record per output stem, plus explicit shared files"
    )
    p.add_argument("--read", action="store_true", help="Return only necessary, current source text")


def inventory(directory):
    names = quick.inputs(directory)
    base = folder(directory)
    items = {}
    for name in names:
        path = base / name
        need(path.stat().st_size <= brief.MAX_SOURCE, "Oversized input")
        with path.open("rb") as f:
            data = f.read(brief.MAX_SOURCE + 1)
        need(len(data) <= brief.MAX_SOURCE, "Oversized input")
        items[name] = hashlib.sha256(data).hexdigest()
    return items


def records(args):
    need(
        args.delivery and not args.independent,
        "Use --records with --delivery instead of a filename-based comparison",
    )
    outputs = quick.inputs(args.delivery)
    need(outputs, "Select an approved delivery with known output names")
    shared = args.shared or []
    table, prefix = quick.record_table(args.records, shared, outputs)
    selection = {f: prefix + "/" + Path(f).stem for f in outputs}

    def take(root):
        cache = {}
        values = {}
        for pointer in sorted(set(selection.values())):
            source = {"file": table, "pointer": pointer}
            name, text = brief.projection(source, folder(root), cache)
            values[name] = text
        for s in shared:
            values[s] = brief.projection(s, folder(root), cache)[1]
        return values

    before, after = take(args.previous), take(args.inputs)
    changed = {name for name in after if before[name] != after[name]}
    broad = bool(changed.intersection(shared))
    revisit = {f for f, pointer in selection.items() if broad or table + "#" + pointer in changed}
    needed = ({table + "#" + selection[f] for f in revisit} | set(shared)) if revisit else set()
    data = dict(
        scope="named_records",
        added=[],
        removed=[],
        changed=sorted(changed),
        revisit=sorted(revisit),
        unchanged_candidates=sorted(set(outputs) - revisit),
        inputs=sorted(needed),
        shared_changed=broad,
    )
    if args.read:
        data["current"] = {k: after[k] for k in sorted(needed)}
        need(
            len(encode(data["current"])) <= brief.MAX_PACKET,
            "View too large. Request filenames only.",
        )
    need(
        before == take(args.previous)
        and after == take(args.inputs)
        and outputs == quick.inputs(args.delivery),
        "Selected input changed during comparison. Try a stable snapshot.",
    )
    return data


def inspect(args):
    if args.records is not None:
        return records(args)
    before = inventory(args.previous)
    after = inventory(args.inputs)
    added = sorted(after.keys() - before.keys())
    removed = sorted(before.keys() - after.keys())
    changed = sorted(k for k in after.keys() & before.keys() if before[k] != after[k])
    data = {"added": added, "changed": changed, "removed": removed}
    outputs = quick.inputs(args.delivery) if args.delivery else []
    need(not args.independent or outputs, "Independence needs an approved delivery folder")
    shared = set(args.shared or [])
    need(shared <= after.keys(), "Unknown shared source")
    needed = set(after) if changed or added or removed else set()
    impact = set(outputs) if needed or removed else set()
    if added or removed:
        reason = "Input set changed. Check the contract before keeping prior work."
    elif not changed:
        reason = (
            "Same input bytes. Verify that instructions, approval and dependencies are unchanged."
        )
    elif not args.independent:
        reason = "No separation declared. Check all dependencies."
    else:
        mapping = {
            f: [k for k in after if Path(k).stem == Path(f).stem and k not in shared]
            for f in outputs
        }
        common = set(after) - {k for values in mapping.values() for k in values}
        if any(len(keys) != 1 for keys in mapping.values()) or len(
            {keys[0] for keys in mapping.values()}
        ) != len(outputs):
            reason = "Ambiguous mapping. Check all dependencies."
        elif common.intersection(changed):
            reason = "Shared input changed. Check every dependent output."
        else:
            impact = {f for f, keys in mapping.items() if keys[0] in changed}
            needed = set(changed) | common
            reason = "Scoped by declared independence. Check the final join."
    data.update(
        reason=reason,
        revisit=sorted(impact),
        unchanged_candidates=sorted(set(outputs) - impact),
        inputs=sorted(needed),
    )
    if args.read:
        current = {}
        for name in sorted(needed):
            path = args.inputs / name
            value = brief.text_file(path, brief.MAX_PACKET)
            clean(value, brief.MAX_PACKET)
            current[name] = value
            need(
                len(encode(current)) <= brief.MAX_PACKET, "View too large. Request filenames only."
            )
        data["current"] = current
    need(
        after == inventory(args.inputs) and before == inventory(args.previous),
        "Input changed during comparison. Try a stable snapshot.",
    )
    return data
