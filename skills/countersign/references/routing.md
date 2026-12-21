# Who gets the next assignment?

A spare seat is an option. Start with the work that determines delivery time. If the last writer is usually waiting on someone else, taking a file from the waiting writer is unlikely to move the finish. Try moving one self-contained file off the slowest path. Keep the other assignments fixed for the comparison. Drop a contributor whose time, defects or coordination outweigh a repeatable gain. Requalify them for a narrower job or a different effort setting when the evidence warrants it.

Compare settings on identical work before treating a delay as a property of the model. Keep endpoint, effort, tool access and client readiness distinct. Recheck a representative task after a service or model changes. If a source offers a separate final response, collect only that response. Reject placeholders and check the complete return against the assigned role. Join by identity and expected output, regardless of arrival order.

## Cost before dispatch

A completed `account.py TEAM --against SOLO` comparison of accepted work with complete per-call team inputs can carry a `turn_budget`. Save that numeric report privately. On the same job shape, tool access and model settings, add `--turn-budget REPORT` to `cs.py work` including on `--compare`. Keep `--prefer tokens` for recurring client jobs. The budget can veto a team. It never overrides history, call limits or permission.

The check prices every reported input, including cached tokens. If the entire output would have to fit in zero or fewer tokens to beat the previous solo total by more than 5%, exclude the team before dispatch. Unknown team sizes are excluded. This is a replay of a specific call pattern. More efficient patterns can change the decision. Positive room does not predict a win. The control does not cap live provider use.

## Schedule the last job

Do not wait for a file you can work without. Write down the few shared assumptions once. If the final step has a real data dependency, wait for that specific return. If it only needs agreed interfaces, prepare it in parallel. First decide whether an existing local check can do it. If a capable writer has room, bundle both outputs in that person's initial assignment. If the finish order is uncertain, use [the first eligible writer](run.md#start-together) within the granted budget. Count the extra session, including its startup context.

Look at the slowest path. With two independent writers taking times A and B, followed by preparation C, a barrier costs about `max(A,B) + C`. Starting preparation at first return costs about `max(max(A,B), min(A,B) + C)` when both are eligible. The overlap can save at most the smaller of C and the difference between A and B. Include any extra dispatch cost and keep the same final inspection on both sides. A fixed assignment may change both A and C. Measure it separately.

## Require both gains

Use `work --workers N --prefer both` on repeat orders when the user wants lower elapsed time **and** lower total tokens. For a supplied history use `route.py --goal both` or `start --objective both`. A deadline quote is a separate decision. Keep the same release checks, access, client settings and measurement boundaries. Include the cost of starting the lead and helpers. Compare with a competent solo route that has the same access to local shortcuts.

- Require at least three matched, accepted pairs with valid measurements. Count cached input and all measured calls. Do not substitute a cost estimate for unknown usage.
- A pair wins only when **both** time and total tokens are more than 5% below solo on that same pair. At least two thirds of the pairs must win, and both totals and both medians must be lower. The margin is a decision rule for repeated observations. It has no statistical confidence interpretation.
- Eligible alternatives are ranked by the median of the worse of the two ratios in each pair. Prefer fewer writers within 5% of the best. In supplied histories, extra interruptions or revisions also disqualify the plan. The `both` object reports the numeric test. The final recommendation accounts for the other conditions too.

Use `balanced` for the earlier rule that allows a tie in aggregate tokens when time improves. Preserve the user's stricter choice across tasks. Never spend a trial just to obtain permission for another worker.

## Let a recurring order choose its size

For `work`, name a stable `--project`, an authorized `--workers` ceiling and optionally `--prefer latency`, `--prefer tokens`, `--prefer balanced` or `--prefer both`. The preview assumes Codex unless another client is named with `--preview`. Without a preference the ceiling directly controls packing of the remaining jobs. Skip already approved outputs first. Assign large independent inputs first, using selected bytes as a rough size proxy. The lead keeps a share.

With a preference, the runner reads up to 64 recent local project summaries. It groups by client, effort, instructions, scope, pending outputs, input-size bands and `--cohort`. Pairing further requires identical prepared inputs. A profile cannot detect account or service changes. Choose a new cohort ID after changing model, access, infrastructure or the standard of acceptance.

A ceiling of one is the default. Set it to the number of writers you actually authorize, including the lead. Each preference needs three comparable, metered pairs. For `both` apply the joint rule above. For the other preferences, use these conditions. A failed or unapproved team result in the group disqualifies it. The selected metric must improve by more than 5% at the median of paired ratios and in at least two thirds of the pairs. Latency can spend extra tokens. Tokens can take extra time but must also reduce total usage. Balanced requires lower latency with no increase in total tokens. Within 5% of the best qualifying ratio, use fewer writers. Otherwise use one.

Each direct run with calls has a small `lead/outcome.json` inside the private journal. It contains identifiers, input and configuration digests, counts, timing and first-pass approval. The timer covers local preparation through draft checks and optional copying, excluding interpreter startup, subsequent human review and separate acceptance commands. Only an unchanged first-pass approval counts. This selection never triggers a paid comparison. Do not transport a private history to another user.

