"""Finds the fields whose text the engine evaluates as an expression or a template, for rule (4) of
scripts/check_engine_rigid_list.py (BPL-047). It starts at every call that evaluates text, goes back through variables, arguments
and callers, and stops at a field of a record or at a text that the source itself holds. It parses, it runs nothing."""
from __future__ import annotations

import ast
from collections import defaultdict

from engine_rigid_source import APPS, Source
from engine_rigid_walk import Body, Walk

EVALUATE = frozenset("safe_eval safe_exec eval exec compile render_template validate_template from_string".split())
STORED = frozenset("get_single_value get_value get_cached_value db_get".split())  # they read a field by its name
TEXTS = frozenset(("Code", "Data", "HTML Editor", "JSON", "Long Text", "Markdown Editor", "Small Text", "Text", "Text Editor"))


class Evaluated:
    """`fields`: (record, field) -> the functions that evaluate it, the record None when the search cannot name it. `lost`: the
    functions that evaluate a text the search cannot follow to a field or a constant."""

    def __init__(self, src: Source, walk: Walk):
        self.src, self.walk = src, walk
        self.fields: dict[tuple, set[str]] = defaultdict(set)
        self.lost: set[str] = set()
        self.callers: dict[str, list] = defaultdict(list)
        self.bodies: dict[str, Body] = {}
        sites = []
        for path, f in src.funcs.items():
            for n in ast.walk(f["node"]):
                if isinstance(n, ast.Call) and (name := n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")):
                    self.callers[name].append((path, n))
                    if name in EVALUATE and not path.startswith("frappe."):
                        sites.append((path, n))
        for path, n in sites:
            text = n.args[0] if n.args else next((k.value for k in n.keywords), None)
            if text is None or not self.back(path, text, set()):
                self.lost.add(path)

    def body(self, path: str) -> Body:
        if path not in self.bodies:
            self.bodies[path] = Body(self.walk, self.walk.unknown(path), {})
            self.bodies[path].settle()
        return self.bodies[path]

    def back(self, path: str, n: ast.AST | None, seen: set) -> bool:
        """Whether every source of this text is a text field (noted) or a constant. A name that is no text field is not followed."""
        if n is None:
            return False
        if (path, id(n)) in seen:
            return True
        seen.add((path, id(n)))
        if isinstance(n, (ast.Constant, ast.Dict, ast.JoinedStr)):
            return not isinstance(n, ast.JoinedStr) or all(self.back(path, v.value, seen) for v in n.values if isinstance(v, ast.FormattedValue))
        if isinstance(n, ast.Attribute):
            return self.field(path, n.value, n.attr)
        if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
            return self.field(path, n.value, n.slice.value)
        if isinstance(n, ast.Name):
            return self.name(path, n.id, seen)
        if isinstance(n, ast.Call):
            func = n.func
            if isinstance(func, ast.Attribute) and func.attr in STORED:
                given = [*n.args, *(k.value for k in n.keywords)]
                names = [a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else None for a in given[:3]]
                record, field = (*names, None, None)[:2] if func.attr == "get_single_value" else (*names, None, None, None)[:3:2]
                return field is not None and self.noted(path, {record}, field)
            if isinstance(func, ast.Attribute) and func.attr == "get" and n.args and isinstance(n.args[0], ast.Constant):
                return self.field(path, func.value, n.args[0].value)
            parts = [*n.args, *(k.value for k in n.keywords), *([func.value] if isinstance(func, ast.Attribute) and not isinstance(func.value, ast.Name) else [])]
            if isinstance(func, ast.Attribute) and func.attr in ("strip", "replace", "format", "join", "lower"):
                parts.append(func.value)
            return bool(parts) and all([self.back(path, p, seen) for p in parts])
        if isinstance(n, (ast.BoolOp, ast.BinOp, ast.IfExp, ast.Tuple, ast.List)):
            parts = n.values if isinstance(n, ast.BoolOp) else [n.left, n.right] if isinstance(n, ast.BinOp) else \
                [n.body, n.orelse] if isinstance(n, ast.IfExp) else n.elts
            return all([self.back(path, p, seen) for p in parts])
        return False

    def field(self, path: str, on: ast.AST, name: str) -> bool:
        return self.noted(path, {v[1] for v in self.body(path).value(on) if v[0] == "doc"} or {None}, name)

    def noted(self, path: str, records: set, name: str) -> bool:
        """Notes the field, and says whether it is a text field of each record that the search can name (of any, when it names none)."""
        for record in records:
            self.fields[record, name].add(path)
        return all(any(self.src.fields[n].get(name, {}).get("fieldtype") in TEXTS for n in (self.src.types if r is None else {r} & self.src.types.keys()))
                   for r in records)

    def name(self, path: str, name: str, seen: set) -> bool:
        node = self.src.funcs[path]["node"]
        got: list = []
        for n in ast.walk(node):
            if isinstance(n, (ast.For, ast.comprehension)):
                if name in {x.id for x in ast.walk(n.target) if isinstance(x, ast.Name)}:
                    got += n.iter.elts if isinstance(n.target, ast.Name) and isinstance(n.iter, (ast.Tuple, ast.List)) else [None]
            elif isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.NamedExpr)) and n.value:
                for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                    if isinstance(t, ast.Name) and t.id == name:
                        got.append(n.value)
                    elif isinstance(t, ast.Tuple) and name in (at := [getattr(x, "id", None) for x in t.elts]):
                        same = isinstance(n.value, ast.Tuple) and len(n.value.elts) == len(at)
                        got.append(n.value.elts[at.index(name)] if same else None)
        args = [a.arg for a in (*node.args.posonlyargs, *node.args.args)]
        if name in args:
            at = args.index(name) - (1 if args[0] in ("self", "cls") else 0)
            for where, call in self.callers[node.name]:
                if where != path and not where.startswith("frappe."):
                    text = call.args[at] if len(call.args) > at else next((k.value for k in call.keywords if k.arg == name), None)
                    if text is not None:
                        got.append((where, text))
        return bool(got) and all([self.back(*g, seen) if isinstance(g, tuple) else self.back(path, g, seen) for g in got])
