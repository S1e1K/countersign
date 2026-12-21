# Countersign

[中文](README.zh-CN.md) · [Changing an order](benchmarks/packing/README.md) · [Parallel repairs](benchmarks/repairs/README.md) · [Skill](skills/countersign/SKILL.md)

If I give a job to two people and spend the evening carrying messages between them, I might as well have done it myself.

What interests me more is what happens when I change my mind halfway through. Who has to hear about it? Which parts can I still use?

## Install

```sh
npx --yes skills@1.11.0 add S1e1K/countersign -p -a codex --copy -y
```

Open a new session in the project. Invoke `$countersign` with the actual job, the conditions for delivery and permission to delegate if appropriate. Ask for a deadline, a token budget, or [both gains together](skills/countersign/references/routing.md#require-both-gains). The lead handles assignments, review and corrections. For Claude Code, substitute `claude-code` for `codex`. Keep the entire `skills/countersign` directory together for a manual install.

The host workflow works without a second account. The optional local tools use Python 3.10+ and the standard library. After a Codex project install, check the whole trip offline.

```sh
python -B .agents/skills/countersign/scripts/cs.py doctor
```

The check changes an assignment mid-flight, rejects the obsolete answer, accepts the unaffected one and restores the verified delivery from disk. It makes zero model calls.

## When the order changes

- **Keep one answerable lead.** The lead does part of the work. Each output has one writer. Independent contributors work in parallel only when the scope and authorization allow it.
- **Keep the evidence local.** Give a writer the current rules and selected inputs. If another result depends on a changed decision, reopen it. An unrelated return can still land. A late answer to the old assignment cannot replace the correction.
- **Check the join.** Where separate records describe the same fact, collect both observations in the first return. Compare them locally. Look for a shared mistake before accepting either. A reviewer gets only the remaining question.
- **Let a small job stay small.** A returning order can reuse approved work. For recurring tasks the runner can choose from comparable first-pass results without making extra calls to learn.

## When does a second writer pay for itself?

I changed [one number](benchmarks/confirmation/README.md) while the work was in flight. All 18 answers still had to be right, down to the file and function. Two writers could keep the unaffected work. Against replacing the entire bundle they saved **13.0% in median time and 11.2% in median tokens**. Both gains held in each of three runs.

Then I let the single writer wait one second for the number. With the same shortened sources, one writer used **23,085 tokens in 9.25 seconds**. Two used **32,943 in 7.73 seconds**. I would wait the second.

The runner can make that choice on repeat work. Set an authorized ceiling of N writers, including the lead. With `work --workers N --prefer both` it needs at least three matched pairs, with both measures improving by more than 5% together in at least two thirds of the pairs. Acceptance, totals and medians must also hold up. Without that evidence it stays solo.

| What I tried | What I learned |
| --- | --- |
| [Change a packing order twice](benchmarks/packing/README.md) | Three writers, one, then three. The sequence fell from 34.38 to 24.34 seconds at 2.13× the tokens. |
| [Let the first finisher start closing](benchmarks/closing/README.md) | A 7.84-second overlap helped. When the lighter assignment was known up front, bundling was faster and cheaper. |
| [Require delegation on three repairs](benchmarks/repairs/README.md) | One helper here, three with Superpowers parallel dispatch. Countersign used 45% fewer median tokens. Solo finished first. |
| [Cut startup context](benchmarks/release/README.md#reduce-startup-context-for-both-sides) | With a text-only role, two writers finished in 40.40 seconds against 58.72 alone. Their inputs alone exceeded the single writer’s total. |
| [Retest a larger repair](benchmarks/release/README.md) | The native team beat solo on time at 3.72× the tokens. Later inputs accounted for 87% of the extra volume. |

[Inputs, checks and per-run tables](benchmarks/README.md) include small samples, failures and interrupted timing. They give me reasons to change how I work. They do not establish a ranking.

## For the person running the job

[Start from files](skills/countersign/references/run.md) · [Handle a correction](skills/countersign/references/decisions.md) · [Set a budget](skills/countersign/references/routing.md) · [Verify a handoff](skills/countersign/references/review.md) · [Account for the work](skills/countersign/references/accounting.md)

The runner previews a plain-text request and a dedicated folder offline. Direct delivery needs an explicit client choice, authorization to share the selected material and a compatible signed-in subscription CLI. [Review access and limits](skills/countersign/references/clients.md) before using it. The local record contains plaintext. It cannot isolate processes that share your operating-system account. A staged draft still needs independent acceptance.

## Before asking for another draft

A second pair of hands can fix a mistake. It can also introduce one on a page I had already checked.

[Look at the evidence](skills/countersign/references/triage.md) first. `cs.py triage` keeps the work that still has support and names one check worth doing next. `cs.py replay` compares two ways of spending the same number of handoffs. It counts rescues and regressions, including cases both choices missed. Unknown outcomes stay visible.

## One catalog

[Catchword](https://github.com/S1e1K/catchword) keeps a story or project intact between sessions. Countersign routes the work. [Colophon](https://github.com/S1e1K/colophon) checks the ZIP before it leaves. The [catalog](.agents/plugins/marketplace.json) lists all three.

## Give each reader the right lines

On three lookups, [pinned passages](skills/countersign/references/context.md#pin-a-passage) cut the evidence packets from **10,699 to 1,203 tokens**. All six answers were correct. Total worker usage fell 8.4% including cached input. Finding the ranges and coordinating people were outside this check.

© [XKX](https://kexiangxiong.com)
