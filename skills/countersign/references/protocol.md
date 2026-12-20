# File protocol

Run `python scripts/dispatch.py` followed by the commands below. Replace `P` and `J` with the project and job IDs. Use 2–48 lowercase letters, digits or hyphens, starting with a letter. Avoid device names. Use UTF-8 and unique JSON keys.

## Team plan

`plan P --spec FILE` evaluates the following structure. Use your own estimates in whole minutes. The path `plan.jobs` is keyed by job ID. Reporting lines point to owner IDs.

```json
{
  "lead": "chief",
  "solo": 30,
  "overhead": 3,
  "jobs": {
    "heading": {"owner": "author", "reports_to": "editor", "minutes": 5, "files": ["heading.txt"]},
    "caption": {"owner": "writer", "reports_to": "editor", "minutes": 5, "files": ["caption.txt"]},
    "editorial": {"owner": "editor", "reports_to": "chief", "minutes": 5, "files": ["summary.md"]}
  }
}
```

- Count planning, review and final integration once in `overhead`. Each job's minutes cover only its own work. Siblings can overlap. A parent starts after its slowest child.
- Projected elapsed minutes equal overhead plus the longest branch. Aggregate work equals overhead plus every job. A team requires independent jobs, elapsed time below `solo` and aggregate work at most `solo`. Compare like units for the same quality bar. Include expected retries. If workers must queue, do not assume overlap.
- When the lead also writes, add an optional `lead_work` object with positive whole `minutes` and a `files` array. It can run alongside a single worker. Include integration and [verification](review.md) time in `overhead` once. The lead accounts for the results. The CLI reserves the names but does not open a job for them.
- Add `--history FILE` for [matched local trials](accounting.md). Choose comparable tasks, team size and measurement conventions. Adverse evidence can veto delegation. It cannot override a failed estimate. The planner checks the records you supply and cannot attest to their relevance.
- A plan has 1–32 jobs, one owner per job, a single lead and no more than one intermediate layer. Group leads need at least two direct reports and a separate integration output. Filenames are exclusive across the plan, ignoring case.
- Add `--commit` in a new project to save an eligible team. Confirm `committed`. A solo decision writes no plan. Without a committed plan, standalone jobs remain available.
- Create jobs in `first_wave` first. Use `board P --reviewer OWNER` for a group, `board P` for the lead or `list P` for all jobs. A board shows direct jobs only. Issuing, approving and verifying an integration job require intact approvals underneath it. The lead prepares its context from reviewed material. No draft is automatically shared between jobs.

## Job specification

`create P J --spec FILE` requires exactly four fields, up to 42,000 encoded bytes.

```json
{
  "goal": "Check the heading against the approved wording.",
  "context": "Approved wording is Delivery record",
  "criteria": ["The heading exactly matches the approved wording."],
  "outputs": {"heading.txt": {"contains": ["Delivery record"], "max_chars": 15}}
}
```

| Field | Limits |
| --- | --- |
| `goal` | 1–3,000 characters. Include scope and language. |
| `context` | Up to 26,000 characters. An empty string is valid. |
| `criteria` | 1–12 distinct checks of up to 600 characters each. |
| `outputs` | 1–8 filenames mapped to rule objects. Use `{}` for defaults. Planned jobs must match the assigned files exactly. |

Use flat filenames with an ASCII alphanumeric first character and up to 63 additional alphanumeric, dash or underscore characters before the extension. See [allowed extensions](../scripts/rules.py). Rules support `min_chars` and `max_chars` (default 1–30,000, ceiling 80,000) and case-sensitive string lists `contains` and `forbid`.

## Exchange and revision

1. `issue P J` writes `attempt-NN/packet.json`. Share only that file after review. Reissuing while waiting returns the same packet. Its `output` object is the reply template. Keep `packet_id` and replace each placeholder under `files` with full text. Return exactly those two fields as JSON.
2. `receive P J --reply FILE` accepts up to 200,000 raw bytes and 180,000 normalized file-map bytes. A mismatched ID leaves the packet pending. Check the phase and findings after every submission.
3. `revise P J --note FILE` records one set of corrections. Identify locations, observed behavior, expectations and what to preserve. Add `--only NAME [NAME ...]` for a complete prior draft. Include every failing file. The original context and criteria travel again. Only the selected draft bodies go back. Returning extra files fails review. The preserved files are checked locally before recomposition.
4. Issue a fresh packet and repeat. `diff P J` summarizes changed lines in the two latest readable drafts without showing their contents.

## Approval and recovery

`status P J` gives the current `review_id` during review. Write a separate JSON object with exactly `review_id` and `evidence`, an array of distinct observations in criterion order, each 6–1,200 characters. The CLI checks the binding and completeness. Keep the check source, candidate version and observed outcome. A program can supply direct evidence. Assign disputed observations to a separate reviewer. A reporting parent owns the disposition of its jobs and may use independent evidence.

`accept P J --review FILE` saves `accepted/` and `acceptance.json`. Recheck with `verify P J`. Record integration and tests with `finish P J --note FILE`. Both verification and finish accept `--against DIR` for byte comparison of this job's named files, including line endings. Extra target files are allowed. Every note is plain text up to 3,000 characters.

Each job allows three rounds and four attempts. If an interrupted process leaves `running`, inspect the local and provider records before `recover P J --note FILE`. Use `takeover P J --note FILE` to stop delegation. A takeover can be closed locally without `--against` but never satisfies a dependent approval. Finish the affected branch under lead responsibility and report the exception.

## Storage

Global `--root DIR` precedes the command and overrides `COUNTERSIGN_ROOT`. The default is `~/.countersign/jobs`. Use a private parent directory. On Windows, new directories inherit its access controls. Keep plaintext packets, evidence and drafts private. Avoid links and parent traversal. Input filtering is heuristic. Review each outgoing packet yourself, including feedback and previous drafts.

## Optional direct delivery

Only use this route with permission to send the selected data to the bound workspace. It may consume quota. Check the [Claude Code CLI reference](https://code.claude.com/docs/en/cli-reference) for supported options.

1. `identity` checks the CLI, direct login and workspace. Stop if the workspace or required capabilities cannot be confirmed.
2. `bind --workspace "exact name"` saves a local identity fingerprint in `~/.countersign/account.json`. Use `--replace` only for an intentional switch. Verify with `doctor`.
3. `run P J --send` replaces issue and receive for that round. It uses a temporary working directory, standard input and flags to disable built-in tools and session persistence. These flags do not provide operating system isolation.
4. After an interruption, check the outcome and charges before explicitly adding `--retry`. The adapter is covered by offline tests only.
