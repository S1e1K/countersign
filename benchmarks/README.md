# Measuring coordination cost

Start with [one order and two changes](packing/README.md). It separates the cost of choosing a team, the cost of running it and the cost of changing the order while people are working. The [repair trial](repairs/README.md) requires both workflows to delegate on the same three defects. The [release retest](release/README.md) revisits a case where the reference had a time advantage. The [closing experiment](closing/README.md) measures what can start before the slowest writer returns. The [confirmation trial](confirmation/README.md) charges for obsolete work and gives the solo control the same shortcuts. The [earlier trials](field.md) include failures and workloads where solo work won.

Run `python -B benchmarks/paired.py` to reconcile the file-return and confirmation studies. It checks 87 calls against 45 deliveries. The [joint test](../skills/countersign/references/routing.md#require-both-gains) uses the same pairs for both time and tokens. Missing clocks, missing usage and unsuccessful deliveries block a positive result.

## What scoped revisions save

Run `python -B benchmarks/revisions.py` from the repository root. The script exercises the file protocol in isolated directories. It counts the compact UTF-8 JSON packet and reply in both directions. Each file holds 2,000 ASCII characters. The first exchange is identical in size. The second requests either all files or only the affected files. The run fails if either final set differs from the expected contents or if their digests differ.

| Changed / total | Full revision (bytes) | Scoped revision (bytes) | Revision saved | Both exchanges saved |
| --- | ---: | ---: | ---: | ---: |
| 1 / 1 | 4,653 | 4,653 | 0% | 0% |
| 1 / 2 | 8,729 | 4,653 | 46.7% | 30.6% |
| 1 / 4 | 16,881 | 4,653 | 72.4% | 47.8% |
| 1 / 8 | 33,185 | 4,653 | 86.0% | 56.9% |
| 4 / 8 | 33,185 | 16,881 | 49.1% | 32.5% |
| 8 / 8 | 33,185 | 33,185 | 0% | 0% |

The baseline is Countersign's own full revision path. There is no model call. Repetitive strings have very different token costs from real prose. Larger shared context reduces the percentage saved. No speed, billing or competitor result follows from these numbers.

## Compare a workflow fairly

1. Freeze a reference workflow and revision, the starting files, acceptance tests, time budget, model settings and available tools. Record all of these alongside the run. Include tightly coupled jobs, independent jobs, partial revisions and failures. Decide pass criteria before starting.
2. Run each case solo, with the reference and with Countersign. Rotate order and start with clean state. Keep the same brief. If Countersign elects solo, keep the result in its original arm. Give each repeat a new case ID shared by all three arms.
3. Evaluate outputs without showing the reviewer which workflow produced them. Record failures and timeouts. Charge all planning, workers, review, retries and integration to the arm that used them.
4. Run `python -B skills/countersign/scripts/score.py run.jsonl`. Supply one JSON object per line with exactly the fields below. Use `--pair` to omit the reference in every case. Keep raw transcripts private.

| Field | Definition |
| --- | --- |
| `case` | Nonempty ID identifying one matched trial |
| `arm` | `solo`, `reference` or `countersign`, once each per case |
| `passed` | Boolean from the same independent acceptance test |
| `seconds` | Positive elapsed seconds through final verification or cutoff |
| `tokens` | Positive integer total across participants, using the same accounting convention |
| `interruptions` | Number of requests requiring the user to respond after the brief |
| `revisions` | Number of correction rounds requested after initial delivery |
| `handoff_bytes` | UTF-8 bytes exchanged between participants, counting every direction and recipient. Use `null` for unknown bytes |

Report pass rates and quality regressions first. Totals include failed runs. Paired medians use only cases where both arms passed and subtract the baseline from Countersign. Negative deltas mean less was used. A faster case counts as a win only if neither tokens nor user interruptions increase. Publish denominators and failure cases. With missing usage data, leave the comparison unscored. The [history policy](../skills/countersign/references/accounting.md) provides a conservative recommendation.
