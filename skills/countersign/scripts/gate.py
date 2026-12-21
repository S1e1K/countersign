"""Bind a trusted Colophon installation to the exact local stage."""

from __future__ import annotations

import hashlib
import subprocess
import sys

from rules import clean, decode, digest, folder, link, need
import vault
import worker


def policy_for(d, skill, prefix, strict):
    script = folder(folder(skill) / "scripts") / "check.py"
    need(
        script.is_file() and not link(script) and not script.resolve().is_relative_to(d.resolve()),
        "Choose a trusted Colophon skill outside this run",
    )
    need(
        clean(prefix, 180).startswith("/") and type(strict) is bool,
        "Invalid base path or strict option",
    )
    policy = {
        "prefix": prefix,
        "strict": strict,
        "script": hashlib.sha256(script.read_bytes()).hexdigest(),
    }
    return script, policy


def colophon(d, s, review, skill, prefix="/", strict=False):
    vault.current(d, s, review)
    script, policy = policy_for(d, skill, prefix, strict)
    prior = s.get("site_gate")
    need(prior in (None, policy), "Do not change the gate policy during review")
    s["site_gate"] = policy
    where = d / s["stage"]["folder"]
    cmd = [
        sys.executable,
        "-I",
        "-B",
        "-X",
        "utf8",
        str(script),
        str(where),
        "--brief",
        "--base-path",
        prefix,
    ]
    if strict:
        cmd.append("--strict")
    row = {"kind": "local", "status": "incomplete", "policy": digest(policy)}
    s["reviews"]["site"] = row
    try:
        p = subprocess.run(
            cmd,
            cwd=script.parent,
            timeout=90,
            capture_output=True,
            shell=False,
            env=worker.environment(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        data = decode(p.stdout.decode("utf8"))
        if p.returncode not in (0, 1) or not isinstance(data, dict):
            return row
        counts = {
            k: data[k] for k in ("errors", "warnings", "files", "external_refs", "retest_count")
        }
        if any(type(n) is not int or n < 0 for n in counts.values()):
            return row
        ok = (
            p.returncode == 0
            and data.get("passed") is True
            and not counts["errors"]
            and (not strict or not counts["warnings"])
        )
        groups = [
            {k: g[k] for k in ("level", "code", "count", "first_path", "first_line")}
            for g in data["groups"]
        ]
        vault.current(d, s, review)
        row.update(status="pass" if ok else "fail", groups=groups, **counts)
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        pass
    return row
