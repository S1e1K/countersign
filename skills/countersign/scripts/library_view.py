"""Opt-in evidence for reading Python library logic. Never import or execute the source."""

from __future__ import annotations

import ast

from rules import clean, need


def _command_line(node):
    if not isinstance(node, ast.If) or node.orelse:
        return False
    test = node.test
    if not (
        isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)
    ):
        return False
    parts = [test.left, test.comparators[0]]
    return any(isinstance(x, ast.Name) and x.id == "__name__" for x in parts) and any(
        isinstance(x, ast.Constant) and x.value == "__main__" for x in parts
    )


def _entrypoint(node, commands, rest):
    # Retain main when the rest of the module refers to it, or when declaring it
    # can run user code. This remains a reading aid, never an executable rewrite.
    if not (isinstance(node, ast.FunctionDef) and node.name == "main"):
        return False
    if node.decorator_list or node.returns or getattr(node, "type_params", []):
        return False
    if any(ast.iter_child_nodes(node.args)):
        return False
    others = [item for item in rest if item is not node]
    if any(
        (isinstance(n, ast.Name) and n.id == "main")
        or (isinstance(n, ast.Constant) and n.value == "main")
        or (
            isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and n.name == "main"
        )
        for item in others
        for n in ast.walk(item)
    ):
        return False
    return any(
        isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "main"
        for cmd in commands
        for n in ast.walk(cmd)
    )


def project(source, name):
    """Keep all library bodies, imports, names and docstrings. Omit CLI-only sections."""
    need(name.endswith(".py"), "Use a Python source for a library view")
    source = source.removeprefix("\ufeff")
    clean(source, 160000)
    try:
        tree = ast.parse(source)
        need(
            not any(
                isinstance(n, ast.Name) and n.id == "__name__" and not isinstance(n.ctx, ast.Load)
                for n in ast.walk(tree)
            ),
            "Use the full file when __name__ is assigned",
        )
        commands = [n for n in tree.body if _command_line(n)]
        rest = [n for n in tree.body if n not in commands]
        tree.body = [n for n in rest if not _entrypoint(n, commands, rest)]
        need(tree.body, "No library code remains")
        compact = ast.unparse(tree)
        need(ast.dump(ast.parse(compact)) == ast.dump(tree), "Cannot preserve the selected syntax")
    except (SyntaxError, OverflowError, RecursionError, MemoryError) as exc:
        raise ValueError("Cannot prepare this library view. Use selected original lines.") from exc
    return (
        f"# {name} · library view, no CLI-only blocks, comments or original line numbers\n"
        + compact
    )
