"""Select a stable JSON object path before dispatch. Keep number literals exact."""

import json
import re

from rules import clean, encode, need, unique


class _Number(str):
    """Only the JSON decoder can supply one of these literal tokens."""


def _render(value):
    if isinstance(value, _Number):
        return str(value)
    if isinstance(value, dict):
        return (
            "{"
            + ",".join(encode(k).decode("utf8") + ":" + _render(value[k]) for k in sorted(value))
            + "}"
        )
    if isinstance(value, list):
        return "[" + ",".join(_render(v) for v in value) + "]"
    return encode(value).decode("utf8")


def pointer_keys(pointer):
    clean(pointer, 480)
    need(
        pointer.startswith("/") and not re.search(r"~(?![01])", pointer),
        "Use a nonempty JSON pointer with ~0 or ~1 escapes",
    )
    parts = pointer[1:].split("/")
    need(len(parts) <= 24, "Select at most 24 object keys")
    for token in parts:
        key = token.replace("~1", "/").replace("~0", "~")
        need(key and all(ord(c) >= 32 for c in key), "Use nonempty printable object keys")
        # A field name can be sensitive even when an isolated scalar is not recognized.
        clean(key + "=selected", 500)
        yield key


def select(text, pointer, memo):
    if "object" not in memo:
        try:
            memo["object"] = json.loads(
                text,
                object_pairs_hook=unique,
                parse_int=_Number,
                parse_float=_Number,
                parse_constant=lambda _: need(False, "Invalid JSON number"),
            )
        except (ValueError, RecursionError):
            raise ValueError("Use valid JSON with unique object keys") from None
    value = memo["object"]
    for key in pointer_keys(pointer):
        need(
            isinstance(value, dict) and key in value,
            "Record unavailable. Use existing object keys, never array positions.",
        )
        value = value[key]
    try:
        result = _render(value)
        # Screen decoded names as well as their escaped forms in the packet.
        _screen(value)
    except (RecursionError, UnicodeError):
        raise ValueError("Invalid selected JSON value") from None
    return result


def _screen(value):
    if isinstance(value, dict):
        for key, v in value.items():
            clean(key + "=selected", 72000)
            _screen(v)
    elif isinstance(value, list):
        for v in value:
            _screen(v)
    elif isinstance(value, str) and value.strip():
        clean(value, 72000)


def shorthand(source):
    """Whole file, or filename#/stable/object/key. Filenames cannot contain '#'."""
    file, sep, path = source.partition("#")
    return {"file": file, "pointer": path} if sep else file
