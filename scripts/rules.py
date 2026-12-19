"""Local checks for untrusted task envelopes and returned files. No execution of candidate code."""

import ast
import hashlib
import json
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
    r"|[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?<!\d)1[3-9][0-9]{9}(?!\d)"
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
        need(k not in o, "JSON 键重复")
        o[k] = v
    return o


def decode(text):
    return json.loads(
        text, object_pairs_hook=unique, parse_constant=lambda _: need(False, "非法 JSON 数值")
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
        "单号和任务名须为 2–48 个小写字母、数字或连字符，字母开头，避开设备名",
    )
    return name


def clean(s, limit=2000):
    need(
        isinstance(s, str) and s.strip() and len(s) <= limit and "\0" not in s,
        "需要长度合适的非空文本",
    )
    need(
        not SENSITIVE.search(s), "发现疑似凭据、联系方式、个人路径或内部字段，未发送。请先脱敏。"
    )
    s.encode("utf8")
    return s.strip()


def spec_ok(t):
    need(
        isinstance(t, dict) and set(t) == {"goal", "context", "criteria", "outputs"},
        "任务仅含 goal、context、criteria、outputs",
    )
    clean(t["goal"], 3000)
    need(isinstance(t["context"], str), "context 只接受手选文字")
    if t["context"]:
        clean(t["context"], 26000)
    a = t["criteria"]
    need(isinstance(a, list) and 1 <= len(a) <= 12, "请提供 1–12 条验收标准")
    for item in a:
        clean(item, 600)
    need(len({x.strip() for x in a}) == len(a), "验收项重复")
    outputs = t["outputs"]
    need(isinstance(outputs, dict) and 1 <= len(outputs) <= 8, "请明确列出 1–8 个产物")
    need(len({n.lower() for n in outputs}) == len(outputs), "存在重名文件")
    for n, rule in outputs.items():
        need(
            FILE.fullmatch(n) and not RESERVED.fullmatch(n.split(".")[0]),
            "只允许单层、英文命名的文本文件",
        )
        need(
            isinstance(rule, dict)
            and set(rule) <= {"contains", "forbid", "max_chars", "min_chars"},
            "文件规则不支持",
        )
        low, hi = rule.get("min_chars", 1), rule.get("max_chars", 30000)
        need(type(low) is int and type(hi) is int and 1 <= low <= hi <= 80000, "字符限制有误")
        for key in ("contains", "forbid"):
            need(isinstance(rule.get(key, []), list), "关键词规则须为数组")
            for w in rule.get(key, []):
                clean(w, 250)
        need(
            not set(rule.get("contains", [])).intersection(rule.get("forbid", [])),
            "关键词要求冲突",
        )
    need(len(encode(t)) <= 42000, "任务过长，请拆分")
    return t


def unpack(raw, spec):
    text = raw.strip()
    if text.startswith("\x60\x60\x60") and text.endswith("\x60\x60\x60"):
        text = re.sub(r"^\x60{3}(?:json)?\s*", "", text[:-3], count=1, flags=re.I)
    try:
        obj = decode(text)
    except (ValueError, RecursionError):
        raise ValueError("返回值需为单个合法 JSON 对象，文件内容须转义") from None
    need(
        isinstance(obj, dict) and set(obj) == {"files"} and isinstance(obj["files"], dict),
        "只接受 files 对象",
    )
    files = obj["files"]
    need(set(files) == set(spec["outputs"]), "交付文件名或数量与清单不符")
    for body in files.values():
        need(body != "<UTF-8 text>", "回稿仍含未替换的占位文本")
        need(isinstance(body, str) and "\0" not in body, "只接受 UTF-8 纯文本产物")
        need(not SENSITIVE.search(body), "疑似含隐私或凭据，已丢弃内容，不回传原文")
        body.encode("utf8")
    return files


def checks(files, spec):
    errors = []
    for name, r in spec["outputs"].items():
        s = files[name]
        if not s.strip() or not r.get("min_chars", 1) <= len(s) <= r.get("max_chars", 30000):
            errors.append(f"{name} 字符数不合格，实际 {len(s)}")
        for token in r.get("contains", []):
            if token not in s:
                errors.append(f"{name} 缺少 {token}")
        for token in r.get("forbid", []):
            if token in s:
                errors.append(f"{name} 应移除 {token}")
        try:
            if name.endswith(".json"):
                decode(s)
            if name.endswith(".py"):
                ast.parse(s)
        except (ValueError, SyntaxError, RecursionError, OverflowError):
            errors.append(f"{name} 语法检查失败")
    return errors


def link(p):
    return p.is_symlink() or (
        p.exists() and bool(getattr(p.lstat(), "st_file_attributes", 0) & 0x400)
    )


def folder(p, create=False):
    p = Path(p).absolute()
    need(".." not in p.parts, "请提供不含父目录的路径")
    for q in [*reversed(p.parents), p]:
        need(not link(q), "不接受链接或重解析目录")
    if create:
        p.mkdir(mode=0o700, parents=True, exist_ok=True)
    need(p.is_dir(), "目录不存在")
    return p


def read(p, limit=300000):
    need(
        p.is_file() and not link(p) and p.stat().st_size <= limit, "文件缺失、过大或不是普通文件"
    )
    return decode(p.read_bytes().decode("utf-8-sig"))


def read_files(path, spec, expected):
    folder(path)
    need(set(x.name for x in path.iterdir()) == set(spec["outputs"]), "产物清单已变更，停止验收")
    files = {}
    for name in spec["outputs"]:
        p = path / name
        need(not link(p) and p.is_file() and p.stat().st_size <= 240000, "产物路径或体积异常")
        files[name] = p.read_bytes().decode("utf8")
    need(digest(files) == expected, "候选文件已变化，请重新检查，不沿用旧验收")
    return files
