# Countersign

**One lead. One writer per file. Only the changes go back.**

[中文](README.zh-CN.md) · [Skill](SKILL.md) · [File protocol](references/protocol.md) · [Measurements](benchmarks/README.md)

Countersign helps a lead decide when to split a task, route work to the right reviewer and check that the files integrated are the ones approved. It works with people or agents exchanging small text files. Python 3.10+, standard library only. The default workflow stays offline.

## Decide whether to delegate

The lead owns the user conversation and the final result. Assign independent work directly. Add a group lead only to combine at least two contributions into a deliverable of their own. A reviewer sees direct reports on their board, with the evidence below each report checked recursively.

```sh
python scripts/dispatch.py plan project --spec ../plan.json
python scripts/dispatch.py plan project --spec ../plan.json --commit
python scripts/dispatch.py board project
```

The [plan format](references/protocol.md#team-plan) records estimated solo time, coordination overhead and the work assigned to each owner. The first command is a dry run. Commit only if the estimate makes sense. A plan stays solo if splitting would take as long, increase total work or leave no independent tasks. The estimates assume available workers. The CLI does not start a team.

## Hand off one job

Use a planned job or skip planning for a standalone exchange. Run from the repository root. Keep [task, reply and review files](references/protocol.md#job-specification) in a private location.

```sh
python scripts/dispatch.py create project task --spec ../task.json
python scripts/dispatch.py issue project task
python scripts/dispatch.py receive project task --reply ../reply.json
python scripts/dispatch.py status project task
```

Inspect the packet before sharing it. A late reply from an earlier round cannot replace the current draft. Read the returned `phase`. A successful receipt can still report `failed`.

**Need a correction?** Collect all findings in one note. Run `revise project task --note ../changes.txt --only section.md`, then issue and receive again. Omit `--only` for a full rewrite. Unchanged drafts stay local during a scoped revision. The complete set is checked again after merging.

**Ready to accept?** Independently check each criterion and record the evidence with the current `review_id`. Integrate the accepted files yourself, then compare them with the target.

```sh
python scripts/dispatch.py accept project task --review ../review.json
python scripts/dispatch.py verify project task
python scripts/dispatch.py finish project task --against ../target --note ../result.txt
```

## What changes in practice?

In a [reproducible local comparison](benchmarks/README.md), correcting one of eight equal files reduced the revision exchange from **33,185 to 4,653 bytes**. Correcting all eight saved nothing. Final files matched in every case. These figures measure serialized messages. Timing, model usage and pass rates require separate trials.

## Limits and verification

- A job handles up to eight text files. Checks cover names, content rules and selected syntax. A reviewer still has to establish correctness.
- Local records include plaintext drafts. Digests help catch accidental edits. Anyone with write access to the whole store can rewrite records. Reporting lines do not authenticate users.
- [Optional direct delivery](references/protocol.md#optional-direct-delivery) requires explicit authorization. Offline tests simulate that adapter. No live account was used to validate it.
- For skill discovery, place this repository in a folder named `countersign` under your skills directory. Keep `scripts/` and `references/` alongside [SKILL.md](SKILL.md).

Run `python -B -m unittest discover -s tests -v` to check planning, stale replies, revisions, interruption recovery and integration integrity.

---

© [XKX](https://kexiangxiong.com)
