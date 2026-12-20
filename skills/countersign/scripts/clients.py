"""Optional subscription transports. No credentials, arbitrary commands or browser control."""

from __future__ import annotations

import json
import os
from pathlib import Path
from queue import SimpleQueue
from uuid import uuid4
import re
import shutil
import time
from contextlib import contextmanager, ExitStack
from concurrent.futures import ThreadPoolExecutor, as_completed

import envelopes
import vault
import worker
from rules import encode, need, safe_id

EFFORTS = ("low", "medium", "high")
SAFE = (
    "exec",
    "--ignore-user-config",
    "--skip-git-repo-check",
    "--ephemeral",
    "-s",
    "read-only",
    "--json",
    "--disable",
    "shell_tool",
    "--disable",
    "apps",
    "--disable",
    "plugins",
    "--disable",
    "multi_agent",
    "-c",
    'web_search="disabled"',
)


def locate():
    choices = ("codex.exe", "codex.cmd") if os.name == "nt" else ("codex",)
    for name in choices:
        found = shutil.which(name)
        if found:
            p = Path(found).absolute()
            if p.parent.resolve() != Path.cwd().resolve() and not re.search(
                r'[&|<>^%!\r\n"]', str(p)
            ):
                return str(p)
    raise worker.Unavailable("No trusted Codex CLI found on PATH. Use the current host.")


def login(provider):
    if provider == "claude":
        return worker.doctor()
    need(provider in envelopes.CODEX, "Unsupported client")
    cli = locate()
    result = worker.invoke([cli, "login", "status"])
    data = (result.stdout + b"\n" + result.stderr).decode("utf8", "replace")
    if result.returncode or not re.search(r"(?m)^Logged in using ChatGPT\s*$", data):
        raise worker.Unavailable("Codex requires a ChatGPT login. No API fallback.")
    return {"cli": cli}


def total(usage, provider):
    fields = ["input_tokens", "output_tokens"]
    if provider == "claude":
        fields += ["cache_read_input_tokens", "cache_creation_input_tokens"]
    if all(type(usage.get(k)) is int and usage[k] >= 0 for k in fields):
        return sum(usage[k] for k in fields)
    return None


def codex_packet(data, effort, timeout, auth, *, text_only=False):
    need(
        effort in EFFORTS and type(timeout) is int and 20 <= timeout <= 600,
        "Invalid client options",
    )
    args = [auth["cli"], *SAFE, "-c", "model_reasoning_effort=" + effort]
    if os.name == "nt":
        args += ["-c", "windows.sandbox=unelevated"]
    shape = envelopes.schema(data)
    options = {}
    if text_only:
        args += ["-c", 'model_instructions_file="role.md"']
        options["text_role"] = envelopes.TEXT_ROLE
    if shape:
        args += ["--output-schema", "reply.schema.json"]
        options["response_schema"] = encode(shape)
    result = worker.invoke(args + ["-"], encode(data), timeout, **options)
    replies, usage = [], []
    forbidden = False
    try:
        for raw in result.stdout.splitlines():
            if not raw.strip():
                continue
            event = json.loads(raw)
            if event["type"] == "item.completed":
                item = event["item"]
                if item.get("type") == "agent_message":
                    replies.append(item["text"])
                elif item.get("type") not in ("reasoning", "plan"):
                    forbidden = True
            elif event["type"] == "turn.completed":
                usage.append(event["usage"])
            elif event["type"] in ("turn.failed", "error"):
                forbidden = True
        need(len(usage) == 1 and isinstance(usage[0], dict), "Missing usage")
        kept = {
            k: v
            for k, v in usage[0].items()
            if k
            in {"input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens"}
            and type(v) is int
            and v >= 0
        }
    except (TypeError, ValueError, KeyError, AttributeError, RecursionError):
        if result.returncode:
            raise worker.WorkerError(
                "Codex did not complete. Check login, quota and CLI options."
            ) from None
        raise worker.WorkerError("Unexpected Codex response. Check client version.") from None
    if result.returncode:
        raise worker.WorkerError(
            "Codex did not complete. Check login, quota and CLI options.", counts=kept
        )
    if forbidden or not replies or not isinstance(replies[-1], str):
        raise worker.WorkerError(
            "Tool use, failed turn or no final answer. Review locally.", counts=kept
        )
    return replies[-1], kept


def perform(data, provider, effort, timeout, auth, model):
    start = time.monotonic()
    if provider == "codex":
        raw, counts = codex_packet(data, effort, timeout, auth)
    elif provider == "codex-text":
        raw, counts = codex_packet(data, effort, timeout, auth, text_only=True)
    else:
        need(provider == "claude", "Unsupported client")
        raw, counts = worker.send(data, model, effort, timeout, auth, ticket=True)
    return raw, {
        "tokens": total(counts, provider),
        "counts": counts,
        "effort": effort,
        "elapsed_ms": round((time.monotonic() - start) * 1000),
    }


