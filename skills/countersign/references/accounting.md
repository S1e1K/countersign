# What did the team contribute?

Run `python scripts/account.py record.json` from the skill directory for an optional retrospective. The command reads the supplied local file only. It has no access to provider billing or hidden model state. Do not send transcripts or task contents to collect these measurements.

## Record format

Use a single JSON object. IDs follow the [file protocol](protocol.md).

| Key | Value |
| --- | --- |
| `lead` | One actor ID |
| `seconds` | Measured elapsed seconds from start to completion |
| `actors` | Map each unique actor ID to the five fields below |
| `checks` | Map each independent acceptance check ID to its outcome below |
| `messages` | Optional counts by category as an object. Use `null` if unavailable. |

Each actor supplies `input` (including cached input), `cached`, `output` (including reasoning), `reasoning` and `spans`. Use nonnegative integer counts or `null` for unknown values. Supply spans as ordered, non-overlapping `[start, end]` pairs in elapsed seconds relative to the same start, or `null`. Spans measure participation, including waiting. They cannot measure GPU utilization. Missing counts prevent dependent totals. Count each participant once, including abandoned attempts. Check whether the host already includes worker usage before summing. Token units may differ across providers.

Each check supplies booleans `before` and `after` and an array `lost_without` of actor IDs. Rerun the same check after independently removing each actor's contribution from the accepted result. For text, remove only that actor's supported claims, then reassess the same rubric. If attribution cannot be tested, leave the array empty. Freeze the checks before reviewing the answers. Only newly passed checks earn credit. Divide one point equally between removals that break the check. Unexplained gains stay unassigned. A reviewer can add value without owning a single line. Report verification separately.

Allowed message categories are `assignment`, `return`, `question`, `revision`, `relay`, `repeat`, `status` and `user_request`. Classify each message once by purpose. Count a repeat only when an already answered question or unchanged instruction was sent again without a new decision. Keep necessary corrections separate. An omitted count is unknown. Avoid calling an entire channel waste.

Review regressions and missing evidence first. Then compare elapsed time, total tokens, uncached input and output, user requests and unnecessary exchanges. `uncached_plus_output` is a volume measure. It does not estimate cost. Never rank contributors by output length or treat credited checks as internal decision weights.

## Where did the context go?

Each actor may also supply `calls`, an ordered list of **increments**, one object per measured model call. Use exactly `input`, `cached` and `output` in each object. If the provider supplies running totals, subtract the previous counters first, separately for each actor. Do not provide prompts or model responses. The three sums must match the actor's totals. Keep the field absent when per-call attribution is unknown.

The optional `context_cost` separates the initial input of every participant from later inputs and output. Cached input is already included. Later input can include new evidence, tool results and previous context. Its size alone cannot identify duplicates. Compare paired accepted jobs and count actual questions and corrections separately. The whole-team breakdown stays null for partial coverage.

## Can fewer reads close the gap?

Run `python -B scripts/account.py team.json --against solo.json` on two raw records. Use the same task, starting state, acceptance checks, model, access and metering units. The program checks the names and initial outcomes. The operator must check comparability. All differences are current minus comparison. A negative time or token difference favors the current run. Look for lost checks first.

With full per-call counts on both sides the change in total tokens equals the change in first inputs, later inputs and outputs added together. Cached tokens are already included. Later input can contain necessary tool results. No part of this arithmetic establishes waste or actual billing.

For two fully passing deliveries with measured totals and per-call detail on the current side, `fixed_traffic` holds current first inputs and all output constant. Its later input budget is the comparison total minus those fixed counts minus one token. A negative budget means that even eliminating every later input would miss a strict win. In that case, reconsider the number of participants or the initial context. A nonnegative budget defines a target. It does not show that the reduction is safe. Recheck the result on fresh tasks and keep unknowns unknown.

## When did the extra hands arrive?

For a measured team with complete helper spans, `handoff_clock` partitions elapsed time into time before the first helper starts, the union of intervals with a helper present, gaps in that union and time after the last helper finishes. It also reports the spread between first starts. Parallel intervals are counted only once. A missing helper clock or a solo run has no handoff breakdown. A lead can be working during any of these intervals.

To compare with a measured solo run of equal scope and quality, add `--target-seconds SECONDS` to `account.py`. A negative margin is the time to recover. `window_budget_seconds` subtracts all intervals without a helper from the target. A negative budget means that even cutting the entire helper window would miss that target if the other intervals stayed fixed. Look at late dispatch and repeated checks at the end. A positive budget is a constraint, not a forecast. Moving work can change the other intervals too.

## Decide whether the next comparable job should be split

Run `python -B scripts/score.py history.jsonl` from the skill directory. For a two-way comparison add `--pair`. Each UTF-8 JSON line has exactly `case`, `arm`, `passed`, `seconds`, `tokens`, `interruptions`, `revisions` and `handoff_bytes`. Match the same case ID across `solo`, `countersign` and, unless omitted for the entire file in pair mode, `reference`. Mark the outcome as a boolean. Supply positive total seconds and integer tokens. Count user requests, correction rounds and exchanged UTF-8 bytes as nonnegative integers. Missing byte counts can be `null`.

A recommendation to split requires three or more matched successes, no missed solo pass and a strict majority of faster paired successes within the solo token and interruption budgets. Across all attempts the team must also stay within the solo totals for time, tokens, interruptions and revision requests. The rule is a conservative operating preference, not a significance test. Preserve unsuccessful runs. Choose a cohort with the same tools, task structure, operator permissions and acceptance bar. A larger budget for a specific deadline is a separate lead decision.
