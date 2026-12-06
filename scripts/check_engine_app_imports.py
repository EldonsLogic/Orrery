#!/usr/bin/env python3
"""QA-024: our engine apps import erpnext or hrms only in tests and proofs (ADR-0080 point 2).

Every Python file under apps/engine/ is parsed with ast (strings and comments never count). An `erpnext` or
`hrms` import, from-import or dynamic import (importlib.import_module, importlib.__import__, __import__ with a
constant target; a relative target is checked against package=) fails with file and line, unless the file sits
in a directory named tests or proofs (at any depth) below apps/engine/. Importing frappe is allowed here: the
engine apps run inside the engine process (ADR-0080 point 2 limits only erpnext and hrms).
A loader bound to another name (`load = importlib.import_module`, tuple, chain, walrus, getattr) is followed. A
reference to an import API that is not called or bound (passed to map, stored in a dict) cannot be followed and fails
closed. frappe.get_attr, get_module and get_method with a constant erpnext or hrms path fail too.
A dynamic import whose target cannot be evaluated fails closed; a comment that starts with
'# engine-app-import-check: validated-loader <reason>' (a non-empty reason, the reason names the allow-list or
validation that constrains the target) on the lines of the call or reference exempts that one case.
Fail closed: a missing apps/engine folder or a file that cannot be parsed fails.
Sibling of scripts/check_no_engine_imports.py (QA-022, services and connectors), which this does not touch.

Not covered: extensionless Python scripts, a target that is a plain name (use the marker), a configured or
computed dotted path handed to frappe.get_attr or similar framework loaders (for example the record_event_sink
setting: whether anything validates that path is UNVERIFIED, this check cannot see it), loaders reached through other
objects or modules, subprocess calls, and code run from a string by exec, eval or compile
(`exec("import erpnext")` passes). `from importlib import import_module as load` is followed. Other in-process
app trees (components/) are not scanned: ADR-0080 point 2 names apps/engine/ only.
Prints path:line: message and exits 1 on a hit; otherwise prints OK.
Usage: check_engine_app_imports.py [--root <dir containing apps/engine/>]
"""
import argparse
import ast
import io
import re
import sys
import tokenize
from pathlib import Path

FORBIDDEN = {"erpnext", "hrms"}
EXEMPT_DIRS = {"tests", "proofs"}
# The documented form, at the start of the comment, with a non-empty reason.
MARKER = re.compile(r"#\s*engine-app-import-check:\s+validated-loader\s+\S")
IMPORT_APIS = {"import_module", "__import__"}
FRAMEWORK_LOADERS = {"get_attr", "get_module", "get_method"}  # frappe loaders of a dotted path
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
    """Local names bound to an import API: `from importlib import import_module as x`, then every plain name
    assigned (chain, tuple, annotated, walrus, getattr) from such a name or from importlib.import_module."""
    out = set(IMPORT_APIS)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module in ("importlib", "builtins"):
            out.update(a.asname for a in node.names if a.asname and a.name in IMPORT_APIS)
    changed = True
    while changed:
        changed = False
        for target, value in assignments(tree):
            if is_import_ref(value, out) and target.id not in out:
                out.add(target.id)
                changed = True
    return out


def assignments(tree):
    """(Name target, value node) pairs of every assignment form; tuple targets pair with a same-size tuple value."""
    def pairs(target, value):
        if isinstance(target, ast.Name):
            yield target, value
        elif isinstance(target, (ast.Tuple, ast.List)) and isinstance(value, (ast.Tuple, ast.List)) \
                and len(target.elts) == len(value.elts) and not any(isinstance(e, ast.Starred) for e in target.elts):
            for t, v in zip(target.elts, value.elts):
                yield from pairs(t, v)

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                yield from pairs(t, node.value)
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            yield from pairs(node.target, node.value)
        elif isinstance(node, ast.NamedExpr):
            yield from pairs(node.target, node.value)


def is_import_ref(node, aliases):
    """node names an import API: a bound name, x.import_module, or getattr(x, 'import_module')."""
    if isinstance(node, ast.Name):
        return node.id in aliases
    if isinstance(node, ast.Attribute):
        return node.attr in IMPORT_APIS  # x.load is not an alias use: only Name bindings are tracked
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr" \
            and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant):
        return node.args[1].value in IMPORT_APIS
    return False


def is_import_call(func, aliases):
    return is_import_ref(func, aliases)


def framework_target(node):
    """Forbidden top-level name of a constant dotted path handed to frappe.get_attr and similar, or None."""
    func = node.func
    name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
    if name not in FRAMEWORK_LOADERS or not node.args:
        return None
    path = evaluate(node.args[0])
    return forbidden_name(path) if isinstance(path, str) else None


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


def marked(node, comments):
    end = getattr(node, "end_lineno", node.lineno) or node.lineno
    return any(MARKER.match(comments.get(n, "")) for n in range(node.lineno, end + 1))


def hits_in(tree, comments=None):
    """[(line, kind, name)] with kind 'forbidden' or 'dynamic'."""
    comments = comments or {}
    found, aliases = [], import_aliases(tree)
    followed = set()  # import-API references that are called or bound: followed, not unverifiable
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and is_import_call(node.func, aliases):
            followed.add(id(node.func))
    for _, value in assignments(tree):
        if is_import_ref(value, aliases):
            followed.add(id(value))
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
                if kind == "forbidden" or not marked(node, comments):
                    found.append((node.lineno, kind, name))
        elif isinstance(node, ast.Call) and framework_target(node):
            found.append((node.lineno, "forbidden", framework_target(node)))
        elif is_import_ref(node, aliases) and isinstance(getattr(node, "ctx", ast.Load()), ast.Load) \
                and id(node) not in followed and not marked(node, comments):
            found.append((node.lineno, "dynamic", None))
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
                                "'# engine-app-import-check: validated-loader <reason>' (non-empty reason: the allow-list or "
                                "validation that constrains the target) if this loader validates its input")
    if problems:
        print("\n".join(problems))
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