## Use measured results

Run `python scripts/route.py PRIVATE_FILE` from the skill directory. The lead prepares the history from actual measurements. Keep it outside the repository. The command makes a recommendation for one working lead with independent parallel writers. It cannot call a service, authorize sharing, publish files, replace acceptance checks or override a separate project gate.

Default `balanced` asks for a time advantage with complete comparable token accounting, no increase in total tokens and no extra interruptions or revisions. Choose `--goal latency` only if elapsed time is the stated priority. It allows missing usage and higher total resource use. It makes no savings claim about either. Use `--goal tokens` for a repeated token advantage with lower aggregate consumption, even if delivery takes longer. With `cs.py start` the corresponding option is `--objective`. Include setup unless all clients really are ready, in which case `--ready` permits omitting it. Compare both decisions before projecting a benefit onto a different workflow.

## Measurement record

Provide a UTF-8 JSON object with three required fields. Use stable lowercase IDs, 2–48 characters beginning with a letter, with digits or hyphens allowed. The file limit is 2 MB.

- `lead` identifies the working lead, present in every plan.
- `plans` maps a plan name to its writers. The `solo` plan has only the lead. Each writer ID maps to `profile` and `owns`. The profile identifies the service, model, effort and access. The output list contains plain supported file names. Every plan must cover exactly the same files once. Use a separate writer ID for a different profile. Keep only available and authorized plans.
- `trials` is a list of matched observations. Each contains a unique `id`, a `workload` ID, a `checks` ID and `results`. Within a trial all plans must use the same inputs and acceptance suite. Group only comparable jobs. Include all plans and all attempts. Use separate records for different suites or unmatched runs.

For `--goal both` only, a fourth field `solo_controls` may list additional solo plan names. Include their assignments and their own distinct receipts in every trial. Each must cover all the files with the same lead and profile. Keep the strongest practical default as `solo`. Additional controls are comparisons only. The runner will never execute an alternative solo procedure from a label.

When several single-writer strategies were measured, use all of them. A joint win must clear **each** on the same round. Compare both totals and medians separately to every actual policy. Never combine the time from one approach and the tokens from another into a reported result. Missing observations block the recommendation. The ordinary paired ratios in the report use `solo`. The `both` section lists all controls, joint wins, time-only wins, token-only wins and neither. The two `median_*_to_cut` figures show typical additional cuts needed to clear the per-round 5% bars, rounded to whole units before taking the median. They are shortfalls on these observations. They do not predict a future gain.

Each entry in `results` maps a plan name to the following fields.

| Field | Meaning |
| --- | --- |
| `receipt` | Unique observation ID for the measured run |
| `accepted`, `valid_clock` | Boolean outcome of all required checks and boolean timing integrity |
| `elapsed_ms` | Positive integer milliseconds from first dispatch to the actual end of verification |
| `setup_ms` | Additional non-overlapping client preparation in milliseconds, or null if unknown |
| `arrivals_ms` | Writer ID to positive elapsed milliseconds until that result was collected, relative to the same dispatch. Only failures may have missing contributors |
| `tokens` | Positive integer total for the full run, or null if any contributor or coordination cost is missing or incomparable |
| `interruptions`, `revisions` | Nonnegative counts of user interruptions and requested corrections |

## Read the decision

Every pair must have complete, valid, accepted timings, with at least three pairs. Require more than 5% improvement in at least two thirds of the pairs and also in the median paired time ratio. Among qualifying options within 5% of the best median ratio, choose the smallest team, then the lower ratio and finally the plan name. These thresholds are operational choices. They do not imply statistical significance. A fallback to solo is a decision under constraints, never a certificate that a failed solo result was acceptable.

`last_to_return` includes ties. Use it to choose the next experiment. It cannot prove the effect of changing an assignment. Check that any inputs, queues, handoffs and rework would be comparable, and test the new allocation separately. Repeating one project measures repeatability for that setting. It does not tell you which provider is best overall.

## When a deadline changes the decision

Use `python scripts/route.py HISTORY --deadline-ms N` to filter measured routes by a delivery target. Add `--plan-tokens N` for an observed token ceiling. The runner accepts the same options with `start --history HISTORY` and approved `--profile ACTOR=PROFILE` pairs. Use the exact profiles and deliverables measured. Include the lead and any optional writers. Use `lead` for the working lead when issuing clients. One job may not straddle writers.

The deadline filter requires at least three matched observations, accepted deliveries, complete timing and token data, no increase in interruptions or revisions against paired solo runs, and a fit for every observed sample. Among eligible profiles it selects the lowest observed maximum token count. Ties use median tokens, team size and slowest delivery. Without a fit it abstains. Without a deadline the ordinary balanced route stays conservative.

This is a historical estimate. Verify the same model, effort, access, task size, check set and controller. The filter cannot authenticate profile labels, guarantee the next runtime or protect against a change in service load. If those conditions differ, recalibrate. Do not turn elapsed time into a claim about provider cost. A new workload has no measured guarantee.
