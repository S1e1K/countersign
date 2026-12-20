# Countersign

[中文](README.zh-CN.md) · [What I measured](benchmarks/field.md) · [Skill](skills/countersign/SKILL.md)

If I give a job to two people and spend the evening carrying messages between them, I might as well have done it myself.

I wrote Countersign to keep one person responsible for the result. The lead works on a piece of the job, gives each writer the evidence they need, and checks the assembled work. On a short job the lead can simply finish it.

## Install in this project

```sh
npx --yes skills@1.11.0 add S1e1K/countersign -p -a codex --copy -y
```

Open the project in a new session. Give Countersign the actual job, what must hold at delivery, and whether a team is authorized. The lead handles routing and corrections. You can use the workflow in plain conversation. The local helpers use Python 3.10+ and its standard library.

Update with `npx --yes skills@1.11.0 update countersign -p -y`.

## What a second reader gets

I keep the history. A new writer gets the current rules, their part of the work, and the relevant source passages. Someone returning to the same assignment can take just the changes if they still have the right version. A withdrawal travels with the update.

- [Route evidence and collect returns](skills/countersign/references/context.md). Refresh a stale view. Keep intact contributions when another writer needs a correction.
- [Review a separate handoff](skills/countersign/references/protocol.md). Tie acceptance to the files and check the integrated target.
- [Account for the work](skills/countersign/references/accounting.md). Compare all participants’ usage with the checks that fail when their changes are removed.

The local tools do not read chat history or start workers on their own. The host must support delegation. Optional direct delivery requires a separate account, authorization and an explicit send action.

## When I would split the work

On a six-module repair, three writers with a local controller finished in about half the time of a single writer using the same shortcut. They still used more than twice the tokens. On a source review, giving each reader just the relevant current files roughly halved group input compared with replaying the archive to everyone.

I keep the solo result in the [run record](benchmarks/field.md). It is the number a team has to beat.

## One catalog

To install through the Codex plugin catalog instead, register XKX once. Add the tools you want. [Colophon](https://github.com/S1e1K/colophon) checks static site deliveries.

```sh
codex plugin marketplace add S1e1K/countersign
codex plugin add countersign@xkx
codex plugin add colophon@xkx
```

Refresh the catalog with `codex plugin marketplace upgrade xkx`. Choose one installation route per tool. A catalog refresh alone does not verify the installed version.

© [XKX](https://kexiangxiong.com)