@contextmanager
def receipt(directory, historical=False):
    """Wait only for a short local write lock. Never rerun a model or replay a write."""
    until = time.monotonic() + 3
    with ExitStack() as stack:
        while True:
            try:
                pair = stack.enter_context(vault.transaction(directory, historical=historical))
                break
            except ValueError as exc:
                if not str(exc).startswith("Job is busy.") or time.monotonic() >= until:
                    raise
                time.sleep(0.025)
        yield pair


def deliver(
    directory,
    assignments,
    timeout=210,
    model="sonnet",
    *,
    approved=None,
    finish=None,
    after_all=False,
    eligible=None,
):
    """Preflight the whole batch, reserve once. Failures never start a replacement call."""
    need(
        1 <= len(assignments) <= 4
        and model in worker.ALLOWED_MODELS
        and type(timeout) is int
        and 20 <= timeout <= 600,
        "Use 1–4 approved clients and valid limits",
    )
    need(not after_all or finish, "Use --after-all only with --finish")
    need(eligible is None or finish, "Use --finisher only with --finish")
    offer = None
    with vault.transaction(directory, False) as (_, state):
        need(set(assignments) <= state["lanes"].keys(), "Only assign actors on the selected route")
        assignments = {
            a: v for a, v in assignments.items() if state["lanes"][a]["status"] != "complete"
        }
        import plan

        inspected = {a: plan.packet(state, a) for a in assignments}
        need(
            approved is None or inspected == approved,
            "Assignment changed before dispatch. Review the new grant.",
        )
        if finish is not None:
            from finish import prepare

            offer = prepare(state, finish, assignments, inspected, eligible)
        if not assignments:
            return []
        sizes = {a: envelopes.size(view, assignments[a][0]) for a, view in inspected.items()}
        roles = {a: envelopes.role_bytes(assignments[a][0]) for a in inspected}
        vault.budget(
            state, list(inspected.values()), extra_bytes=sum(sizes.values()) + sum(roles.values())
        )
    clients = {}
    for actor, (provider, effort) in assignments.items():
        safe_id(actor)
        need(effort in EFFORTS, "Invalid effort")
        if provider not in clients:
            clients[provider] = login(provider)
    with vault.transaction(directory) as (_, s):
        if offer:
            need(
                prepare(s, finish, assignments, inspected, eligible) == offer,
                "Closing permissions changed during preflight",
            )
        views = vault.issue(s, list(assignments), "client", schema_bytes=sizes, role_bytes=roles)
        need(views == inspected, "Assignment changed during preflight. Review the new grant.")
        indexes = {a: s["lanes"][a]["metric"] for a in assignments}
        for actor, (provider, effort) in assignments.items():
            s["metrics"][indexes[actor]].update(transport=provider, effort=effort)
    failures = []
    with ThreadPoolExecutor(max_workers=len(views)) as pool:
        clock = time.monotonic()
        batch_id = uuid4().hex[:12]
        completed = SimpleQueue()
        tasks = {}
        first = None

        def submit(actor):
            provider, effort = assignments[actor]
            offset = round((time.monotonic() - clock) * 1000)
            future = pool.submit(
                perform, views[actor], provider, effort, timeout, clients[provider], model
            )
            tasks[future] = (actor, offset)
            future.add_done_callback(completed.put)

        for a in assignments:
            submit(a)
        while tasks:
            task = completed.get()
            a, offset = tasks.pop(task)
            metrics = {}
            finished = False
            try:
                body, metrics = task.result()
                metrics.update(
                    batch=batch_id,
                    start_ms=offset,
                    received_ms=round((time.monotonic() - clock) * 1000),
                )
                if isinstance(body, str):
                    metrics["reply_bytes"] = len(body.encode("utf8"))
                with receipt(directory, historical=True) as (d, s):
                    from decisions import stale

                    lane = s["lanes"].get(a, {})
                    invalid = stale(d.parent, s["scope"])
                    pending = {f for job in views[a]["jobs"] for f in job["outputs"]}
                    affected = set(plan.outputs(s["scope"], invalid))
                    need(not affected.intersection(pending), "Decision expired during work")
                    need(lane.get("ticket") == views[a]["ticket"], "Expired return")
                    vault.receive(d, s, a, body, metrics)
                    finished = s["lanes"][a]["status"] == "complete"
            except (worker.WorkerError, OSError, ValueError, RecursionError, TypeError) as exc:
                if isinstance(exc, worker.WorkerError):
                    metrics.update(
                        counts=exc.counts,
                        tokens=total(exc.counts, assignments[a][0]),
                        start_ms=offset,
                        batch=batch_id,
                        received_ms=round((time.monotonic() - clock) * 1000),
                    )
                problem = (
                    {"issue": "client"}
                    if isinstance(exc, worker.WorkerError)
                    else envelopes.diagnostic(exc)
                )
                metrics.update(problem)
                with receipt(directory, historical=True) as (_, s):
                    lane = s["lanes"].get(a, {})
                    original = s["metrics"][indexes[a]]
                    if lane.get("ticket") == views[a]["ticket"]:
                        vault.expire(s, a)
                        original.update(metrics, status="failed")
                    elif original["status"] == "revoked":
                        original.update(metrics, status="superseded")
                message = (
                    str(exc)
                    if isinstance(exc, worker.WorkerError)
                    else "Response or receipt failed validation"
                )
                details = {} if isinstance(exc, worker.WorkerError) else problem
                failures.append({"actor": a, "error": message, **details})
                finished = False
            if not offer:
                continue
            if failures or not finished:
                # Do not spend a pending closing call once a required return has failed.
                offer = None
                continue
            if first is None and a in offer["views"]:
                first = a
            if first is None or (after_all and tasks):
                continue
            try:
                from finish import take

                with receipt(directory) as (_, state):
                    views[first] = take(state, offer, first, after_all)
                    indexes[first] = state["lanes"][first]["metric"]
                    provider, effort = assignments[first]
                    state["metrics"][indexes[first]].update(
                        transport=provider, effort=effort, role="finish"
                    )
            except (ValueError, OSError):
                failures.append(
                    {"actor": finish, "error": "Closing work withheld. Check the current order."}
                )
            else:
                submit(first)
            offer = None
    return failures


