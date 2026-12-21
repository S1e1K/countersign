"""Local checks for untrusted task envelopes and returned files. No execution of candidate code."""

import ast
import hashlib
import json
import os
import re
from pathlib import Path

ID = re.compile(r"[a-z][a-z0-9-]{1,47}\Z")
FILE = re.compile(
    r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}\.(?:md|txt|json|csv|html|css|js|mjs|ts|tsx|jsx|py|vue|yaml|yml|sql|xml|svelte)\Z"
)
RESERVED = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])\Z", re.I)
SENSITIVE = re.compile(
    r"-----BEGIN [^-\n]{0,50}PRIVATE KEY-----|(?:sk-(?:ant-)?|gh[pousr]_|github_pat_|xox[baprs]-)[a-z0-9_-]{12,}"
    r"|(?:AKIA|ASIA)[A-Z0-9]{16}|(?:[\\/]Users[\\/]|/home/)[^/\\\s]+[\\/]|\b[a-z]:[\\/](?!/)|file://"
    # RFC 2606 reserves these three exact second-level domains for documentation.
    # Start at the first character of a candidate run, never each possible suffix.
    r"|(?<![\w.+-])[\w.+-]+@(?!example\.(?:com|org|net)(?![\w.-]))[\w.-]+\.[a-z]{2,}"
    r"|(?<!\d)1[3-9][0-9]{9}(?!\d)"
    r"|https?://[^\s/?#]*:[^/\s]*@|https?://[^\s]*[?&](?:code|token|key|signature)="
    r"|(?:api[_-]?key|password|passwd|auth[_-]?token|access[_-]?token|client[_-]?secret|密码|口令|令牌|密钥)"
    r"[\s'\"”]*[=:：][\s'\"“]*[^\s'\",}]{3,}|(?:bearer|authorization:)\s+[a-z0-9._/-]{8,}"
    r"|(?:内部时薪|内部估工|内部额外成本|内部备注|客户个人信息)[\s'\"”]*[:：=]",
    re.I,
)


