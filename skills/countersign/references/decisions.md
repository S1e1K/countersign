# Resume without replaying the conversation

Start with the next decision. Keep its exact terms, exceptions, authority and open dependencies. Distinguish a request from a proposal and a completed action. Do not send old drafts or private history to a new writer.

## Only when continuity matters

The lead runs `cs.py record PROJECT --root ROOT --changes FILE`. The file is a JSON list of changes applied together, in order. Use a new project ID for unrelated work. The host must verify the authority and source of each change. Neither a model nor a folder name authenticates an instruction.

| Change field | Meaning |
| --- | --- |
| `key` | Stable ID of a single decision or observed fact. Separate claims that can change independently. |
| `state` | `confirmed` for a ruling, `observed` for an independently established fact, `proposed` for a suggestion, `unknown` for missing evidence, `withdrawn` to retire a basis. |
| `ref` | Lead-only short source reference. Keep the original in its approved location. |
| `value` | Short, release-safe statement with units and exceptions. Required for confirmed facts, observations and proposals. Omit for unknown or withdrawn. |
| `allow` | Job IDs approved for the value. Required for confirmed facts and observations. No implicit permission to see supporting records. |
| `depends` | Optional list of prerequisite keys. Record the prerequisite first. Changes to its version invalidate derived decisions. |
| `replaces` | For a correction, the exact prior version from `fact PROJECT KEY --root ROOT`. Exclude it on first entry. |

A proposal never changes the active decision. A competing instruction without a replacement target blocks that key as a conflict. A fresh observation cannot overrule an explicit decision, conflict or withdrawal. Resolve the authority before recording a confirmed replacement. The program enforces declared dependencies only. If a whole premise is rejected, withdraw it and independently reestablish any surviving conclusions. Do not carry its unsupported claims forward.

Add `needs` to a job as a list of keys. Only active, authorized values enter its packet. The referenced source, prior versions and unassigned facts stay with the lead. Use one writer per access boundary. A writer receiving multiple jobs sees their combined selections.

## Replace a writer

`resume PROJECT --root ROOT` finds the most recently created run and its pending work. Use a specific run directory to select an older concurrent branch. `handoff RUN ACTOR --to FRESH_ID` revokes the old return ticket, keeps valid files with original attribution and exposes only pending work through the next issue. Allow up to two changes per lane. Never give a contributor the master folder.

For an open order, use `refresh RUN --contract ID` to attach confirmed replacements and invalidate the affected tickets. Unaffected in-flight work can finish. If support for a fact is still missing, settle that decision before refreshing.

When an underlying decision changes, `resume` lists invalid jobs, and normal actions on the stale branch stop. For approved work, prepare the current brief and use `start ... --reuse latest` with the same project to retain still-valid work from the last acceptance. A new run needs its own acceptance. Do not treat an unapproved draft as a signed result. Missing initial evidence, an out-of-date dependency or an unresolved authority dispute are stop conditions for affected work.

## Check four things separately

1. Can the lead reopen the exact accepted bytes?
2. Can a fresh writer find the required facts without access to another role?
3. Is each fact still effective, including its dependencies?
4. Can someone without prior messages finish the next action correctly and leave unresolved decisions open?

For regressions, check the expected reason as well as the outcome. A failure caused by an unreadable file says nothing about whether a withdrawn instruction would have been caught.
