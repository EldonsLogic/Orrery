#!/usr/bin/env python3
"""QA-024: our engine apps import erpnext or hrms only in tests and proofs (ADR-0080 point 2).

Every Python file under apps/engine/ is parsed with ast (strings and comments never count). An `erpnext` or
`hrms` import, from-import or dynamic import (importlib.import_module, importlib.__import__, __import__ with a
constant target; a relative target is checked against package=) fails with file and line, unless the file sits
in a directory named tests or proofs below apps/engine/. Importing frappe is allowed here: the engine apps run
inside the engine process (ADR-0080 point 2 limits only erpnext and hrms).
A dynamic import whose target cannot be evaluated fails closed; the marker comment
'# engine-app-import-check: validated-loader <reason>' on the call's lines exempts that one case.
Fail closed: a missing apps/engine folder or a file that cannot be parsed fails.
Sibling of scripts/check_no_engine_imports.py (QA-022, services and connectors), which this does not touch.

Not covered: extensionless Python scripts, a target that is a plain name (use the marker), strings handed to
frappe.get_attr or similar loaders, a loader assigned to another name (`f = importlib.import_module`), and
subprocess calls. `from importlib import import_module as load` is followed. Other in-process app trees (components/) are not
scanned: ADR-0080 point 2 names apps/engine/ only.
Prints path:line: message and exits 1 on a hit; otherwise prints OK.
Usage: check_engine_app_imports.py [--root <dir containing apps/engine/>]
"""
import argparse
import ast
import io
import sys
import tokenize
from pathlib import Path

FORBIDDEN = {"erpnext", "hrms"}
EXEMPT_DIRS = {"tests", "proofs"}
MARKER = "engine-app-import-check: validated-loader"
DYNAMIC = object()  # a target that cannot be evaluated


def forbidden_name(module):
    top = (module or "").split(".")[0]
    return top if top in FORBIDDEN else None


def comments_by_line(data):
    out = {}
    try:
        for tok in tokenize.tokenize(io.BytesIO(data).readline):
            if tok.type == tokenize.COMMENT:
                out[tok.start[0]] = tok.string
    except (tokenize.TokenError, SyntaxError):
        pass
    return out


def evaluate(node):
    """A constant string for node (literal, + concatenation, f-string of constants), or DYNAMIC."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else DYNAMIC
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = evaluate(node.left), evaluate(node.right)
        return DYNAMIC if DYNAMIC in (left, right) else left + right
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.FormattedValue):
                if v.conversion != -1 or v.format_spec is not None:
                    return DYNAMIC
                v = v.value
            val = evaluate(v)
            if val is DYNAMIC:
                return DYNAMIC
            parts.append(val)
        return "".join(parts)
    return DYNAMIC


def import_aliases(tree):
    """Local names bound by `from importlib import import_module as x` (or __import__, or from builtins)."""
    out = {"import_module", "__import__"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module in ("importlib", "builtins"):
            out.update(a.asname for a in node.names if a.asname and a.name in ("import_module", "__import__"))
    return out


def is_import_call(func, aliases):
    name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
    return name in aliases


def check_call(node):
    """('forbidden', name) | ('dynamic', None) | None for one import-API call."""
    if any(isinstance(a, ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords):
        return ("dynamic", None)
    kw = {k.arg: k.value for k in node.keywords}
    target = node.args[0] if node.args else kw.get("name")
    if target is None:
        return ("dynamic", None)
    name = evaluate(target)
    if name is DYNAMIC:
        return ("dynamic", None)
    if name.startswith("."):
        pkg_node = node.args[1] if len(node.args) > 1 else kw.get("package")
        pkg = evaluate(pkg_node) if pkg_node is not None else None
        if pkg is DYNAMIC:
            return ("dynamic", None)
        return ("forbidden", forbidden_name(pkg)) if isinstance(pkg, str) and forbidden_name(pkg) else None
    return ("forbidden", forbidden_name(name)) if forbidden_name(name) else None


def hits_in(tree, comments=None):
    """[(line, kind, name)] with kind 'forbidden' or 'dynamic'."""
    comments = comments or {}
    found, aliases = [], import_aliases(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if forbidden_name(alias.name):
                    found.append((node.lineno, "forbidden", forbidden_name(alias.name)))
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and forbidden_name(node.module):
                found.append((node.lineno, "forbidden", forbidden_name(node.module)))
        elif isinstance(node, ast.Call) and is_import_call(node.func, aliases):
            result = check_call(node)
            if result:
                kind, name = result
                end = getattr(node, "end_lineno", node.lineno) or node.lineno
                exempt = any(MARKER in comments.get(n, "") for n in range(node.lineno, end + 1))
                if kind == "forbidden" or not exempt:
                    found.append((node.lineno, kind, name))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    root = Path(ap.parse_args().root)
    base = root / "apps" / "engine"
    if not base.is_dir():
        print("apps/engine/ is missing: nothing to check, fail closed (ADR-0080 point 2)")
        return 1
    problems = []
    for path in sorted(base.rglob("*.py")):
        if EXEMPT_DIRS & set(path.relative_to(base).parts[:-1]):
            continue
        rel = path.relative_to(root).as_posix()
        try:
            data = path.read_bytes()
            tree = ast.parse(data, filename=str(path))
        except (SyntaxError, UnicodeDecodeError, ValueError) as e:
            line = (getattr(e, "lineno", None) or 1) if isinstance(e, SyntaxError) else 1
            problems.append(f"{rel}:{line}: cannot parse ({e.__class__.__name__}); fail closed (ADR-0080)")
            continue
        for line, kind, name in sorted(set(hits_in(tree, comments_by_line(data))), key=lambda h: (h[0], h[1])):
            if kind == "forbidden":
                problems.append(f"{rel}:{line}: {name} import outside tests/ and proofs/ in apps/engine (ADR-0080 point 2)")
            else:
                problems.append(f"{rel}:{line}: dynamic import target cannot be checked (ADR-0080 point 2); add "
                                "'# engine-app-import-check: validated-loader <reason>' if this loader validates its input")
    if problems:
        print("\n".join(problems))
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
