"""Paired protocol experiment. No model invocation and no external data."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "countersign" / "scripts"))
import dispatch as d
from rules import encode


def trial(root, count, width, changed, scoped):
    prior = {f"part-{i}.txt": chr(65 + i) * width for i in range(count)}
    edits = {n: "v2 " + body[3:] for n, body in list(prior.items())[:changed]}
    expected = prior | edits
    spec = dict(
        goal="Review section headings",
        context="",
        criteria=["Check final text"],
        outputs={k: {} for k in prior},
    )
    state = d.create(root, spec)
    args = root, state, spec

    def exchange(files):
        packet = d.issue(*args)
        reply = {"packet_id": packet["packet_id"], "files": files}
        d.receive(*args, reply)
        return len(encode(packet)) + len(encode(reply))

    initial = exchange(prior)
    d.revise(root, state, "Correct the selected headings", list(edits) if scoped else None)
    revision = exchange(edits if scoped else expected)
    if d.last_files(*args) != expected or state["phase"] != "review":
        raise RuntimeError("Output parity failed")
    return initial, revision, state["rounds"][-1]["hash"]


def compare():
    rows = []
    for count, width, changed in [
        (1, 2000, 1),
        (2, 2000, 1),
        (4, 2000, 1),
        (8, 2000, 1),
        (8, 2000, 4),
        (8, 2000, 8),
    ]:
        with tempfile.TemporaryDirectory() as tmp:
            a, b, h = trial(Path(tmp) / "full", count, width, changed, False)
            x, y, j = trial(Path(tmp) / "scoped", count, width, changed, True)
            if a != x or h != j:
                raise RuntimeError("Mismatched starting conditions or output digests")
            rows.append(
                dict(
                    files=count,
                    changed=changed,
                    first_exchange_bytes=a,
                    full_revision_bytes=b,
                    scoped_revision_bytes=y,
                    revision_saving_pct=round((b - y) * 100 / b, 1),
                    whole_job_saving_pct=round((b - y) * 100 / (a + b), 1),
                    same_output=True,
                )
            )
    return rows


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2))
