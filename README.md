# Countersign

[中文](README.zh-CN.md) · [Changing an order](benchmarks/packing/README.md) · [Parallel repairs](benchmarks/repairs/README.md) · [Skill](skills/countersign/SKILL.md) · [Standalone engine · R39](skills/countersign/engine/README.md)

**Multi-agent orchestration and incremental scheduling**

Route work by dependency, validate returns by revision and reschedule only the branches invalidated by a change.

## Selective reassignment · 33.3% fewer median tokens

In [three paired runs](benchmarks/packing/README.md), one of three depots received a correction during processing. Selective reassignment cut model calls from six to four per run against a full restart. Both policies passed every delivery check. This comparison isolates two scheduling policies inside Countersign.

Multi-agent orchestration. Across [three parallel repair trials](benchmarks/repairs/README.md), Countersign used 45% fewer median tokens and took 12.7% less median time than Superpowers.

## Project installation

```sh
npx --yes skills@1.11.0 add S1e1K/countersign -p -a codex --copy -y
```

Start a new session in the project. For Claude Code replace `codex` with `claude-code`.

Invoke `$countersign` with the deliverables, acceptance criteria and permissions. The lead works alone by default. For parallel work, specify a participant limit and an optimization target. Optional local tools use the Python 3.10+ standard library.

## Execution policy

| Stage | Mechanism | Effect |
| --- | --- | --- |
| Routing | [Budget and matched history](skills/countersign/references/routing.md) | Filter by total tokens, latency or both |
| Dispatch | [Evidence scoping](skills/countersign/references/context.md) | Bound inputs by file, line range or field |
| Revision | [Dependency invalidation](skills/countersign/references/decisions.md) | Revoke stale assignments and retain valid outputs |
| Acceptance | [Cross-file review](skills/countersign/references/review.md) | Reconcile shared fields and record evidence against the final revision |

## Performance envelope

In [three paired repair runs](benchmarks/repairs/README.md) with mandatory delegation, Countersign used **45.0% fewer median tokens** and **12.7% less median time** than Superpowers parallel dispatch. The workflows used one and three helpers respectively. The solo baseline was fastest and used the fewest tokens on this task.

[Solo execution](skills/countersign/references/solo.md) can reuse state with [Catchword](https://github.com/S1e1K/catchword). The [local runner](skills/countersign/references/run.md) previews assignments offline. [External clients](skills/countersign/references/clients.md) require explicit authorization for the selected evidence. Local records are plaintext and processes under the same account may access them.

Offline diagnostics

```sh
python -B .agents/skills/countersign/scripts/cs.py doctor
```

## Scheduling policy

[Superpowers](https://github.com/obra/superpowers/blob/main/skills/dispatching-parallel-agents/SKILL.md) dispatches independent tasks in parallel. Countersign adds revision control during execution, selective reassignment, cross-file checks and replayable delivery records.

© [XKX](https://kexiangxiong.com)
