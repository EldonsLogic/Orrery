#!/usr/bin/env python3
"""QA-022: no Python file under services/ or connectors/ imports frappe, erpnext or hrms (ADR-0080 point 3).

Parses source bytes with ast, so strings and comments never count and a BOM or coding declaration works.
Catches import, from-import, and dynamic calls that resolve (per module, through import bindings) to
importlib.import_module, importlib.__import__ or builtins.__import__ / bare __import__. The target is the
first positional argument or name=; constant strings are evaluated (literals, names assigned once in the
same function or at module level, + concatenation, f-strings of constants). A relative target is checked
against package= (positional or keyword). Unrelated functions or methods that merely share the name
import_module are not flagged. Static relative imports are our own packages and are skipped.
A call to a real import API whose target cannot be evaluated fails closed; the marker comment
'# engine-import-check: validated-loader <reason>' on the call's line exempts it (only that case).
Prints path:line: message and exits 1 on a hit; otherwise prints OK.

Not covered: extensionless Python scripts, and subprocess or other child-process calls to the engine.
Usage: check_no_engine_imports.py [--root <dir containing services/ and connectors/>]
"""
import argparse
import ast
import io
import sys
import tokenize
from pathlib import Path

FORBIDDEN = {"frappe", "erpnext", "hrms"}
SCANNED = ("services", "connectors")  # code outside the engine process (ADR-0080 point 3)
MARKER = "engine-import-check: validated-loader"
IMPORT_APIS = {"importlib.import_module", "importlib.__import__", "builtins.__import__"}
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


def bindings(tree):
    """Names bound to import modules or functions by import statements: (modules, functions)."""
    mods, funcs = {"__builtins__": "builtins"}, {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name in ("importlib", "builtins"):
                    mods[a.asname or a.name] = a.name
                elif a.asname is None and a.name.split(".")[0] == "importlib":
                    mods["importlib"] = "importlib"
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            for a in node.names:
                full = f"{node.module}.{a.name}"
                if full in IMPORT_APIS:
                    funcs[a.asname or a.name] = full
    return mods, funcs


def scope_vars(scope):
    """name -> list of assigned value nodes (None for non-constant bindings) in one scope, not nested ones."""
    table = {}

    def add(name, value):
        table.setdefault(name, []).append(value)

    if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
        a = scope.args
        for arg in a.posonlyargs + a.args + a.kwonlyargs + [x for x in (a.vararg, a.kwarg) if x]:
            add(arg.arg, None)
        body = scope.body
    else:
        body = scope.body
    stack = list(body)
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            add(n.name, None)
            continue
        if isinstance(n, ast.Lambda):
            continue
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    add(t.id, n.value)
                else:
                    for x in ast.walk(t):
                        if isinstance(x, ast.Name):
                            add(x.id, None)
            stack.append(n.value)
            continue
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            if n.value is not None:
                add(n.target.id, n.value)
                stack.append(n.value)
            continue
        elif isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            add(n.id, None)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                add((a.asname or a.name).split(".")[0], None)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            add(n.name, None)
        stack.extend(ast.iter_child_nodes(n))
    return table


def evaluate(node, scopes, depth=0):
    """A constant string for node, or DYNAMIC. scopes is the innermost-first list of variable tables."""
    if depth > 20:
        return DYNAMIC
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else DYNAMIC
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = evaluate(node.left, scopes, depth + 1), evaluate(node.right, scopes, depth + 1)
        return DYNAMIC if DYNAMIC in (left, right) else left + right
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.FormattedValue):
                if v.conversion != -1 or v.format_spec is not None:
                    return DYNAMIC
                v = v.value
            val = evaluate(v, scopes, depth + 1)
            if val is DYNAMIC:
                return DYNAMIC
            parts.append(val)
        return "".join(parts)
    if isinstance(node, ast.Name):
        for i, table in enumerate(scopes):
            if node.id in table:
                values = table[node.id]
                if len(values) != 1 or values[0] is None:
                    return DYNAMIC
                return evaluate(values[0], scopes[i:], depth + 1)
    return DYNAMIC


def resolve_api(func, mods, funcs):
    if isinstance(func, ast.Name):
        if func.id in funcs:
            return funcs[func.id]
        return "builtins.__import__" if func.id == "__import__" else None
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in mods:
        full = f"{mods[func.value.id]}.{func.attr}"
        return full if full in IMPORT_APIS else None
    return None


def check_call(node, api, scopes):
    """Return ('forbidden', name) | ('dynamic', None) | None for one resolved import-API call."""
    if any(isinstance(a, ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords):
        return ("dynamic", None)
    kw = {k.arg: k.value for k in node.keywords}
    target = node.args[0] if node.args else kw.get("name")
    if target is None:
        return ("dynamic", None)
    name = evaluate(target, scopes)
    if name is DYNAMIC:
        return ("dynamic", None)
    if api == "importlib.import_module":
        pkg_node = node.args[1] if len(node.args) > 1 else kw.get("package")
        pkg = evaluate(pkg_node, scopes) if pkg_node is not None else None
        if pkg is DYNAMIC and name.startswith("."):
            return ("dynamic", None)
        if isinstance(pkg, str) and forbidden_name(pkg):
            return ("forbidden", forbidden_name(pkg))
    if not name.startswith(".") and forbidden_name(name):
        return ("forbidden", forbidden_name(name))
    return None


def hits_in(tree, comments=None):
    comments = comments or {}
    mods, funcs = bindings(tree)
    module_vars = scope_vars(tree)
    found = []

    def visit(node, scopes):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if forbidden_name(alias.name):
                    found.append((node.lineno, "forbidden", forbidden_name(alias.name)))
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and forbidden_name(node.module):
                found.append((node.lineno, "forbidden", forbidden_name(node.module)))
        elif isinstance(node, ast.Call):
            api = resolve_api(node.func, mods, funcs)
            if api:
                result = check_call(node, api, scopes)
                if result:
                    kind, name = result
                    end = getattr(node, "end_lineno", node.lineno) or node.lineno
                    exempt = any(MARKER in comments.get(n, "") for n in range(node.lineno, end + 1))
                    if kind == "forbidden" or not exempt:
                        found.append((node.lineno, kind, name))
        inner = scopes
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            inner = [scope_vars(node)] + scopes
        for child in ast.iter_child_nodes(node):
            visit(child, inner)

    visit(tree, [module_vars])
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    root = Path(ap.parse_args().root)
    problems = []
    paths = [p for d in SCANNED for p in (root / d).rglob("*.py")]
    for path in sorted(paths):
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
                problems.append(f"{rel}:{line}: forbidden engine import {name} (ADR-0080)")
            else:
                problems.append(f"{rel}:{line}: dynamic import target cannot be checked (ADR-0080); add "
                                "'# engine-import-check: validated-loader <reason>' if this loader validates its input")
    if problems:
        print("\n".join(problems))
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
