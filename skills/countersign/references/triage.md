# What should change hands?

The lead can do this without a file. For repeated orders use a private board and the local commands below. Both read JSON from a file or standard input (`-`) and return JSON. Neither starts workers, changes a delivery or grants permission. A zero exit code means the calculation completed. It is never a release decision.

## Decide what is left to check

Run `python -B scripts/cs.py triage BOARD` from the skill directory. Start with `evidence` empty. Keep the stamps with the exact observations they describe. Recompute after one observation or a change in requirements. Put only short lowercase [IDs](protocol.md) on the board. Keep the source material in its original protected location.

| Key | Required contents |
| --- | --- |
| `project` | Stable project ID |
| `units` | Map of unit ID to `owner`, `version`, `needs` (prerequisite IDs) and positive integer `priority` |
| `evidence` | List of observations with `unit`, `stamp`, `actor`, `kind`, `result` and `source` (receipt ID) |
| `probes` | Map of probe ID to `actor`, `kind`, `covers` (unit IDs) and a positive integer `cost` |

A unit is the smallest condition that can be accepted on its own. Include an integration condition for coupled results. Each material change to the input, file, rule or required method gets a fresh version ID. A stamp binds the project, unit, declared version and transitive prerequisite stamps. It does not read files or prove the version was updated. Use a verified artifact manifest and record changes honestly. A passing observation must cover the entire named condition. Split partial checks into smaller units. Do not copy an old observation onto a new stamp.

Use `kind` of `program` for a reproducible test or `reviewer` for a person or worker. The actor and source IDs do not authenticate their holder. Only include checks qualified to resolve the condition. Missing, stale and self-approved passes cannot certify it. A writer's own failed check still matters. Conflicting current observations leave the unit disputed. When a proposed probe has run, use its ID as the observation's source. It will not be counted as new evidence again for the same current condition. A distinct test needs its own ID. Keep the full history privately when resolving a conflict. Supply only current, substantiated observations to the next board.

- `result` is `pass`, `fail` or `missing`. The output distinguishes `retain`, `repair`, `waiting`, `open` and `disputed`. A dependency can still prevent retention of a passing unit. A changed dependency invalidates the old stamp even if its previous result was positive.
- `next_check` is one independent check for the highest sum of open and disputed priorities per cost. Ties prefer lower cost, then a program, then the ID. All proposed costs must share one unit. `--budget N` limits this single check. Deduct its actual cost before the next call. The rule is local and makes no claim of global optimality.
- `--owner ID` limits the response to that owner's unit IDs and states. Apply access controls separately. Keep the full board private. A missing probe or a zero budget cannot authorize passing unresolved work.

If `no_new_probe` is nonempty, the proposed checks miss those conditions or repeat an observation. Break up a broad check or add new evidence. `over_budget` lists conditions that have an eligible check but exceed the current allowance. Do not spend more without authorization.

## A correction in an ordered table

For a change to one input row with **independently verifiable** outputs, `python -B scripts/cs.py recheck FILE` proposes cells for a limited follow-up. The host builds the private JSON. Use one-based row numbers throughout.

- `rows` is the table length, `columns` the ordered list of result IDs and `checked` the IDs of entire columns just verified against the changed source. Keep the original checks when they still apply. Never mark an old column current from memory.
- `changed_row` is the corrected input position. `budget` counts equal-cost cells. Start with `history` set to an empty array. The default forward window begins at the correction and moves back to fill unused capacity at the end.
- `--method relative` is experimental. Use only measured `history` from the same rules, type of changed field, row count and initial check result. Each historical object contains its own `changed_row` and `affected`, a list of [column ID, row number] pairs that actually changed. Include no-effect cases. Never supply the current answer. The method ranks observed changes by column and distance relative to the edit. Ties favor nearby rows, then column order and row number. Without observed effects, use the forward baseline.
- Compare both on held-out corrections. A good choice for one table need not work on another. Global ordering, reductions or coupled conditions may require a complete recomputation. A proposal has verified zero new cells. Run the checks, preserve unchanged confirmed content and verify the whole join.

## Test a routing rule

Run `python -B scripts/cs.py replay FILE` with one JSON object. Its `groups` map contains group IDs, each mapping case IDs to four fields. `left` and `right` are booleans for whether the corresponding policy chose a split. Each group needs equal slot counts. `solo` and `split` are independently checked pass booleans for the same starting case under each path. Use `null` for an unobserved outcome. Keep failed attempts. Unknown stays unknown.

The difference for a case is (left − right) × (split − solo). The output gives a lower and upper bound in passing cases and per hundred, including at most one case of gain or loss per changed decision. Missing common branches can leave the difference known and both absolute scores unknown. Observed rescues, regressions and shared mistakes count only established outcomes. `pooled_by_case` weights cases equally. Bounds describe missing branch outcomes, not sampling or model uncertainty.

Only reuse a branch when the starting material, context, time limits, tools and integration stay fixed and decisions on other cases cannot affect it. If a probe helps the writer repair the work, the comparison needs fresh end-to-end runs. Include full input, cache, output, elapsed time, revisions and the strongest comparable solo workflow before recommending a team.
