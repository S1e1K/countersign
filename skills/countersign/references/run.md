# Run a private handoff

One lead prepares the request, assigns work, checks the delivery and handles corrections. Keep the user out of message relay. The scripts use Python 3.10+ and its standard library. Prefix the commands below with `python -B <skill>/scripts/cs.py`. Use private, trusted folders outside the installation and version control. `doctor` is offline.

## A folder and a request

`work --request FILE --inputs DIR` previews the outputs, permitted source names, planned calls and request bytes. Omit the request file to read UTF-8 from stdin. Use a dedicated flat folder containing only approved text. Name the deliverables on one line starting with `Outputs:` or `输出：`, or supply `--out NAME,NAME`. Other supported headings are `Output:`, `Deliverables:`, `I need exactly`, `输出文件：` and `交付文件：`. A request is limited to 3,000 characters. Use [the file rules](fields.md) for portable names and content checks.

For a bounded, authorized subscription run add `--client codex`, [`--client codex-text`](clients.md#a-smaller-role-for-text-work) or `--client claude`. `--preview` keeps it offline even with a client named. The lead should check the grants before sending. `--workers N` sets the ceiling including the lead, from one to four. The default is one. Choose `--effort low`, `medium` or `high`. A direct call uses the signed-in client in [clients](clients.md). If your only permission is for native work, stay in the host.

- Match each new output to inputs with the same filename stem. Use `--shared NAME` for every source all writers may read. The request text goes to all participating writers. Same-name edits stay under one owner, who returns exact replacements. Unmatched sources or aggregate outputs without their own inputs bring the affected order together under one writer. The runner cannot infer hidden dependencies from the text. Where the mapping is wrong, use a prepared brief.
- Add `--same /field` for each common JSON pointer that must agree across the new JSON objects. A match alone cannot validate a shared premise.
- `--dest DIR` writes a review copy only to a new directory after all required returns and local checks. An interrupted copy may be incomplete. The staged folder is authoritative. Treat returned files as untrusted until reviewed. The command never runs them, overwrites the input files or publishes anything.
- `--root DIR` changes the private journal location. Give recurring orders a stable `--project ID`. By default the key derives from the input path and output names. Reuse only an approved run of that project with `--reuse latest` or `--reuse RUN`. A new goal invalidates all jobs. An unchanged order can produce a new review copy with zero client calls. No automatic acceptance.
- Optional `--prefer latency`, `--prefer tokens`, `--prefer both` or `--prefer balanced` selects within the authorized ceiling from [local results](routing.md). Do not generate model calls to fill the history. `--max-calls N` sets a lifetime cap including later corrections. The default equals the writer ceiling. Further calls require an explicit send. `--max-bytes N` limits cumulative outgoing request bytes.

## Compare the cost before splitting

With `work`, add `--workers N --compare` to measure one through N writers locally. It returns no source text, never sends or writes a packet and never starts a client. Use the intended client or `--packets NEW_DIR` so the counted envelopes match the transport. Compare total request bytes with the largest individual view. Neither predicts model latency or final billing.

An optional `--max-extra-percent N` caps the first batch against a one-writer request on the same selected evidence. Zero forbids extra bytes. The runner keeps the largest authorized count within that cap, call and absolute byte limits. With `--prefer`, only the measured choice and solo fallback are eligible. If the single view exceeds the per-view limit, a relative cap has no baseline and issuance stops. Use an absolute cap instead when justified. All ceilings include the working lead. An explicit team in `start` is never reassigned to satisfy a limit.

Within each direct writer count, the runner checks every grouping of at most eight active jobs. Each packet counts a shared selection once. Among assignments within the byte limit it minimizes the largest request, breaking ties by total bytes. Client schema and role bytes count where applicable. Byte prices describe requests, not a prediction of reasoning effort. The changed grouping and request format use a separate history cohort. Earlier approved work can still be reused when its inputs match.

## Assign overlapping evidence

For a new brief with one to eight jobs, use `layout --brief FILE --sources DIR --allow ACTOR=JOB,JOB`. Repeat `--allow` for each of one to three authorized helpers. List only the jobs that writer may see together. This is a local planning operation with no client, journal or outgoing message. The lead remains a working writer and may handle any job. Every listed helper must have work. Remove an unnecessary helper and compare a smaller team as well.

Every assignment respects the declared independent checks. Compare the least total packet bytes with the smallest peak within `--max-bytes N`. When they coincide the report contains one plan. If no group can satisfy the permissions or view limits, no plan is returned. Only use a plan with `fits` true. Client envelopes, future corrections and completion tokens are outside this local quote.

Each string in the plan's `team` array is one argument to `start --team`. Repeat that flag for each helper with the same brief and input snapshots. Run `start --preview` first to confirm the actual grants and byte counts. Explicit groups are never silently changed.

## Named records and local writers

For a JSON object keyed by output stem, use `work --request FILE --inputs DIR --records TABLE.json --workers N --packets NEW_DIR --preview`. A nested map can be selected with `--records TABLE.json#/path`. This mode reads only the table and explicit `--shared FILE` inputs. The selected record is tied to the output stem. A missing key stops dispatch. Do not place information for only one owner in the common request. Use `--out` for the filenames if needed.

The footprint counts canonical UTF-8 packet bytes. Source bytes count just encoded values. Repetition counts an identical selector once per additional reader. It excludes semantically similar text under different names, client prompts, model overhead and replies. A shared rule can be worth repeating. Keep it when it affects the work.

Remove `--preview` to issue local files. Keep the run and parent folder private. Give each authorized writer only their own `WRITER/task.json`, returning the requested envelope to `WRITER/reply.json`. Treat the ticket as a revision marker. Directories separate content by convention. A shared OS identity may still read sibling paths. Use independent permissions or a trusted relay for actual isolation. Never forward the whole folder. No service starts or receives data. Manual model usage remains unknown.

Run `collect RUN DIR` once the writers return. A rejected envelope stays outstanding. Fix its actor file without reissuing the other work. A content correction moves its writer to ready. Use `bundle RUN NEW_DIR` for ready writers, optionally repeating `--writer ACTOR`. A superseded packet cannot replace a current draft. A waiting writer means delivery is incomplete even with exit 0. Review and explicitly accept the assembled stage. Budget for permitted corrections with `--max-calls N`. Keep each transfer folder private even after an interrupted write.

Add `--wait SECONDS` to `collect` to let the local process wait for filenames without locking the run or polling a model. Use a limit of 1 to 600 seconds. Write each reply off to the side, then rename it into place when complete. A changed ticket invalidates the wait. Timeout returns exit 1 with outstanding writers listed. Good returns stay recorded. Without waiting, inspect the waiting list even with exit 0.

Use `--summary` for a short lead receipt. It keeps the review ID, stage, checks, open writers, rejected replies, gate findings and usage totals. A null token total means some calls were not metered. Retrieve the full state with `status RUN` or detailed accounting with `status RUN --detail`.

For a static site use `collect RUN DIR --colophon TRUSTED_SKILL_DIR` with optional `--strict` and `--base-path PREFIX`. The named directory must be a trusted installation outside the run and writer folders. A partial return arms the required check. A complete stage runs the check locally. A blocked, pending or incomplete result cannot be accepted. Keep the same checker and options through corrections. The lead still reviews the output, verifies the interactions and explicitly accepts the current revision. Never execute a checker chosen by a writer.

For arbitrary owner mappings, use `start --brief FILE --sources DIR --team ACTOR=JOB --preview`. Omit `--preview` to create the assignment, then `bundle RUN NEW_DIR`. For one writer `start --goal TEXT --source FILE.json#/key --sources DIR` also accepts named records.

For a later revision, `diff OLD NEW --delivery PRIOR --records TABLE.json --shared RULES --read` treats the two input directories as snapshots. Match each flat prior output to its own key. Only declare shared rules when they apply to all outputs. Their changes reopen every output. Unrelated, unselected records have no effect. Without `--read`, the report contains paths and decisions only.

## Wait for confirmation

Start stable work immediately when it can stand alone. When the last confirmation is imminent and startup is expensive, consider waiting and sending one combined assignment. Do not delay a settled job on the chance that it might change.

For a separate pending job, use `--team ACTOR=JOB` on `start`. Supply clients only for the stable work. Keep the initial call budget large enough for all intended calls. The lead can prepare the run without clients first, read its contract ID, then use `send` on the stable assignment. A second command can run while that assignment is active.

When the input is confirmed, use `refresh RUN --contract ID --sources DIR --client ACTOR=codex:medium`. Replace the actor and provider with the approved ones. This updates the snapshots and starts only the explicitly selected, never-issued assignments. Confirmation can leave the inputs unchanged. The selected writer sees the current view. Grants are rechecked before dispatch. A parallel return may still be outstanding when the command finishes. Check the assembled result before acceptance.

Without `--client` a refresh stays local. An expired, previously dispatched, reassigned or partially completed job needs separate inspection and an explicit `send`. A failed login or exhausted budget can leave the refresh saved and the work pending. Inspect `status` before continuing.

## Start together

Agree on the interface, then let the writers begin without waiting for each other's files. The first eligible writer can prepare an integration test, release manifest or checklist from the contract alone. Never treat an expected interface as an observation. A task that actually reads a returned file must wait for it. Check the final assembled files against the contract and the independent checks before approving them.

- **In a shared project**, assign a single owner for each output. If one side is plainly lighter, bundle the preparation with its task. Otherwise the lead hands that one remaining job to the first qualified writer who finishes. Other writers continue. The lead keeps acceptance.
- **With approved clients**, name a separate slot for preparation using `--team SLOT=JOB`. Specify `--finish SLOT` on `start` or `send`. Give the initial client list for every other writer, including `lead`. Do not specify a client for the reserved slot. Two to four initial writers start together. By default every writer is eligible, so all of them must be allowed to receive the closing inputs. To narrow eligibility, repeat `--finisher ACTOR` for each authorized candidate. A faster writer outside that list never receives those materials. Use a new, explicitly partitioned brief without history, reuse or a helper pool.
- The runner checks all possible transfers and the full call and byte budget before login. It dispatches the closing work on the first eligible finisher's client and effort as **one more isolated call**. This call receives the selected closing inputs and the common contract. Other drafts and session histories stay out. Independent predictions cannot turn into self-checks. Add `--after-all` to postpone that call until all primary returns have passed their individual checks. The recipient is still the first eligible finisher.
- Watch `finish.by` and `finish.pending` in the result. In a detailed status record, `start_ms` and `received_ms` are offsets from the dispatch batch's local clock. Use only offsets in the same `batch`. Before a winner is selected, a known failed return or changed assignment withholds the automatic step. A later failure still blocks approval. Inspect the pending scope before sending anything else. If the first finisher has been assigned the slot, its outputs stay with that writer on correction.

To avoid an extra call, include the preparation in a lighter assignment with `--team ACTOR=PRIMARY,PREPARATION` and omit `--finish`. That writer sees the union of both tasks' inputs. Only combine them if the two roles are compatible. This is often the least expensive way to start together.

If the last step is a deterministic comparison, put it in `links`, `sums` or a trusted local check and spend no extra call. For small independent code changes, one complete source and test return per owner can be cheaper than tool-driven read, write and wait loops. Preserve a separate integration run of the real tests in a suitable environment. This runner never executes a submitted file.

## Resume and revise

`resume PROJECT --root DIR` returns the current run, the goal and pending work. `status RUN` verifies the stage and gives a compact summary. `cost RUN` lists measured token counts, effort, unknown usage and failed work. Use `status RUN --detail` only for a relevant discrepancy.

For pre-existing approved files outside a journal, use `diff OLD NEW --delivery PRIOR`. It compares current and previous input bytes locally. Add `--independent` only when each output uses its own same-stem input plus all unmatched sources, with no other dependencies. `--shared NAME` can mark a matched source as global. `--read` returns the relevant current source text. A new or removed input reopens the full order. The result is advisory. It neither authenticates a delivery nor checks external instructions.

While an order is still open, use `refresh RUN --contract ID --sources DIR` with the contract from status. Only the originally selected names and line spans are read. If a binding decision changed, refresh without sources to reread the [current decisions](decisions.md). A replacement `--brief FILE` can amend the instructions. New ownership, new access or new check definitions need a fresh order.

A refresh invalidates pending tickets that saw changed inputs, keeps finished files outside the change, and lets unrelated returns arrive. It never dispatches a replacement for a revoked ticket. Issue or send only pending work within the budget. A revoked call can still consume quota. A new stage needs a new review ID. Use `handoff RUN ACTOR --to FRESH_ID` for an interrupted writer.

## Explicit control

`start --goal TEXT --out NAME` prepares one assignment. `start --brief FILE --sources DIR` prepares several. A dash instead of a brief, reply or review file reads UTF-8 JSON from stdin. A brief has a project ID, goal, optional rules and jobs. Each job has an ID, goal, outputs and optional sources and checks. Use [field rules](fields.md) to select exact lines, bind fields or check independent predictions. Use [measured routing](routing.md) if available.

1. Repeat `--team ACTOR=JOB,JOB` for preassigned work. Remaining jobs belong to `lead`. For optional help, preauthorize `--allow HELPER=JOB,JOB`. The lead can list `available RUN HELPER` and use `claim RUN HELPER [--job JOB]` to reserve and issue one allowed unit. Claim before issuing a combined lead packet. A lost race never issues a competing copy. Keep one job for the lead. These commands are lead-side operations. Share only the returned packet.
2. `issue RUN ACTOR` gives one writer view. `receive RUN ACTOR --reply FILE` checks the exact ticketed return. `revoke RUN ACTOR` cancels an outstanding ticket. See [clients](clients.md) for direct delivery and one-use browser windows.
3. Check the assembled result. `peers RUN` proposes other readers. For an uncovered risk use `review RUN --at ID --spec FILE` and `report RUN --reply FILE`. The spec includes by, files, question, optional sources and optional focus by JSON pointer or CSV column. A disputed finding blocks acceptance. `resolve RUN --at ID --claim KEY --by OTHER --evidence TEXT` records an independent adjudication.
4. `revise RUN --at ID --fix FILE` takes a JSON list with files and note, one item per affected writer. Reissue only pending work. A local failure requires a correction. Run `gate RUN --at ID --colophon TRUSTED_SKILL_DIR` to check a static site. Review warnings and browser behavior separately.
5. `accept RUN --at ID --evidence TEXT` records the lead’s independent evidence after all required checks. `verify RUN` checks the exact accepted stage. If you export a separate copy, compare it against those bytes before delivery.

A successful `work` exit with `phase=review` means the files are ready for inspection. A nonzero exit can indicate a failed check, an invalid response, a blocked client or an incomplete copy. Inspect the returned status and run ID before considering a new call.
