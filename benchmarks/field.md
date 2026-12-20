# How much does a second reader cost?

Three runs per approach. Seconds, tokens and prompt bytes are medians. Outcomes and detected mutations are counts across all three runs. Each table answers a different question. This is a small engineering study on one machine. It does not establish a universal ranking.

[Per-run measurements](results.csv) · [Matched holdout](holdout.jsonl) · [Scoring guide](README.md)

## A · Development

Repair three independent modules for enquiry deduplication, weekly aggregation and CSV export. The first three approaches ran in rotating order. I developed the other variants sequentially. Those comparisons are exploratory.

| Approach | Seconds | Tokens | Uncached + output | Releases passed | Mutants caught | Unscored |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Solo | 66.1 | 103,761 | 19,763 | 3/3 | 52/54 | 0 |
| Parallel skill | 61.4 | 481,546 | 47,356 | 3/3 | 48/54 | 0 |
| Original protocol | 158.6 | 811,996 | 67,379 | 3/3 | 52/54 | 0 |
| Working lead + two | 60.0 | 355,568 | 43,350 | 3/3 | 49/54 | 0 |
| Working lead + one | 65.8 | 253,024 | 40,328 | 3/3 | 53/54 | 0 |
| Flexible team | 62.1 | 337,650 | 29,936 | 3/3 | 52/54 | 0 |

The first version carried file receipts into a shared worktree. A Windows directory-permission issue affected all three original protocol runs. Their workarounds are included in the timings. One run left three packets uncollected. The current version uses inherited Windows permissions for new directories under a private parent. Keep the file protocol for separate workspaces or accountable returns.

In the three working-lead-plus-one runs combined, there were 43 model steps against 19 solo. Of the additional 408,302 tokens, 42,368 came from first inputs, 363,333 from later inputs and 2,601 from generation. Subsequent input includes cached context. A request to wait is not evidence that time was wasted.

## B · Held-out release repair

Repair routes, content changes and reverse dependency tracing. The two-person workflow was selected before the first run on this brief. The flexible alternative missed the preselected improvement threshold. The same rotation was used with the selected workflow, solo and the reference.

| Approach | Seconds | Tokens | Uncached + output | Releases passed | Mutants caught | Unscored |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Solo | 62.8 | 98,093 | 10,927 | 3/3 | 53/54 | 0 |
| Parallel skill | 58.3 | 401,697 | 47,094 | 3/3 | 54/54 | 0 |
| Working lead + one | 62.4 | 239,305 | 40,321 | 3/3 | 54/54 | 0 |

In this cohort, the smaller team used 38.8% fewer total tokens than the parallel skill across three attempts. Solo still used the fewest. All three workflows had zero additional direct follow-up messages. This cannot establish a reduction in redundant chat. Noninteractive execution prevented user interruptions in every arm.

## C · Which writer should test the work?

Combining A and B produced a six-module scale test. The solo writer chose its own approach. Both teams had a working lead and two isolated workers. In one, each writer authored tests for the same two modules. In the other, the three writers rotated test ownership. The main score is unchanged.

| Approach | Seconds | Tokens | Uncached + output | Releases passed | Mutants caught | Unscored |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Solo | 124.0 | 186,420 | 26,649 | 3/3 | 106/108 | 0 |
| Own tests | 89.5 | 456,287 | 50,639 | 3/3 | 89/90 | 18 |
| Crossed tests | 86.5 | 339,721 | 49,280 | 3/3 | 104/108 | 0 |

The own-test group exposed a limitation in the mutation reference. Its timestamp handling lost differences past six fractional digits. Eighteen probes could not be scored against that reference. After correcting it and rerunning the affected probes for all groups, the supplementary counts were Solo 106/108 | Own tests 107/108 | Crossed tests 104/108. On three separate, post-hoc precision checks, all 3/3 own-test releases passed as a set, compared with 0/3 solo and 0/3 crossed. This finding needs a new blind task. A perfect original score did not cover every edge case.

## E · Replace repeated calls with a local controller

The same six modules were issued as one structured return per writer. The controller routed evidence, ran isolated readers, assembled the files and ran the integrated tests. Failed work received no automatic repair. Timings include assembly and the local public check. The external judge was timed separately for all approaches. The one-writer arm received the same shortcut. Comparing E to C changes both execution and communication.

| Approach | Seconds | Tokens | Uncached + output | Releases passed | Mutants caught | Unscored |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| One writer | 115.1 | 21,739 | 21,739 | 3/3 | 104/108 | 0 |
| Three, full input | 54.6 | 55,554 | 55,554 | 3/3 | 107/108 | 0 |
| Three, routed input | 57.6 | 51,543 | 51,543 | 3/3 | 101/102 | 6 |

The supplementary precision-aware reference yielded One writer 104/108 · Three, full input 107/108 · Three, routed input 107/108. All original exclusions are shown above. The routed writers passed all three additional precision checks in 1 of three releases.

