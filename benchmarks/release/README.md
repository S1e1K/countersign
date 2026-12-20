# Three repairs, two ways to deliver them

I went back to a task where a parallel workflow had beaten a single developer on time. It is a retest on a known workload. The [brief](fixture/project/BRIEF.md) asks for repairs to three Python modules and six or more new regression tests. Each new suite must fail on its original module and pass on the repaired version.

## Working in the repository

| T · native workflow | Passed | Helpers per run | Median seconds | Median tokens | Total excluding cached input, 3 runs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Solo, free choice of local methods | 3/3 | 0 | 59.578 | 67,137 | 51,630 |
| Superpowers parallel dispatch | 3/3 | 3 | 55.189 | 322,316 | 120,932 |
| Countersign | 3/3 | 2 | 53.885 | 249,655 | 106,155 |

Countersign finished ahead of solo in three rotations. It took **9.6% less median time** and **3.72× the median tokens**. Against the [reference skill](https://github.com/obra/superpowers/blob/522986dabe61efd8bee711a6ffe30df679cf6195/skills/dispatching-parallel-agents/SKILL.md), it finished earlier twice and used fewer tokens three times. The median time difference was 2.4%. Three rotations are too few to draw a broad speed ranking.

The [timing ledger](timing.csv) helps explain the bill. Relative to solo across the three runs, Countersign used 534,260 additional tokens. Of those, **464,971 (87.0%)** were inputs after each participant's first generation step. First inputs accounted for 65,707 and additional outputs for 3,582. Later inputs include useful test results, cached context and new evidence. This breakdown cannot identify the fraction that could have been removed.

The [native measurements](measurements.csv) include every observed participant. Both workflows received one copy of their instructions and had to choose one to three fresh helpers. The solo worker could use the available workspace tools without delegating. See the [frozen instruction identifiers](../packing/README.md#measurement-boundary). Same Windows environment, subscription CLI, medium effort, 420-second cutoff. New workspace each time. Launch order was solo, reference, Countersign, rotating left once per round. Time ends at submission after the participants' own testing. External scoring is separate. Rows beginning with P in the timing ledger belong to the [invoice study](../repairs/README.md), whose published time includes scoring.

## Deliver the six files in one pass

The next question was how many steps I could remove. I turned the brief into a [file request](request.json). The client sent each writer only its own module contracts and locked tests, collected the files, then checked them locally. No workspace tools, interactive testing, follow-ups, extra planning call or model-written handoff. This changes the interface and assumes the assignment was prepared in advance. Compare within a batch.

| Batch | Writers | Passed | Median seconds to return | Median tokens | Mutations caught / scored |
| --- | ---: | ---: | ---: | ---: | ---: |
| Q · file return | 1 | 2/3 | 64.642 | 13,886 | 36/36 |
| Q | 2 | 3/3 | 39.440 | 23,976 | 54/54 |
| Q | 3 | 3/3 | 32.820 | 33,969 | 54/54 |
| G · constrained file names and ticket | 1 | 3/3 | 63.402 | 14,059 | 54/54 |
| G | 2 | 3/3 | 39.079 | 24,051 | 54/54 |
| G | 3 | 3/3 | 29.830 | 34,177 | 54/54 |

Q23 failed receipt validation. The starter files scored 6/50, 18 probes were unscored, and the full 61.830 seconds and 13,857 tokens remain in the results. The original response was unavailable, so I cannot diagnose the exact cause. G subsequently used a closed output schema for whole-text file groups. It passed every run. The batches ran at different times. Their results cannot isolate the effect of the schema.

Under G, two writers took **38.4% less time** with **71.1% more tokens** than one writer using that same interface. Both parallel groups used less time and fewer tokens than the unrestricted native solo median above. That difference includes the workflow change. The least expensive successful G route used a single writer.

[Return measurements](returns.csv) · [Per-call usage and assignment](calls.csv). For two writers the lead owns changes and retest and the partner owns routes. For three, the third takes retest. Order 1–2–3, 2–3–1, 3–1–2 in both batches. Medium effort and a 210-second per-call timeout. No retry. `ms` ends at the client command. `offline_ms` records local review work separately, including `external_ms`. Calls show their share of token volume. Shares do not measure causal contribution or hardware load. Tokens count all input, including cache, plus output, including reasoning where available.

## Reduce startup context for both sides

The final batch, H, switches both groups to the [text-only role](../../skills/countersign/references/clients.md#a-smaller-role-for-text-work) on the same CLI. It keeps the schema, files, effort, assignments and sandbox. The role adds 447 bytes to each recorded request. I set a stop rule before H11. If the first pair's input exceeded 16,000 tokens, the test would stop there. It came to 13,989. All six trials ran, in order 2–1, 1–2, 2–1. Further failure accounting and routing limits landed after these measurements. No test used a paid retry.

| H · same text role | Passed | Median seconds to return | Median input | Median total | Mutations caught |
| --- | ---: | ---: | ---: | ---: | ---: |
| One writer | 3/3 | 58.719 | 7,565 | 10,315 | 54/54 |
| Two writers | 3/3 | 40.396 | 13,989 | 17,196 | 54/54 |

Compared with the earlier G medians, two writers used 28.5% fewer tokens, one writer 26.6% fewer. The two-person median time edged up. This is a comparison across batches.

Within H the pair saved **31.2% in median time** and used **66.7% more tokens**. Even with zero tokens for their replies, the two writers' observed input would exceed the entire single-writer return in all three rounds. The median reduction needed to clear the joint per-round token threshold is 7,397 tokens. Further trimming the reply alone cannot do that on these inputs.

## Check the evidence

```sh
python -B benchmarks/release/report.py
python -B benchmarks/paired.py
python -I -B -X utf8 benchmarks/release/score.py --self-test
```

The first two commands reconcile the tables without running submitted code. The third exercises the bundled grader controls. The file score counts 40 [additional checks](fixture/checks.py), six locked tests, three regression reversals and one integrity check. The complete suite must also pass together. [Eighteen mutations](fixture/probes.json) independently probe the new tests. Each native workflow caught all 54 across its three runs.

To assess a new solution, copy only the starter files under `fixture/project` into a separate directory. Keep the grader and mutation probes outside it. Use Python 3.12 and `python -I -B -X utf8 benchmarks/release/score.py --trusted-submission DIR` on six reviewed files or the completed project. This executes Python from the submission. Use a separate sandbox for unfamiliar code. The published data supports recalculation. It cannot reconstruct provider receipts or authenticate private sessions.
