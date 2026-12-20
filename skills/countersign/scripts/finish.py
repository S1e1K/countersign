"""One optional closing assignment, offered only to a finished and preauthorized writer."""

from __future__ import annotations

from copy import deepcopy

import changes
import envelopes
import independent
import plan
import vault
from rules import need, safe_id


def _attach(state, holder, actor):
    """Transfer a pending output set without attaching any previous draft or extra evidence."""
    closing = state["lanes"].pop(holder)
    lane = state["lanes"][actor]
    lane["jobs"].extend(closing["jobs"])
    lane.update(todo=closing["todo"], status="ready")
    lane.pop("fix", None)
    lane.pop("ticket", None)
    independent.verify_assignments(
        state["scope"], {key: value["jobs"] for key, value in state["lanes"].items()}
    )
    return plan.packet(state, actor)


def prepare(state, holder, actors, packets, eligible=None):
    """Preflight every possible recipient and reserve enough budget for the largest view."""
    from rules import encode

    safe_id(holder)
    need(
        holder != "lead"
        and holder in state["lanes"]
        and set(actors) == state["lanes"].keys() - {holder}
        and "lead" in actors
        and 2 <= len(actors) <= 4,
        "Select two to four initial writers including lead, plus one separate closing assignment",
    )
    need(
        not state["metrics"]
        and not state.get("log")
        and not state.get("pool")
        and not state.get("stage")
        and not state.get("accepted")
        and not state.get("authors")
        and all(
            v["status"] == "ready" and v["todo"] and not v["drafts"]
            for v in state["lanes"].values()
        ),
        "Use first-finisher routing only on a new, complete set of assignments",
    )
    need(not state["decision"].startswith("history:"), "A measured assignment cannot change owners")
    need(state["limits"]["tokens"] is None, "A token stop requires sequential execution")
    permitted = list(actors) if eligible is None else list(eligible)
    need(
        permitted and len(permitted) == len(set(permitted)) and set(permitted) <= set(actors),
        "Select distinct authorized finishers from the initial writers",
    )
    candidates = {}
    for actor in permitted:
        candidates[actor] = _attach(deepcopy(state), holder, actor)
    sizes = {a: envelopes.size(view, actors[a][0]) for a, view in candidates.items()}
    roles = {a: envelopes.role_bytes(actors[a][0]) for a in actors}
    largest = max(candidates, key=lambda a: len(encode(candidates[a])) + sizes[a] + roles[a])
    initial = sum(envelopes.size(view, actors[a][0]) + roles[a] for a, view in packets.items())
    vault.budget(
        state,
        [*packets.values(), candidates[largest]],
        extra_bytes=initial + sizes[largest] + roles[largest],
    )
    return {
        "holder": holder,
        "version": changes.revision(state),
        "views": candidates,
        "schema_bytes": sizes,
        "role_bytes": roles,
        "rounds": {k: v["round"] for k, v in state["lanes"].items()},
        "jobs": {k: list(v["jobs"]) for k, v in state["lanes"].items()},
    }


def take(state, offer, actor, after_all=False):
    """Called under the same project lock as the new ticket. Never grant a second copy."""
    holder = offer["holder"]
    need(
        actor in offer["views"]
        and offer["version"] == changes.revision(state)
        and not state.get("log")
        and offer["jobs"] == {k: v["jobs"] for k, v in state["lanes"].items()}
        and offer["rounds"] == {k: v["round"] for k, v in state["lanes"].items()}
        and all(
            v["status"] in ("complete", "out") for a, v in state["lanes"].items() if a != holder
        )
        and state["lanes"][holder]["status"] == "ready"
        and not state["lanes"][holder]["drafts"]
        and state["lanes"][actor]["status"] == "complete"
        and not state.get("stage")
        and not state.get("accepted"),
        "Closing assignment changed. Inspect the run before continuing.",
    )
    if after_all:
        need(
            all(v["status"] == "complete" for a, v in state["lanes"].items() if a != holder),
            "Some required returns are missing",
        )
    candidate = deepcopy(state)
    view = _attach(candidate, holder, actor)
    need(view == offer["views"][actor], "Closing permissions changed during work")
    packet = vault.issue(
        candidate,
        [actor],
        "client",
        schema_bytes={actor: offer["schema_bytes"][actor]},
        role_bytes={actor: offer["role_bytes"][actor]},
    )[actor]
    need(packet == view, "Closing packet changed")
    candidate["log"].append(
        {
            "event": "finish",
            "at": vault.now(),
            "by": actor,
            "slot": holder,
            "after_all": after_all,
            "pending": sum(
                v["status"] != "complete" for k, v in candidate["lanes"].items() if k != actor
            ),
        }
    )
    state.update(candidate)
    return packet