def need(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    o = {}
    for k, v in pairs:
        need(k not in o, "Duplicate JSON key")
        o[k] = v
    return o


def decode(text):
    return json.loads(
        text,
        object_pairs_hook=unique,
        parse_constant=lambda _: need(False, "Invalid JSON number"),
    )


def encode(value):
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf8")


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def safe_id(name):
    need(
        isinstance(name, str) and ID.fullmatch(name) and not RESERVED.fullmatch(name),
        "Use 2–48 lowercase letters, digits or hyphens, starting with a letter. Avoid device names.",
    )
    return name


def clean(s, limit=2000):
    need(
        isinstance(s, str) and s.strip() and len(s) <= limit and "\0" not in s,
        "Expected nonempty text within the size limit",
    )
    need(
        not SENSITIVE.search(s),
        "Remove possible credentials, contacts, personal paths or internal fields.",
    )
    s.encode("utf8")
    return s.strip()


def spec_ok(t):
    need(
        isinstance(t, dict) and set(t) == {"goal", "context", "criteria", "outputs"},
        "A task requires exactly goal, context, criteria and outputs",
    )
    clean(t["goal"], 3000)
    need(isinstance(t["context"], str), "Context must be a string")
    if t["context"]:
        clean(t["context"], 26000)
    a = t["criteria"]
    need(isinstance(a, list) and 1 <= len(a) <= 12, "Supply 1–12 review criteria")
    for item in a:
        clean(item, 600)
    need(len({x.strip() for x in a}) == len(a), "Duplicate criteria")
    outputs = t["outputs"]
    need(isinstance(outputs, dict) and 1 <= len(outputs) <= 8, "List 1–8 deliverables")
    need(len({n.lower() for n in outputs}) == len(outputs), "Duplicate names")
    for n, rule in outputs.items():
        need(
            FILE.fullmatch(n) and not RESERVED.fullmatch(n.split(".")[0]),
            "Use flat ASCII filenames with supported text extensions",
        )
        need(
            isinstance(rule, dict)
            and set(rule) <= {"contains", "forbid", "max_chars", "min_chars"},
            "Unsupported file rule",
        )
        low, hi = rule.get("min_chars", 1), rule.get("max_chars", 30000)
        need(
            type(low) is int and type(hi) is int and 1 <= low <= hi <= 80000,
            "Invalid character limits",
        )
        for key in ("contains", "forbid"):
            need(isinstance(rule.get(key, []), list), "Keyword rules require a list")
            for w in rule.get(key, []):
                clean(w, 250)
        need(
            not set(rule.get("contains", [])).intersection(rule.get("forbid", [])),
            "Conflicting keyword requirements",
        )
    need(len(encode(t)) <= 42000, "Task too large. Split the deliverables.")
    return t


def unpack(raw, spec):
    text = raw.strip()
    if text.startswith("\x60\x60\x60") and text.endswith("\x60\x60\x60"):
        text = re.sub(r"^\x60{3}(?:json)?\s*", "", text[:-3], count=1, flags=re.I)
    try:
        obj = decode(text)
    except (ValueError, RecursionError):
        raise ValueError("Return one JSON object with escaped file contents") from None
    need(
        isinstance(obj, dict) and set(obj) == {"files"} and isinstance(obj["files"], dict),
        "Expected a single files object",
    )
    files = obj["files"]
    need(set(files) == set(spec["outputs"]), "The returned filenames differ from the requested set")
    for body in files.values():
        need(body != "<UTF-8 text>", "Reply contains an unfilled placeholder")
        need(isinstance(body, str) and "\0" not in body, "Expecting plain UTF-8 text")
        need(not SENSITIVE.search(body), "Possible private data in reply. Contents omitted.")
        body.encode("utf8")
    return files


def checks(files, spec):
    errors = []
    for name, r in spec["outputs"].items():
        s = files[name]
        if not s.strip() or not r.get("min_chars", 1) <= len(s) <= r.get("max_chars", 30000):
            errors.append(f"{name} length outside limits, found {len(s)}")
        for token in r.get("contains", []):
            if token not in s:
                errors.append(f"{name} missing {token}")
        for token in r.get("forbid", []):
            if token in s:
                errors.append(f"{name} must omit {token}")
        try:
            if name.endswith(".json"):
                decode(s)
            if name.endswith(".py"):
                ast.parse(s)
        except (ValueError, SyntaxError, RecursionError, OverflowError):
            errors.append(f"{name} syntax check failed")
    return errors


def link(p):
    return p.is_symlink() or (
        p.exists() and bool(getattr(p.lstat(), "st_file_attributes", 0) & 0x400)
    )


def make_private(path, **kwargs):
    # Windows restricted tokens need the ACL inherited from the private work root.
    # A POSIX mode of 0700 requests a special Windows ACL on recent Python builds.
    if os.name == "nt":
        path.mkdir(**kwargs)
    else:
        path.mkdir(mode=0o700, **kwargs)


def folder(p, create=False):
    p = Path(p).absolute()
    need(".." not in p.parts, "Avoid parent directory segments")
    for q in [*reversed(p.parents), p]:
        need(not link(q), "Links and reparse points are not supported")
    if create:
        make_private(p, parents=True, exist_ok=True)
    need(p.is_dir(), "Missing directory")
    return p


def read(p, limit=300000):
    need(
        p.is_file() and not link(p) and p.stat().st_size <= limit,
        "File missing, too large or not a regular file",
    )
    return decode(p.read_bytes().decode("utf-8-sig"))


def read_files(path, spec, expected):
    folder(path)
    need(
        set(x.name for x in path.iterdir()) == set(spec["outputs"]),
        "The candidate file list changed",
    )
    files = {}
    for name in spec["outputs"]:
        p = path / name
        need(
            not link(p) and p.is_file() and p.stat().st_size <= 240000,
            "Unexpected artifact path or size",
        )
        files[name] = p.read_bytes().decode("utf8")
    need(digest(files) == expected, "Candidate changed. Review the new version.")
    return files
