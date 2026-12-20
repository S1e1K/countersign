# What to do while one number is undecided

A maintainer has 18 questions about six modules. Seventeen answers are stable. A limit changes one second after the initial reservation. Should the team work from the old number, wait for the new number, or start only the parts that will survive?

Each answer needs the value, the exact file and the responsible function or constant. Four JSON files must have exactly the expected names and keys. All 21 deliveries passed all 18 decisions. A wrong number with the right citation fails. The 21 runs made [42 calls](calls.csv), including six obsolete ones. [Delivery log](measurements.csv) · [Questions](request.json) · [Answer key before the change](answers.json)

## First, charge for the work we threw away

| V · full source | Median seconds | Median total tokens | Of which discarded, median |
| --- | ---: | ---: | ---: |
| Start one bundle and replace it when the number changes | 9.732 | 54,386 | 27,194 |
| Start two writers and replace only the planning assignment | 8.468 | 48,269 | 11,237 |
| One at a time, stable work first, planning last | 12.630 | 37,026 | 0 |

The split saved **13.0% of the time and 11.2% of the tokens** against replacing a bundle. Both gains cleared 5% together in each rotation. The split never cleared both against the last row. A single active writer with two separate contexts beat it on token volume. The bundled policy has one assignment, but an old call can still be running when its replacement starts. This is a comparison of revision policies.

In a later batch (U) I started only the stable part and used [refresh with a client](../../skills/countersign/references/run.md#wait-for-confirmation) to release the waiting assignment on confirmation. The median was **8.285 seconds and 37,028 tokens**, two tokens away from the serial control. There was no obsolete call. This follow-up ran separately and has no concurrent control.

## Give the single writer the same shortcuts

For L I used the [library view](library.json) for everyone. The larger of the two packets shrank from 59,583 to 43,909 bytes. I also added the simplest alternative for a short wait. Let the confirmation arrive, then open just one context.

| L · selected source | Median seconds | Median total tokens | Valid clocks |
| --- | ---: | ---: | ---: |
| Wait one second, then one bundle | 9.249 | 23,085 | 3/3 |
| Stable work now, second writer on confirmation | 7.729 | 32,943 | 3/3 |
| Stable work first, planning last, one at a time | — | 32,941 | 2/3 |

Overlapping the assignments cut median time by **16.4%** and added **42.7%** to median tokens against waiting. Under a [joint objective](../../skills/countersign/references/routing.md#require-both-gains) I would wait. L21 stopped when the measuring process could not read a record during an update on Windows. It resumed from the first return without reissuing it. The log keeps the 89.280-second elapsed time, both meters and the grade. The incomplete clock blocks a timing claim against that control.

## Verify locally

Run from the project root. These commands do not call a model. To prepare the inputs, use a separate checkout of [the earlier scripts](https://github.com/S1e1K/countersign/tree/400ab981732d0f8ec1fbaa9f1e191467944a35c2/skills/countersign/scripts). Five modules match that revision. The sixth uses a slightly earlier [snapshot of context.py](context.txt) from the original review exercise. The helper checks all [six hashes](hashes.json) with LF line endings and creates a new directory. It reads code as text.

```sh
python -B benchmarks/paired.py
python -B benchmarks/confirmation/fixture.py prepare OLD/skills/countersign/scripts INPUTS
python -B benchmarks/confirmation/fixture.py score DELIVERY 24
```

For a new run, show only the assigned sources and questions to each participant. Keep the answer key and grader separate. Start at `INPUTS/32`, then switch to `24`, `16` and `20` in rounds 1, 2 and 3 respectively. Each switch changes both occurrences of the limit in `current-team.py`. Give the planning questions to the second writer in a split and all other questions to the lead. In serial runs give the same two assignments in sequence. Each writer gets a fresh context. No follow-up, file tools or model judge.

V and L rotate the arms in table order, then 3–1–2 and 2–3–1. Each trial runs alone. The same signed-in Codex CLI uses medium effort and a 210-second per-call timeout. The clock includes launch, the confirmation delay, all replies, grading, acceptance and verification. Input includes cached tokens and output includes any reasoning tokens. The meter sums all calls. For the three matched pairs in each comparison the [calculator](../paired.py) requires more than 5% less time and volume in the same pair at least twice, with both medians and both totals lower. A missing clock or failed delivery disqualifies the comparison. The threshold is a routing choice. Three repetitions of a related task cannot establish general superiority.