Across the three paired team runs, projection removed 56.2% of the assignment bytes and 8.9% of recorded input tokens. Every fresh session still had a substantial fixed input. The benchmark launcher was a private test harness. The installed skill includes the local projection and validation helpers. It never launches a provider in the background.

## F · Read a project with a history

Eighteen maintenance decisions require the correct value, source filename and responsible function or constant. The archive consists of six current project files and three superseded versions. Each run uses the same questions. Routed readers see only current files for their three specialties. The author of the questions also wrote the answer key. The comparison assumes that someone already knows which files belong to each specialty.

| Approach | Seconds | Tokens | Uncached + output | Checks with evidence | Decisions | Prompt bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Solo, archive | 8.9 | 40,231 | 40,231 | 54/54 | 54/54 | 96,697 |
| Solo, current | 8.8 | 31,163 | 31,163 | 54/54 | 54/54 | 64,018 |
| Three, archive | 7.4 | 119,287 | 119,287 | 54/54 | 54/54 | 286,565 |
| Three, routed | 7.2 | 58,866 | 58,866 | 54/54 | 54/54 | 65,974 |

Routing instead of replay removed 77.0% of the assignment bytes and 50.7% of recorded input across the three-reader runs. This combines removal of old versions and separation by owner. The one-reader current arm supplies a control with obsolete material already removed.

## G · Continue a task or reopen it?

In a separate follow-up, one reader answered ten checks on a mixed set of components. Two sources then changed, one memo was withdrawn, a different one was added and three sources stayed relevant. The second turn either resent the full current view, sent only a confirmed change in the same session, or started a clean session with the current view. The same questions and reader settings were used throughout. Each approach ran three times in rotating order. All nine first views were acknowledged correctly.

| Second turn | Seconds | Input | Cached | New input | Correct |
| --- | ---: | ---: | ---: | ---: | ---: |
| Retain and resend | 6.4 | 34,254 | 23,504 | 10,750 | 30/30 |
| Retain and send changes | 7.1 | 27,534 | 23,504 | 4,030 | 30/30 |
| Fresh current view | 6.6 | 24,349 | 0 | 24,349 | 30/30 |

Only the second turn is shown. The first turn used 23,507 input and 92 output tokens in every run. The second generated 94 tokens each time. I checked each increase in cumulative usage against the separate per-call record. The [two-turn measurements](continuation.csv) contain both turns. Run `python -B benchmarks/recap.py` to recalculate.

Sending changes cut new input by 62.5% and total input by 19.6% versus resending everything to the same reader. Starting fresh used the least total input. These small latency differences do not support a speed claim. The helper verifies a retained view locally. It cannot guarantee a provider will retain context or serve a cache hit.

## Method and limits

- Native Codex CLI on Windows, Python 3.12, model identifier `gpt-6.3-astra`, medium reasoning. No inherited worker history. The [reference dispatch skill](https://github.com/obra/superpowers/blob/522986dabe61efd8bee711a6ffe30df679cf6195/skills/dispatching-parallel-agents/SKILL.md) was used at the linked revision with three independent workers. Different headcounts are part of the workflows in A and B. C controls headcount. The published skill incorporates lessons from these variants. The full current text was not tested as a single intervention in every arm.
- Three rotations per comparison, with no randomization of model sampling or cache state. The four-way F design cannot balance every position in three rotations. Hardware load and cache conditions may vary. There is no cross-provider comparison. Do not project these ratios onto another model or language.
- A and B scored 40 hidden checks, six locked tests, three regression suites against the original defects, and write scope. C and E scored 80, 12, six and one respectively. A clean combined suite is also required. The secondary mutation measure was added after seeing ceiling effects on A. Defects are deliberately introduced into a separate reference and a returned test suite must detect them. Missing or incompatible probes are excluded and counted separately. Four Python hash seeds were used for B and C hidden checks. Original acceptance failures among completed coding runs amounted to none.
- Three earlier launcher failures are outside the 57 original completed trials and nine two-turn follow-ups. They used 98,773, 84,395 and 113,667 tokens in 22.5, 22.7 and 27.8 seconds respectively. They occurred before a usable Windows sandbox was selected. No completed workflow score is inferred from those attempts.
- Input includes cached tokens. Output includes reported reasoning tokens. Uncached plus output is a volume count. No hardware utilization, billing, internal model weights or fixed price per token was measured. Initial input sums the first reported input for each participant. Later input covers subsequent steps. Empty fields in the CSV are unavailable or inapplicable.
- No private transcripts, provider IDs, generated customer material or third-party skill code are included. The published records support recalculation of the reported aggregates. They do not independently reproduce live generations.

```sh
python -B benchmarks/recap.py
python -B skills/countersign/scripts/score.py benchmarks/holdout.jsonl
python -B benchmarks/revisions.py
```

© [XKX](https://kexiangxiong.com)
