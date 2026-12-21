"""One local folder per writer. The lead never needs to print source bodies to relay them."""

from copy import deepcopy
from pathlib import Path
from time import monotonic, sleep

import brief
import plan
import vault
from rules import encode, folder, link, make_private, need, safe_id


def destination(path, root, inputs=None):
    target = Path(path).absolute()
    folder(target.parent)
    resolved = target.resolve()
    roots = [Path(root).resolve(), Path(__file__).resolve().parents[1]]
    if inputs is not None:
        roots.append(Path(inputs).resolve())
    need(
        not target.exists()
        and not link(target)
        and not any(resolved.is_relative_to(d) or d.is_relative_to(resolved) for d in roots),
        "Use a new private packet folder outside the inputs, skill and run storage",
    )
    return target


def bundle(d, path, actors=None, approved=None):
    """Reserve all requested tickets together, or none. No network or model calls."""
    target = destination(path, Path(d).absolute().parents[1])
    with vault.transaction(d) as (directory, state):
        ready = [k for k, lane in state["lanes"].items() if lane["status"] == "ready"]
        selected = actors if actors is not None else ready
        if approved is not None:
            need(
                set(approved) == set(selected)
                and all(approved[a] == plan.packet(state, a) for a in selected),
                "Selection changed before issue. Review the current contract.",
            )
        if not selected:
            need(state["stage"] is not None, "No pending views. Check outstanding or paused work.")
            return dict(vault.status(directory, state), issued=[], model_calls=0)
        views = vault.issue(state, selected, "local-file")
        make_private(target)
        for actor, view in views.items():
            sub = folder(target) / safe_id(actor)
            make_private(sub)
            with (folder(sub) / "task.json").open("xb") as out:
                out.write(encode(view))
        result = vault.status(directory, state)
        result.update(
            packets=str(target),
            issued=sorted(views),
            footprint=plan.footprint(views),
            model_calls=0,
        )
    return result


def summary(result):
    """Project the same outcome. Keep exceptions and revision identity, omit closed lanes."""
    keys = (
        "run",
        "phase",
        "review",
        "stage",
        "checks",
        "received",
        "waiting",
        "rejected",
        "timed_out",
        "model_calls",
    )
    short = {k: result[k] for k in keys if k in result}
    short["usage"] = {
        k: result["usage"][k] for k in ("calls", "request_bytes", "tokens", "unmetered")
    }
    pending = {
        k: v
        for k, v in result["actors"].items()
        if v["status"] != "complete" or v.get("fix") or v.get("deferred")
    }
    if pending:
        short["actors"] = pending
    if "site" in result:
        short["site"] = {k: v for k, v in result["site"].items() if k not in ("kind", "policy")}
    return short


def _outstanding(state):
    return {
        actor: lane["ticket"]
        for actor, lane in state["lanes"].items()
        if lane["status"] == "out" and state["metrics"][lane["metric"]]["transport"] == "local-file"
    }


def _wait(d, base, seconds):
    """Check filenames only. Never sleep with a run or project lock held."""
    with vault.transaction(d, write=False) as (_, state):
        tickets = _outstanding(state)
    deadline = monotonic() + seconds
    pending = set(tickets)
    while pending:
        for actor in tuple(pending):
            path = folder(base) / safe_id(actor)
            if link(path):
                # Return promptly to the ordinary collector, which rejects links.
                return tickets
            if not path.exists():
                continue
            if not path.is_dir():
                return tickets
            reply = folder(path) / "reply.json"
            if reply.exists() or link(reply):
                pending.remove(actor)
        left = deadline - monotonic()
        if not pending or left <= 0:
            break
        sleep(min(0.2, left))
    return tickets


def collect(d, path, *, wait=0, colophon=None, prefix="/", strict=False):
    """Keep validated returns. Optionally run the pinned site gate before reporting."""
    need(type(wait) is int and 0 <= wait <= 600, "Choose a local wait of 0 to 600 seconds")
    need(
        colophon is not None or (not strict and prefix == "/"),
        "Set --colophon for a local site check",
    )
    base = folder(path)
    if colophon is not None:
        import gate

        script, policy = gate.policy_for(d, colophon, prefix, strict)
        need(
            not script.resolve().is_relative_to(base.resolve()),
            "Keep the checker outside writer folders",
        )
    expected = _wait(d, base, wait) if wait else None
    received, waiting, rejected = [], [], []
    with vault.transaction(d) as (directory, state):
        if expected is not None:
            need(
                _outstanding(state) == expected,
                "Tickets changed while waiting. Check current status",
            )
        if colophon is not None:
            need(not state.get("accepted"), "Already accepted")
            need(
                state.get("site_gate") in (None, policy),
                "Do not change the gate policy during review",
            )
            state["site_gate"] = policy
        for actor in sorted(state["lanes"]):
            lane = state["lanes"][actor]
            if (
                lane["status"] != "out"
                or state["metrics"][lane["metric"]]["transport"] != "local-file"
            ):
                continue
            packet = base / safe_id(actor)
            try:
                if not packet.exists() and not link(packet):
                    waiting.append(actor)
                    continue
                local = folder(packet)
                task = local / "task.json"
                source = brief.text_file(task, brief.MAX_PACKET, keep_bom=True)
                # The issued view is immutable even if another job has changed since dispatch.
                from rules import decode, digest

                view = decode(source)
                need(
                    isinstance(view, dict)
                    and encode(view) == source.encode("utf8")
                    and view.get("ticket") == lane["ticket"],
                    "Wrong packet",
                )
                view.pop("ticket")
                need(
                    digest([state["run"], actor, lane["round"], view])[:24] == lane["ticket"],
                    "Modified packet",
                )
                reply = local / "reply.json"
                if not reply.exists() and not link(reply):
                    waiting.append(actor)
                    continue
                body = brief.text_file(reply, brief.MAX_OUTPUT)
                trial = deepcopy(state)
                vault.receive(directory, trial, actor, body)
            except (ValueError, OSError, RecursionError, TypeError, OverflowError):
                # Never echo untrusted response data. The ticket stays open for a clean return.
                rejected.append(actor)
                continue
            state.update(trial)
            received.append(actor)
        check = None
        if colophon is not None and state.get("stage"):
            check = gate.colophon(
                directory, state, state["stage"]["review"], colophon, prefix, strict
            )
        result = vault.status(directory, state)
        result.update(received=received, waiting=waiting, rejected=rejected, model_calls=0)
        if check is not None:
            result["site"] = check
        if wait:
            result["timed_out"] = bool(waiting)
        failed = (
            rejected
            or (wait and waiting)
            or (colophon is not None and check is None)
            or any(v.get("fix") or v["status"] == "paused" for v in state["lanes"].values())
            or any(v != "pass" for v in result.get("checks", {}).values())
        )
    return result, int(bool(failed))
