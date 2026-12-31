"""Reads the source of the pinned engine apps for scripts/check_engine_rigid_list.py (BPL-047): record types, functions, classes,
imports and hooks, and the values that scripts/engine_rigid_walk.py works with. It parses, it runs nothing.

A value is a set of these: ("doc", X) a record of type X, X None when unknown; ("dict", X) the same before get_doc;
("fn", path, self) a function; ("own", method, doc) a method of the framework's record class; ("class", path);
("inst", path) an object of a class; ("mod", path) a dotted name outside the source; ("str", s); ("list", values);
("tuple", values); ("table", X); ("hook", values); ("builtin", name); DATA, which holds no code; ANY, which can be anything.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import sys
import threading
from collections import defaultdict
from pathlib import Path

APPS = ("frappe", "erpnext", "hrms")
SKIP = re.compile(r"/(tests?|patches|demo|commands|node_modules)/|/test_[^/]*$|/(parallel_test_runner|boilerplate)\.py$")
TABLE = re.compile(r"`?tab([A-Z][A-Za-z0-9 ]*?)`")
SQL_WRITE = re.compile(r"\b(?:update|insert\s+into|delete\s+from)\s+`?tab([A-Z][A-Za-z0-9 ]*)?", re.IGNORECASE)
# Methods the engine calls by itself when a record is written.
LIFECYCLE = tuple("""autoname before_insert after_insert before_validate validate before_save on_update after_save on_change
before_submit on_submit before_cancel on_cancel before_update_after_submit on_update_after_submit on_trash after_delete
before_rename after_rename before_naming before_change db_insert db_update""".split())
# What else the framework's record code runs by name, and the hooks it reads. A name that is in neither fails the check.
NOT_A_WRITE = frozenset("after_mapping before_mapping before_reload".split())
KNOWN_HOOKS = frozenset("""doc_events extend_doctype_class ignore_links_on_delete naming_series_variables override_doctype_class
override_doctype_dashboards permission_query_conditions""".split())
# Hooks that the framework reads for every record while it writes it, beside doc_events and override_doctype_class.
EVERY_RECORD = ("naming_series_variables",)
DATA, ANY = ("data",), ("any",)
D, A, NONE = frozenset([DATA]), frozenset([ANY]), frozenset()
PLAIN_NAMES = ("frappe.qb", "frappe.query_builder", "frappe.db", "frappe.database", "frappe.cache", "frappe.client_cache", "frappe.local",
               "frappe.flags", "frappe.session", "frappe.form_dict", "frappe.conf", "frappe.request", "frappe.response", "frappe.message_log",
               "frappe.controllers", "frappe.lang", "frappe.json")
BASE = ("frappe.model.document.", "frappe.model.base_document.")
ROWS = ("Table", "Table MultiSelect")


def union(*values: frozenset) -> frozenset:
    out = frozenset().union(*values)
    return A if ANY in out or len(out) > 40 else out


def listed(value: frozenset) -> frozenset:
    return frozenset([("list", value)])


def member(value: frozenset) -> frozenset:
    """What a loop over the value, or an index into it, gives."""
    out = NONE
    for v in value:
        kind = v[0]
        out = union(out, v[1] if kind == "list" else v[1] | {v} if kind == "hook" else union(*v[1]) if kind == "tuple"
                    else D if kind in ("data", "str", "table", "dict") else A)
    return out


def text(node: ast.AST) -> str:
    return ast.unparse(node)


def deep(work, *args):
    """Runs the work with room for the long chains of calls in the engine."""
    out: dict = {}

    def run() -> None:
        try:
            out["value"] = work(*args)
        except BaseException as err:  # handed on below
            out["error"] = err

    limit, size = sys.getrecursionlimit(), threading.stack_size(512 * 1024 * 1024)
    sys.setrecursionlimit(100_000)
    try:
        thread = threading.Thread(target=run)
        thread.start()
        thread.join()
    finally:
        sys.setrecursionlimit(limit)
        threading.stack_size(size)
    if "error" in out:
        raise out["error"]
    return out["value"]


class Source:
    """The three apps as record types, functions, classes, imports and hooks."""

    def __init__(self, root: Path, attaches: dict[str, str]):
        self.types: dict[str, dict] = {}
        self.attached: dict[str, set[str]] = defaultdict(set)
        self.funcs: dict[str, dict] = {}
        self.classes: dict[str, list] = {}
        self.trees: dict[str, ast.Module] = {}
        self.files: dict[str, Path] = {}
        self.imports: dict[str, dict[str, str]] = defaultdict(dict)
        self.stars: dict[str, list[str]] = defaultdict(list)
        self.hooks: dict[str, dict] = {app: {} for app in APPS}
        self.by_name: dict[str, set[str]] = defaultdict(set)
        self.properties: dict[str, set[str]] = defaultdict(set)
        for app in APPS:
            base = root / app / app
            if not base.is_dir():
                raise ValueError(f"{base} is missing")
            for p in sorted(base.rglob("*")):
                if p.suffix not in (".json", ".py") or SKIP.search("/" + p.relative_to(base).as_posix()):
                    continue
                parts = p.relative_to(root / app).with_suffix("").parts
                if p.suffix == ".json":
                    self._json(p, app, ".".join(parts), attaches)
                else:
                    package = parts[-1] == "__init__"
                    self.files[".".join(parts[:-1] if package else parts)] = p
                    self._module(".".join(parts[:-1] if package else parts), ast.parse(p.read_text(encoding="utf-8")), package)
        self.controllers = {k.lower(): k for k in self.classes}
        self.fields = {n: {f["fieldname"]: f for f in t.get("fields", []) if "fieldname" in f} for n, t in self.types.items()}

    def _json(self, path: Path, app: str, dotted: str, attaches: dict[str, str]) -> None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return
        for doc in data if isinstance(data, list) else [data]:
            if not isinstance(doc, dict):
                continue
            if doc.get("doctype") == "DocType" and path.stem == path.parent.name:
                self.types[doc["name"]] = {**doc, "app": app, "path": dotted}
            if target := doc.get(attaches.get(str(doc.get("doctype")), "")):
                self.attached[target].add(f"the shipped {doc['doctype']} '{path.stem}'")

    def _module(self, mod: str, tree: ast.Module, package: bool) -> None:
        self.trees[mod] = tree
        names = self.imports[mod]
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom):
                src = n.module or ""
                if n.level:
                    base = mod.split(".")
                    src = ".".join([*base[:len(base) - n.level + package], *([n.module] if n.module else [])])
                names.update({a.asname or a.name: f"{src}.{a.name}" for a in n.names if a.name != "*"})
                self.stars[mod] += [src for a in n.names if a.name == "*"]
            elif isinstance(n, ast.Import):
                names.update({a.asname or a.name.split(".")[0]: a.name if a.asname else a.name.split(".")[0] for a in n.names})
        hooks = mod in [f"{a}.hooks" for a in APPS]
        for n in [m for n in tree.body for m in (ast.walk(n) if isinstance(n, (ast.If, ast.Try)) else [n])]:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._function(f"{mod}.{n.name}", n, mod, None)
            elif isinstance(n, ast.ClassDef):
                cls = f"{mod}.{n.name}"
                self.classes[cls] = [d for b in n.bases if (d := self.dotted(b, mod))]
                for m in n.body:
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        self._function(f"{cls}.{m.name}", m, mod, cls)
            elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
                if isinstance(n.value, ast.Name):
                    names.setdefault(n.targets[0].id, f"{mod}.{n.value.id}")
                if hooks:
                    known = self.hooks[mod.split(".")[0]]
                    known[n.targets[0].id] = self._constant(n.value, known)

            elif hooks and isinstance(n, (ast.Assign, ast.AugAssign, ast.Delete, ast.For, ast.While, ast.With)):
                raise ValueError(f"the search cannot read this part of a hook: {text(n)[:80]}")

    def unknown_names(self) -> list[str]:
        """Events and hooks that the framework's record code uses and that the search does not know."""
        out = set()
        for mod, tree in self.trees.items():
            for n in ast.walk(tree) if mod.startswith("frappe.model.") else ():
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.args and isinstance(n.args[0], ast.Constant):
                    known = {"run_method": {*LIFECYCLE, *NOT_A_WRITE}, "get_hooks": KNOWN_HOOKS}.get(n.func.attr)
                    if known is not None and n.args[0].value not in known:
                        out.add(f"the framework's record code uses {n.args[0].value} ({mod}), which the search does not know")
        return sorted(out)

    def _constant(self, node: ast.AST, known: dict):
        """The value of a hook. A part that is no constant raises, since a hook the search cannot read hides its records."""
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name) and node.id in known:
            return known[node.id]
        if isinstance(node, (ast.List, ast.Tuple)):
            return tuple(self._constant(e, known) for e in node.elts)
        if isinstance(node, ast.Dict) and None not in node.keys:
            return {self._constant(k, known): self._constant(v, known) for k, v in zip(node.keys, node.values)}
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("tuple", "list") and len(node.args) == 1:
            return tuple(self._constant(node.args[0], known))
        raise ValueError(f"the search cannot read this part of a hook: {text(node)[:80]}")

    def _function(self, name: str, node: ast.AST, mod: str, cls: str | None) -> None:
        self.funcs[name] = {"node": node, "mod": mod, "cls": cls}
        self.by_name[node.name].add(name)
        if cls and any("property" in text(d) for d in node.decorator_list):
            self.properties[node.name].add(name)

    def dotted(self, node: ast.AST, mod: str) -> str | None:
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return None
        return ".".join([self.imports[mod].get(node.id, f"{mod}.{node.id}"), *reversed(parts)])

    def resolve(self, dotted: str | None, depth: int = 0) -> str | None:
        """A dotted name as a known function or class, through re-exports."""
        if not dotted or depth > 8:
            return None
        if dotted in self.funcs or dotted in self.classes:
            return dotted
        mod, _, name = dotted.rpartition(".")
        ways = [self.imports[mod].get(name)] if mod in self.imports else []
        ways += [f"{star}.{name}" for star in self.stars.get(mod, ())]
        return next((r for w in ways if w and w != dotted and (r := self.resolve(w, depth + 1))), None)

    def function(self, path: str, what: str) -> str:
        got = self.resolve(path)
        if got not in self.funcs:
            raise ValueError(f"{what} {path} is not in the source")
        return got

    def digest(self, path: str) -> str:
        """Ten characters that change when the text of a function changes."""
        f = self.funcs[path]
        lines = self.files[f["mod"]].read_text(encoding="utf-8").splitlines()[f["node"].lineno - 1:f["node"].end_lineno]
        return hashlib.sha256("\n".join(line.rstrip() for line in lines).encode()).hexdigest()[:10]

    def method(self, cls: str | None, name: str, seen: tuple = ()) -> str | None:
        if cls is None or cls in seen:
            return None
        if f"{cls}.{name}" in self.funcs:
            return f"{cls}.{name}"
        return next((m for b in self.classes.get(cls, []) if (m := self.method(self.resolve(b), name, (*seen, cls)))), None)


def paths_of(value) -> list[str]:
    """Every text in a hook."""
    if isinstance(value, str):
        return [value]
    return [p for v in (value.values() if isinstance(value, dict) else value if isinstance(value, tuple) else ()) for p in paths_of(v)]