def review(directory, review_id, specs, assignments, timeout=210, model="sonnet"):
    """Collect one sealed assessment per authorized reader. Never send the whole record."""
    import cross

    need(
        isinstance(specs, list)
        and 1 <= len(specs) <= 4
        and len(specs) == len(assignments)
        and {spec["by"] for spec in specs} == set(assignments),
        "Supply exactly one approved client per reviewer",
    )
    need(
        type(timeout) is int and 20 <= timeout <= 600 and model in worker.ALLOWED_MODELS,
        "Invalid client options",
    )
    clients = {}
    views = {}
    indexes = {}
    with vault.transaction(directory) as (d, s):
        files = vault.current(d, s, review_id)
        for spec in specs:
            view = cross.request(
                s, files, spec, role_bytes=envelopes.role_bytes(assignments[spec["by"]][0])
            )
            if not view.get("reused"):
                views[spec["by"]] = view
        for actor in views:
            provider, effort = assignments[actor]
            need(effort in EFFORTS, "Invalid effort")
            if provider not in clients:
                clients[provider] = login(provider)
            ticket = views[actor]["ticket"]
            row = next(v for v in s["reviews"].values() if v.get("ticket") == ticket)
            indexes[actor] = row["index"]
            s["metrics"][row["index"]].update(transport=provider, role="review", effort=effort)
    if not views:
        return []
    failures = []
    with ThreadPoolExecutor(max_workers=len(views)) as pool:
        tasks = {}
        for a, view in views.items():
            p, e = assignments[a]
            tasks[pool.submit(perform, view, p, e, timeout, clients[p], model)] = a
        for task in as_completed(tasks):
            a = tasks[task]
            ticket = views[a]["ticket"]
            metrics = {}
            try:
                raw, metrics = task.result()
                if isinstance(raw, str):
                    metrics["reply_bytes"] = len(raw.encode("utf8"))
                from rules import decode

                obj = decode(raw)
                need(isinstance(obj, dict) and obj.get("ticket") == ticket, "Wrong review ticket")
                with receipt(directory) as (d, s):
                    vault.current(d, s, review_id)
                    cross.report(s, raw, metrics)
            except (worker.WorkerError, OSError, ValueError, RecursionError, TypeError) as exc:
                if isinstance(exc, worker.WorkerError):
                    metrics.update(counts=exc.counts, tokens=total(exc.counts, assignments[a][0]))
                with receipt(directory, historical=True) as (_, s):
                    original = s["metrics"][indexes[a]]
                    if original["status"] == "superseded":
                        original.update(metrics)
                    for row in s["reviews"].values():
                        if row.get("ticket") == ticket and row["status"] == "out":
                            row["status"] = "due"
                            s["metrics"][row["index"]].update(metrics, status="failed")
                message = (
                    str(exc) if isinstance(exc, worker.WorkerError) else "Review failed validation"
                )
                failures.append({"actor": a, "error": message})
    return failures
