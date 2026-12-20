# Choosing a verifier

Keep one person accountable for delivery. A writer, the person who runs a test, the person who investigates a disputed result and the person authorized to accept a tradeoff may be different people. No provider has a permanent role.

## Route each requirement

Before work starts, record the version, requirement, authoritative source, consequence of a miss and observable condition for acceptance. Name the person or mechanism allowed to settle it. Keep this record local and as short as the task permits.

| What remains to be checked | Who acts | Evidence to retain |
| --- | --- | --- |
| Exact behavior, file set, numbers, build or integration | A repeatable check run once on the assembled version | Input, expected and observed results, coverage and version |
| An important behavior the check cannot distinguish | A separate examiner with relevant expertise and access to a different source or method | A reproducer, derivation or direct observation tied to that requirement |
| A check contradicts the requirement or a known good control | A reviewer who can test the reference independently | Smallest disagreement, controlling source and correction to the check or work |
| Personal taste, an unapproved exception or an irreversible decision | The authorized decision maker | The narrow open choice and its consequence |

A writer can test their own changes. For independence, hide the author, proposed answer and prior verdict at first when feasible. Give the examiner the contract and the uncertain point. Ask for one disconfirming test or source. Another model reading the same faulty reference can reproduce the same mistake.

Use portable regression tests when allowed. Run them in an appropriate sandbox, on a known valid control and a known fault before trusting their findings. Keep newly discovered cases separate from the original score. A missing result, timeout, skipped check, invalid reference or stale version stays open. A disagreement calls for a reproduction from the source. Votes cannot resolve it. Recheck the affected evidence on repair and confirm integrated validity before delivery.

## Compare routes on matched cases

For writers, use completed work of similar type, size, language, tool access, revision and effort. Compare first-pass correctness, severity of misses, delivery time including queueing and repair, and actual usage. For reviewers, ask what they catch **after** the existing checks. A reviewer who repeats ten known findings may leave the only remaining fault untouched.

Use an independent answer key. Compare on the same labeled cases with both valid controls and defects. Keep timeouts and incomplete observations. Freeze the choice on calibration data and replay it on new task groups. Repeated variants of one project provide one group. Rotate only small evaluation slices when useful. Do not impose equal shares on live work.

If a cheaper method covers the same errors with no new false alarms, prefer it. Analyze severe misses separately. When evidence is sparse, use a bounded low-risk assignment and keep an alternative available. Keep a slow optional review off the critical path. A required check that times out needs another route or an explicit unresolved status.

## Optional offline measurement

Use `python -B scripts/review_gain.py record.json` from the skill folder. Prepare the data yourself from authorized records. The helper reads one local file and never assigns work, runs candidate code or approves a release.

| Field | Meaning |
| --- | --- |
| `author` | Writer ID, or a cohort ID for an offline benchmark |
| `cases` | Map of case ID to `group`, `truth` and `baseline`. Truth is `valid` or `fault`. Group by independent task, without counting reruns as new groups. |
| `options` | Map of option ID to `kind`, `actor`, `outcomes`, `seconds` and `tokens`. Kind is `program`, `author` or `reviewer`. An independent reviewer must differ from the author. |
| `outcomes` | Same IDs as cases. Use `flag`, `pass` or `missing` here and for each baseline. Evaluate the additional method in isolation on every case, including those the baseline caught. |
| `seconds`, `tokens` | Separate arrays of measured extra elapsed seconds and measured token counts over comparable complete runs. Use `null` for unavailable measurements. A measured zero is valid. Keep differing token units separate. |

Use [short IDs](protocol.md) and keep private material out. Each option is measured as a second check after a baseline pass. Flagging a remaining defect adds a detection. Flagging valid work adds a false alarm. Missing decisions never clear a case. `only_observed_here` requires a complete comparison with at least one other option. Keep partial comparisons and absent results distinct from confirmed misses. On an existing false alarm, record whether the new method repeats or disputes the flag. Identifiers cannot prove independence. The summaries describe observations and do not establish an overall winner.
