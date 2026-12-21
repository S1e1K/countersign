# What each writer needs to know

Use one current source of truth. The lead keeps the history, resolves superseded decisions and grants access to evidence by writer. An owner receives its goal, outputs, acceptance checks, all current shared rules and its relevant source text. Keep protected facts out of shared rules.

For routine work, do this in the assignment itself. Use the local helper only when there is enough history or repeated evidence to justify it. The helper does no inference, summarization, tracking or delivery. It reads an explicit board and selected files. It never needs a full conversation.

## Prepare once

The lead maintains one private UTF-8 JSON object. Use [short IDs and flat text filenames](protocol.md). Use a stable fact ID for a decision and replace its text when the decision changes. Remove withdrawn facts. Keep exact units, exceptions, negative requirements and unresolved conflicts. A conflict that changes the task needs resolution before delegation.

| Field | Value |
| --- | --- |
| `project` | A unique ID for this workstream |
| `rules` | Nonempty list of up to 24 shared constraints |
| `jobs` | Up to 32 owner IDs, each mapped to an object with `goal`, `outputs` and `checks`. Include the lead when writing. Each output filename belongs to one owner. |
| `facts` | Up to 512 stable IDs, each mapped to an object with `to` and either `file` or both `text` and `source`. |
| `to` | Nonempty list of owners authorized to read that item |
| `file` | A reviewed file directly under the source directory. No links, subdirectories or automatic scanning. |
| `text` and `source` | Exact excerpt or decision plus a short source locator. Include a revision or section where useful. |

Every owner gets every rule. Keep the owners of both sides of an interface on the same contract. If a requirement depends on missing text, retrieve that specific evidence before acting. Keep speculative notes separate from approved facts. A list of paths can be cheaper than sending text to a reader with local access.

## Pin a passage

For long files with a clear boundary, run `python -B scripts/context.py pin evidence/source.txt FIRST LAST --to editor`. Use inclusive line numbers starting at 1. Repeat `--to` for other authorized readers. Store the returned object as one fact. It records the location and digest without the text.

The view reads the selected lines again and stops on a mismatch. A change elsewhere can leave the digest valid. Recheck the surrounding requirements when scope changes. Include definitions, exceptions, units and dependencies as additional facts, or send the whole file when their boundaries are unclear. The pin checks content, not permission or completeness.

Use UTF-8 with LF or CRLF, up to 2,000,000 bytes per source and 80,000 characters per selection. Line endings are part of the check. Keep the board and original files private.

## Use locally

Run from the installed skill. The commands write compact UTF-8 JSON to standard output. Capture it as UTF-8 in private storage when needed. In older Windows shells use a UTF-8-aware consumer.

```sh
python -B scripts/context.py view board.json editor --sources evidence --budget 24000
python -B scripts/context.py restore received.json
```

Use a fresh view on a fresh session. The byte budget applies to the encoded message, excluding provider wrappers, tools and model output. If a view exceeds the budget, narrow the job or change the limit explicitly. No silent truncation. A restored view can be up to 160,000 bytes. The board can be up to 2 MB. Inspect each outgoing view before sharing. Validation catches some sensitive strings and cannot prove a view is safe.

## Continue without replaying unchanged evidence

If an authorized recipient has retained the exact previous restored view and confirmed its `id`, supply both. Only use a differential update where that same context is still available. A stored view is different from a model remembering it. For a new model request without retained context, reconstruct the current view locally before handing over work.

```sh
python -B scripts/context.py view board.json editor --sources evidence --retained previous.json --ack ACKNOWLEDGED_ID
python -B scripts/context.py restore change.json --retained previous.json
```

The sender keeps the rules and job in full. It transmits changed facts and withdrawal IDs when that saves bytes. A changed job or smaller full view triggers a fresh view. The receiver validates the previous state and the reconstructed result. Use only the latest requested ID. Reject a late reply even if it is internally consistent. Request a fresh view after a gap, restart or mismatch. Retain the restored object and its verified ID separately. Hashes detect accidental mismatches. They provide no authentication or freshness guarantee.

Withdrawing evidence cannot erase a disclosure. Use a separate clean session for a change of trust or access. Never forward the full board to an outside worker. Use the [file protocol](protocol.md) for version-bound artifact returns. Its stateless transport still requires all necessary task constraints on each request.

## Collect many one-pass returns

Use `gather.py` for one parallel wave of complete text files. Skip it in a shared worktree with direct edits. Give each writer its view and ask for one JSON object with the exact current `id` and a `files` map from every assigned output name to complete UTF-8 content. Save the object as `OWNER.json` in a private returns directory. Keep routing data and inputs elsewhere. Each return is limited to 200,000 bytes and each file to 80,000 characters. Supply a stable source directory through collection.

```sh
python -B scripts/gather.py board.json returns --sources evidence
python -B scripts/gather.py board.json returns --sources evidence --out candidate
```

The first command reads only. The second needs a new private destination. The helper recomputes each current view ID. It checks every submitted name, placeholder, size, possible sensitive fields and Python or JSON syntax where applicable. An outdated, missing or invalid return blocks the entire staging step. Use `repair` to address affected owners together. Keep valid returns in place. A change to shared rules invalidates all affected views. A change to one private fact leaves other writers’ views intact.

Exit 0 indicates structurally complete returns. Exit 1 lists required corrections. Exit 2 signals an input or file error. Treat a directory left by an interruption as incomplete. Staged content is untrusted. Review it, run appropriate checks in isolation and verify the integrated result. The helper never starts a worker, executes a draft, writes to an existing target or approves a release.

## Measure the whole exchange

Count the cost of building the view, reading it, running tools, correcting omissions, and checking the result. Use the same acceptance checks as a solo run. Record initial input, later input, cached input and output separately. A small assignment alone can leave subsequent model calls as the largest expense.

A retained session can minimize new input while a fresh, narrower request can minimize total input. Check both counters when the history grows. When a host reports cumulative usage for a resumed session, subtract the preceding total before attributing the next turn. The cost of cached input depends on the host. If session retention is uncertain or changed rules would expose private material, start fresh.
