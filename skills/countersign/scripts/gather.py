"""Check all writer returns against current routed evidence and stage a separate candidate."""

import argparse
import sys
import json
from pathlib import Path

# Isolated Python omits the script directory. Resolve only this trusted installation.
if __name__ == "__main__" and (sys.flags.isolated or getattr(sys.flags, "safe_path", False)):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from context import payload, project, shape
from rules import checks, digest, encode, folder, link, make_private, need, read, safe_id, unpack


def inspect_returns(board, sources, replies):
    """Emit at most one repair list per affected owner. Never interpret a returned command."""
    shape(board, ("project", "rules", "jobs", "facts"))
    jobs = board["jobs"]
    need(isinstance(jobs, dict) and 1 <= len(jobs) <= 32, "Expected 1–32 owners")
    folder(replies)
    names = {safe_id(k) + ".json" for k in jobs}
    need(
        all(p.name in names for p in replies.iterdir()), "Unassigned files in the returns directory"
    )
    issues = {}
    candidate = {}
    receipts = {}
    for owner in sorted(jobs):
        current = project(board, owner, sources)
        expected = payload(current)["id"]
        path = replies / (owner + ".json")
        if not path.exists():
            issues[owner] = ["Missing return"]
            continue
        try:
            reply = read(path, 200_000)
            shape(reply, ("id", "files"))
            need(reply["id"] == expected, "Stale return. Recheck this assignment.")
            spec = {"outputs": {name: {"max_chars": 80_000} for name in current["job"]["outputs"]}}
            files = unpack(encode({"files": reply["files"]}).decode("utf8"), spec)
            failures = checks(files, spec)
        except (ValueError, TypeError, OSError, RecursionError, OverflowError) as exc:
            issues[owner] = [str(exc) if type(exc) is ValueError else "Unreadable return"]
            continue
        if failures:
            issues[owner] = failures
            continue
        receipts[owner] = {"id": expected, "content": digest(files)}
        candidate.update(files)
    return issues, receipts, {} if issues else candidate


def gather(board_path, sources, replies, output=None):
    board = read(board_path, 2_000_000)
    issues, receipts, files = inspect_returns(board, sources, replies)
    report = {
        "ready_for_review": not issues,
        "repair": issues,
        "receipts": receipts,
        "file_count": len(files),
        "staged": False,
    }
    if output is not None and not issues:
        path = output.absolute()
        folder(path.parent)
        need(not path.exists() and not link(path), "Choose a new candidate directory")
        # The caller owns a private, stable parent. An interrupted write lacks a success report.
        make_private(path)
        for name, text in files.items():
            with (path / name).open("xb") as f:
                f.write(text.encode("utf8"))
        report["staged"] = True
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("replies", type=Path)
    parser.add_argument("--sources", type=Path)
    parser.add_argument(
        "--out", type=Path, help="new private staging directory, never the live tree"
    )
    args = parser.parse_args()
    try:
        report = gather(args.board, args.sources, args.replies, args.out)
        print(json.dumps(report, indent=2))
        return 0 if report["ready_for_review"] else 1
    except (OSError, TypeError, ValueError, RecursionError, OverflowError) as error:
        parser.error(str(error) if type(error) is ValueError else "Cannot read or stage delivery")


if __name__ == "__main__":
    raise SystemExit(main())
