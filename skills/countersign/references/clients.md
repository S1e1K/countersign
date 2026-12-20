# Clients, roles and limits

The default is local. A skill does not grant permission to delegate, use quota or share records. Use the current host when its own session can finish the work. Do not make the user shuttle material between accounts.

## A smaller role for text work

For a bounded file job use `work --client codex-text --preview` or assign `--client lead=codex-text:medium` on an authorized run. The preview is offline. The role is optional and uses the same signed-in Codex CLI, read-only sandbox, ephemeral working directory, disabled tools and ticket checks as `codex`. It uses the [per-process instructions file](https://learn.chatgpt.com/docs/config-file/config-sample) setting to replace the general coding role for this isolated call with [a fixed text-only role](../scripts/envelopes.py). It never edits global settings or accepts a role supplied in a job. Both the role and any schema count toward request bytes.

Use the normal host for repository work, interactive testing or any task requiring its broader instructions. Keep `codex` when the default role is required by the workspace. The CLI can still add context. Check the actual input meter. Keep histories separate for each client and repeat the same comparison for the single writer. If the installed CLI rejects an option, stop and review it before authorizing an alternative.

## Returning several text files

For multiple whole-text outputs, the Codex client uses `--output-schema` with a private temporary schema containing the ticket and required filenames. It rejects additional fields and still validates the return locally. Forecasts and receipts include the schema bytes. The schema does not contain the request body or source texts. Single files, JSON output, edit lists and independent predictions keep their existing protocol. Use a compatible CLI. No silent fallback or second call is made.

A failed direct receipt can include an `issue` such as `json`, `file_set`, `ticket` or `expired`. JSON locations refer to the returned envelope. The diagnostic omits draft text. Verify the current scope, then decide whether a narrower correction is worth another call. Per-file validation problems are available through `status`. Available usage counters survive a rejected answer, including a failed exit with a complete, unambiguous meter. Missing or ambiguous counts stay unknown. A transport failure never triggers a retry.

## Select an authorized transport

| Transport | How to use it | What crosses the boundary |
| --- | --- | --- |
| Native host | Assign independent work through the host's supported delegation feature. Give the minimum brief directly. | The host controls workspace access, tool availability, history and usage. |
| Local request | Use `issue` and `receive` for a writer, `review` and `report` for a reviewer. | A task-specific JSON view and a ticketed return. |
| Subscription CLI | Add `--client ACTOR=codex:medium` or `--client ACTOR=claude:medium` to `start`. Use `send RUN` with the same flags for authorized pending work. | Only the selected view is sent on standard input. Provider, effort and timeout come from the lead's command. |

Use one `--client` per writer, up to four in one concurrent batch. Choose low, medium or high effort. The Claude model defaults to sonnet. Select haiku, sonnet or opus with `--claude-model`. Allow 20–600 seconds per invocation with `--timeout`. For a reviewed list of peer specs, use `inspect RUN --at ID --spec FILE` with one authorized client per reader. This does not let a writer accept their own output.

The Codex adapter looks for a trusted Codex CLI, checks for a ChatGPT login, runs an ephemeral read-only session in a temporary directory and disables shell commands, web search, plugins, apps and further delegation. It rejects unexpected tool results. A provider may still add its own system context. The Claude Code adapter requires a bound first-party login and supported restrictions. See [account binding](protocol.md#optional-direct-delivery). Neither route accepts a supplied API key or falls back to an API. CLI availability, organization policy, quota, client version and provider-side billing settings remain external prerequisites. Stop if a subscription or authorization is unclear. Treat timeouts as possibly charged. There is no automatic model retry.

## Scope a local window

`serve RUN --writer ACTOR` opens a short-lived local view. `serve RUN --at ID --reviewer FILE` accepts a single review spec. `serve RUN --supervise ACTOR ACTOR` shows a read-only snapshot of pending counts and status for those actors. These roles cannot sign off. The one-use return closes the window service. The time limit defaults to 300 seconds and accepts 5–900 via `--ttl`. Do not post the private URL to a remote chat or reuse an expired view. Revoke outstanding writer tickets interrupted by a crash.

`serve` binds only to IPv4 loopback. The bearer secret is in the URL fragment. Anyone with that address on the machine can use the grant. A view limits what this interface returns. It cannot isolate processes running as the same operating system user, revoke data already seen, or provide proof of identity. Use OS isolation for mutually untrusted participants. Keep plaintext work records under a trusted private parent. The default is `~/.countersign/work`. On Windows new folders inherit permissions from the parent. Do not use a shared or published directory.

## Control spend

- `--max-calls` and `--max-bytes` cap ticket issues and serialized request bytes, with defaults of 4 and 160,000. A whole batch must fit before launch. Failed and revoked issues count. A ticket issued manually may never reach a model, so ticket counts are not billing records.
- `--stop-tokens` checks observed total tokens before the next sequential issue. It stops on missing usage. A single call can exceed the threshold. This is not a provider spending limit. See [planning](routing.md) for a separate historical estimate.
- `cost RUN` gives reported usage by actor, role, client and effort. Cached input and reasoning are already included in Codex input and output. Claude cache creation and read fields are additional. Unknown quantities stay unknown. These figures exclude the host conversation, preparing the brief and any other work outside the runner. Percentages measure usage, not credit for results.
- A blocked decision requires an authorized correction. A failed return needs inspection. A stale ticket cannot replace a newer draft. Data filtering is heuristic. Never forward unreviewed private records to an external client.
