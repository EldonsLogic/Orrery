"""Follows the code of the pinned engine apps for scripts/check_engine_rigid_list.py (BPL-047).

`Walk` goes through a function and works out what each name can hold, so that a call on a record goes to the methods of that
record. It fails closed: a call it cannot resolve is kept as open, and `Reach` reports every record that reaches an open call,
unless scripts/engine_rigid_exceptions.py names that call.
"""
from __future__ import annotations

import ast
import builtins
import re
from collections import Counter, defaultdict, deque

from engine_rigid_calls import READS, SENDS, Call
from engine_rigid_source import (A, ANY, APPS, BASE, D, EVERY_RECORD, LIFECYCLE, NONE, PLAIN_NAMES, ROWS, SQL_WRITE, TABLE, Source,
                                 listed, member, paths_of, text, union)


class Walk:
    """What each function does, for each kind of argument it is called with. `cuts` are functions it does not go into."""

    MOST = 40  # different arguments of one function; more are taken together as ANY

    def __init__(self, src: Source, cuts: tuple[str, ...] = ()):
        self.src, self.cuts = src, cuts
        self.done: dict[tuple, dict] = {}
        self.seen = Counter()
        self.cut_met: set[str] = set()
        self.values: dict[tuple, frozenset] = {}
        self.events: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        self.classes_of: dict[str, list[str]] = {}
        self.regional: dict[str, list[str]] = defaultdict(list)
        self.types_of: dict[str, set[str]] = defaultdict(set)
        self.fills: dict[tuple, list] = defaultdict(list)
        over = defaultdict(list)
        for app in APPS:
            hooks = src.hooks[app]
            for names, events in (hooks.get("doc_events") or {}).items():
                for name in names if isinstance(names, tuple) else (names,):
                    for event, paths in events.items():
                        self.events[name][event] += [src.function(p, "the hook") for p in paths_of(paths)]
            for key in EVERY_RECORD:
                self.events["*"]["autoname"] += [src.function(p, "the hook") for p in paths_of(hooks.get(key) or {})]
            for key in ("override_doctype_class", "extend_doctype_class"):
                for name, paths in (hooks.get(key) or {}).items():
                    over[name] += [c for p in paths_of(paths) if (c := src.resolve(p)) in src.classes or src.function(p, "the class")]
            for pairs in (hooks.get("regional_overrides") or {}).values():
                for path, by in pairs.items():
                    if (got := src.resolve(path)) in src.funcs:
                        self.regional[got].append(src.function(by, "the regional function"))
        for name, kind in src.types.items():
            own = src.controllers.get(f"{kind['path']}.{re.sub('[ -]', '', name)}".lower())
            self.classes_of[name] = [c for c in (*over[name], own) if c]
            for c in self.classes_of[name]:
                self.types_of[c].add(name)
        for path, f in src.funcs.items():
            for n in ast.walk(f["node"]) if f["cls"] else ():
                if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and n.value:
                    for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                        for x in t.elts if isinstance(t, ast.Tuple) else [t]:
                            if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id == "self":
                                self.fills[f["cls"], x.attr].append((path, n.value if x is t else None))

    def cut(self, path: str) -> bool:
        hit = [c for c in self.cuts if path == c or c.endswith(".") and path.startswith(c)]
        self.cut_met.update(hit)
        return bool(hit)

    def method_of(self, name: str, method: str) -> str | None:
        found = next((m for c in self.classes_of[name] if (m := self.src.method(c, method))), None)
        return None if found and found.startswith(BASE) else found

    def key(self, path: str, self_value: frozenset | None, args: dict[str, frozenset]) -> tuple:
        key = (path, self_value, tuple(sorted(args.items())))
        if key not in self.done:
            if self.seen[path] >= self.MOST:
                key = (path, self_value if self.seen[path] < 4 * self.MOST else self_value and A, (("*", A),))
            self.seen[path] += 1
        return key

    def bind(self, path: str, self_value: frozenset | None, args: list, kwargs: dict) -> tuple:
        """The key of a call with these arguments."""
        f = self.src.funcs[path]
        a = f["node"].args
        names = [x.arg for x in (*a.posonlyargs, *a.args)]
        if f["cls"] and "staticmethod" not in map(text, f["node"].decorator_list):
            names = names[1:]
        every = {*names, *(x.arg for x in a.kwonlyargs)}
        return self.key(path, self_value or (frozenset([("inst", f["cls"])]) if f["cls"] else None),
                        {**dict(zip(names, args)), **{n: v for n, v in kwargs.items() if n in every}})

    def unknown(self, path: str, self_value: frozenset | None = None) -> tuple:
        """The key of a call whose arguments are not known."""
        cls = self.src.funcs[path]["cls"]
        docs = sorted(self.types_of.get(cls, ()))
        return self.key(path, self_value or (frozenset(("doc", n) for n in docs[:1]) or frozenset([("inst", cls)]) if cls else None), {"*": A})

    def run(self, key: tuple) -> dict:
        if key not in self.done:
            self.done[key] = {"acts": set(), "sets": set(), "writes": set(), "calls": set(), "open": set(), "maybe": set(),
                              "makes": set(), "names": set(), "gives": A}
            Body(self, key, self.done[key]).walk()
        return self.done[key]

    def lifecycle(self, name: str) -> list[tuple]:
        """The methods and hooks that run when this record is written."""
        doc = frozenset([("doc", name)])
        own = [self.key(m, doc, {}) for hook in LIFECYCLE if (m := self.method_of(name, hook)) and not self.cut(m)]
        return own + [self.bind(p, None, [doc, D], {}) for n in (name, "*") for hook in LIFECYCLE
                      for p in self.events[n].get(hook, ()) if not self.cut(p)]


class Body:
    """One function with one set of arguments."""

    def __init__(self, walk: Walk, key: tuple, out: dict, mod: str | None = None):
        self.w, self.src, self.key, self.out = walk, walk.src, key, out
        f = self.src.funcs.get(key[0])
        self.node, self.mod, self.cls = (f["node"], f["mod"], f["cls"]) if f else (None, mod, None)
        self.vars: dict[str, frozenset] = {}
        self.memo: dict[int, frozenset] = {}
        self.params: set[str] = set()
        self.inner: set[str] = set()
        self.quiet = True

    def walk(self) -> None:
        """Assignments first, until no variable gains a value, then what the function does."""
        self.settle()
        self.quiet, self.memo = False, {}
        gives = []
        for n in self.nodes:
            if isinstance(n, ast.expr):
                self.value(n)
            if isinstance(n, ast.Return):
                gives.append(self.value(n.value) if n.value else D)
            elif isinstance(n, (ast.Yield, ast.YieldFrom)):
                gives.append(A)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                self._text(n.value)
        for d in self.node.decorator_list:  # a decorator runs with the function; a caching one is cut
            for v in self.value(d):
                if v[0] == "fn" and v[1] not in READS:
                    self.call(v[1], None, None)
        self.out["gives"] = union(*gives) if gives else D
        for path in self.w.regional.get(self.key[0], ()):
            self.out["calls"].add(self.w.key(path, None, dict(self.key[2])))

    def _text(self, s: str) -> None:
        self.out["names"].update(t for t in (s, *TABLE.findall(s)) if t in self.src.types)
        if s.split(".")[0] in APPS and (path := self.src.resolve(s)) in self.src.funcs:
            if path.rsplit(".", 1)[1] in SENDS:
                self.out["acts"].add("sends")
            self.call(path, None, None)  # enqueue and friends take a dotted path
        for name in SQL_WRITE.findall(s):
            if name.strip() in self.src.types:
                self.out["sets"].add(name.strip())
            elif not name:
                self.out["open"].add((self.key[0], "SQL on a computed table"))

    def settle(self) -> None:
        a, given = self.node.args, dict(self.key[2])
        first = [*a.posonlyargs, *a.args]
        preset = {**dict(zip([p.arg for p in first][len(first) - len(a.defaults):], a.defaults)),
                  **{p.arg: d for p, d in zip(a.kwonlyargs, a.kw_defaults) if d}}
        kinds = set(map(text, self.node.decorator_list))
        for i, p in enumerate([*first, *a.kwonlyargs]):
            self.params.add(p.arg)
            if i == 0 and self.cls and "staticmethod" not in kinds:
                self.vars[p.arg] = frozenset([("class", self.cls)]) if "classmethod" in kinds else self.key[1] or frozenset([("inst", self.cls)])
            elif p.arg in given:
                self.vars[p.arg] = given[p.arg]
            else:
                self.vars[p.arg] = self.value(preset[p.arg]) if "*" not in given and p.arg in preset else A
        for p in (a.vararg, a.kwarg):
            if p:
                self.vars[p.arg] = A
        skip = {id(x) for st in self.node.body for n in ast.walk(st) for d in getattr(n, "decorator_list", ()) for x in ast.walk(d)}
        self.nodes = [n for st in self.node.body for n in ast.walk(st) if id(n) not in skip]
        for n in self.nodes:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                self.inner.add(getattr(n, "name", "lambda"))
                for p in [*n.args.posonlyargs, *n.args.args, *n.args.kwonlyargs, n.args.vararg, n.args.kwarg]:
                    if p:
                        self.vars.setdefault(p.arg, A)
        for _ in range(8):
            before, self.memo = dict(self.vars), {}
            for n in self.nodes:
                self._assign(n)
            if self.vars == before:
                return
        self.vars = {n: v if n in self.params else A for n, v in self.vars.items()}

    def _assign(self, n: ast.AST) -> None:
        if isinstance(n, ast.Assign):
            value = self.value(n.value)
            for t in n.targets:
                if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and value != D:
                    self._add(t.value.id, listed(value))
                else:
                    self._bind(t, value)
        elif isinstance(n, (ast.AnnAssign, ast.NamedExpr, ast.AugAssign)) and n.value:
            self._bind(n.target, self.value(n.value))
        elif isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)):
            self._bind(n.target, member(self.value(n.iter)))
        elif isinstance(n, ast.withitem) and n.optional_vars:
            self._bind(n.optional_vars, self.value(n.context_expr))
        elif isinstance(n, ast.ExceptHandler) and n.name:
            self._add(n.name, D)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.args:
            if n.func.attr in ("append", "add", "insert", "setdefault", "extend", "update"):
                value = self.value(n.args[-1])
                if value != D:
                    self._add(n.func.value.id, value if n.func.attr in ("extend", "update") else listed(value))

    def _add(self, name: str, value: frozenset) -> None:
        if name in self.vars or name not in self.src.imports[self.mod]:
            self.vars[name] = union(self.vars.get(name, NONE), value)

    def _bind(self, t: ast.AST, value: frozenset) -> None:
        if isinstance(t, ast.Name):
            self.vars[t.id] = union(self.vars.get(t.id, NONE), value)
        elif isinstance(t, (ast.Tuple, ast.List)):
            for i, x in enumerate(t.elts):
                self._bind(x.value if isinstance(x, ast.Starred) else x, union(*(
                    v[1][i] if v[0] == "tuple" and len(v[1]) == len(t.elts) else member(frozenset([v])) for v in value)))

    def value(self, n: ast.AST) -> frozenset:
        if id(n) not in self.memo:
            self.memo[id(n)] = A
            self.memo[id(n)] = self._value(n)
        return self.memo[id(n)]

    def _value(self, n: ast.AST) -> frozenset:
        if isinstance(n, ast.Constant):
            return frozenset([("str", n.value)]) if isinstance(n.value, str) and len(n.value) < 80 else D
        if isinstance(n, ast.Name):
            return self._name(n)
        if isinstance(n, ast.Attribute):
            on = self.value(n.value)
            if on & {ANY, ("doc", None)}:  # it can be a property, which runs a method
                self.possible(text(n), self.src.properties.get(n.attr, ()))
            return union(*(self.attribute(v, n.attr) for v in on))
        if isinstance(n, ast.Call):
            return Call(self, n).result()
        if isinstance(n, (ast.List, ast.Set)):
            return listed(union(*map(self.value, n.elts))) if n.elts else D
        if isinstance(n, ast.Tuple):
            return frozenset([("tuple", tuple(map(self.value, n.elts)))]) if n.elts else D
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value == "doctype":
                    return self.as_dict(self.value(v))
            inside = union(*map(self.value, n.values))
            return D if all(v[0] in ("data", "str") for v in inside) else listed(inside)
        if isinstance(n, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            return listed(self.value(n.value if isinstance(n, ast.DictComp) else n.elt))
        if isinstance(n, ast.BoolOp):
            return union(*map(self.value, n.values))
        if isinstance(n, ast.IfExp):
            return union(self.value(n.body), self.value(n.orelse))
        if isinstance(n, ast.BinOp):
            return frozenset(v for v in self.value(n.left) | self.value(n.right) if v[0] in ("list", "tuple")) or D
        if isinstance(n, ast.Subscript):
            on, at = self.value(n.value), n.slice
            if isinstance(at, ast.Slice):
                return on
            if isinstance(at, ast.Constant) and isinstance(at.value, int):
                return union(*(v[1][at.value] if v[0] == "tuple" and at.value < len(v[1]) else member(frozenset([v])) for v in on))
            return on if any(v[0] == "builtin" for v in on) else member(on)
        if isinstance(n, (ast.NamedExpr, ast.Starred)):
            return self.value(n.value)
        if isinstance(n, (ast.Lambda, ast.Yield, ast.YieldFrom, ast.Await)):
            return A
        return D

    def _name(self, n: ast.Name) -> frozenset:
        if n.id in self.vars:
            return self.vars[n.id]
        if n.id in self.inner:  # its body is read with this function
            return frozenset([("inner", n.id)])
        dotted = self.src.dotted(n, self.mod)
        if (path := self.src.resolve(dotted)) or n.id in self.src.imports[self.mod]:
            return self.outside(path, dotted)
        if (value := self.constant(self.mod, n.id)) is not None:
            return value
        return frozenset([("builtin", n.id)]) if hasattr(builtins, n.id) else NONE if self.quiet else A

    def outside(self, path: str | None, dotted: str) -> frozenset:
        """A dotted name: a function, a class, a constant of a module, or a name outside the source."""
        if path:
            return frozenset([("fn", path, None) if path in self.src.funcs else ("class", path)])
        mod, _, name = dotted.rpartition(".")
        if not dotted.startswith(PLAIN_NAMES) and mod in self.src.trees and (value := self.constant(mod, name)) is not None:
            return value
        return frozenset([("mod", dotted)])

    def constant(self, mod: str, name: str) -> frozenset | None:
        """The value of a name that a module sets at its top level."""
        if (mod, name) not in self.w.values:
            self.w.values[mod, name] = A
            got = []
            for n in self.src.trees[mod].body if mod in self.src.trees else ():
                if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value and any(
                        isinstance(t, ast.Name) and t.id == name for t in (n.targets if isinstance(n, ast.Assign) else [n.target])):
                    out = {k: set() for k in ("acts", "sets", "writes", "calls", "open", "maybe", "makes", "names")}
                    got.append(Body(self.w, (f"{mod}.{name}", None, ()), out, mod).value(n.value))
            self.w.values[mod, name] = union(*got) if got else None
        return self.w.values[mod, name]

    def as_dict(self, types: frozenset) -> frozenset:
        """A dict or keywords with a `doctype`."""
        return frozenset(("dict", v[1] if v[0] == "str" and v[1] in self.src.types else None) for v in types)

    def attribute(self, v: tuple, name: str) -> frozenset:
        kind = v[0]
        if kind in ("data", "str", "builtin", "list", "tuple", "dict", "table"):
            return D
        if kind == "hook":
            return frozenset([v])
        if kind == "mod":
            return self.outside(self.src.resolve(f"{v[1]}.{name}"), f"{v[1]}.{name}")
        if kind == "class":
            m = self.src.method(v[1], name)
            return frozenset([("fn", m, None)]) if m else A
        if kind not in ("doc", "inst"):
            return A
        plain = kind == "doc" and name in ("name", "flags", "meta", "idx", "docstatus", "parent", "parenttype", "parentfield", "owner",
                                           "creation", "modified", "modified_by")
        if kind == "doc" and v[1] is None:
            return D if plain else A
        classes = self.w.classes_of[v[1]] if kind == "doc" else [v[1]]
        if kind == "doc" and name == "doctype":
            return frozenset([("str", v[1])])
        for c in classes:
            if m := self.src.method(c, name):
                if kind == "doc" and m.startswith(BASE):
                    return frozenset([("own", name, v)])
                if any("property" in text(d) for d in self.src.funcs[m]["node"].decorator_list):
                    return self.call(m, frozenset([v]), [])
                return frozenset([("fn", m, v)])
        if kind == "doc":
            if field := self.src.fields[v[1]].get(name):
                if field.get("fieldtype") in ROWS:
                    return listed(frozenset([("doc", field["options"] if field.get("options") in self.src.types else None)]))
                return frozenset(("str", o) for o in str(field.get("options")).split("\n") if o in self.src.types
                                 and field.get("fieldtype") == "Select") | D
            if plain:
                return D
            if any(b + c + name in self.src.funcs for b, c in zip(BASE, ("Document.", "BaseDocument."))):
                return frozenset([("own", name, v)])
        got = [x for c in classes for x in self._filled(c, name, v)]
        return union(*got) if got else A

    def _filled(self, cls: str, name: str, on: tuple, seen: tuple = ()) -> list[frozenset]:
        """What the methods of a class put into self.<name>."""
        out = []
        for path, node in self.w.fills.get((cls, name), ()):
            key = (path, name, on, id(node))
            if key not in self.w.values:
                self.w.values[key] = A
                if node is not None:
                    body = Body(self.w, (path, frozenset([on]), (("*", A),)), {})
                    body.settle()
                    self.w.values[key] = body.value(node)
            out.append(self.w.values[key])
        for b in map(self.src.resolve, self.src.classes.get(cls, [])):
            if b and b not in (cls, *seen):
                out += self._filled(b, name, on, (*seen, cls))
        return out

    # what the function does

    def note(self, kind: str, *what) -> None:
        if not self.quiet:
            self.out[kind].update(what)

    def possible(self, call: str, paths) -> None:
        """Methods that this may run; which one, the search cannot name."""
        ways = [self.w.unknown(m) for m in sorted(paths) if self.src.funcs[m]["cls"] and not m.startswith(BASE) and not self.w.cut(m)]
        for key in ways:
            self.w.run(key)
        if ways:
            self.note("maybe", (call, tuple(ways)))

    def call(self, path: str, self_value: frozenset | None, args: list | None, kwargs: dict | None = None) -> frozenset:
        """Goes into a function; `args` None stands for arguments that are not known."""
        if path.startswith(BASE) or self.w.cut(path):
            return A
        key = self.w.unknown(path, self_value) if args is None else self.w.bind(path, self_value, args, kwargs or {})
        self.note("calls", key)
        return self.w.run(key)["gives"]


class Reach:
    """What runs when a record is written, or when a job runs, over all records at once."""

    def __init__(self, walk: Walk, roots: dict[str, list[tuple]], config: frozenset, opens: frozenset, into: bool = False):
        """`into`: go on into the methods of a record that is written, and not only note that it is."""
        self.w, self.roots, self.config, self.opens, self.into = walk, roots, config, opens, into
        self.saves: dict[str, list[tuple]] = {}
        self.every, self.back = set(), defaultdict(set)
        todo = [k for keys in roots.values() for k in keys]
        while todo:
            if (key := todo.pop()) in self.every:
                continue
            self.every.add(key)
            facts = walk.run(key)
            for k in (*self.after(facts), *(k for _, ways in facts["maybe"] for k in ways)):
                self.back[k].add(key)
                todo.append(k)

    def after(self, facts: dict) -> set[tuple]:
        if not self.into:
            return facts["calls"]
        for name in facts["writes"] - self.saves.keys():
            self.saves[name] = self.w.lifecycle(name)
        return facts["calls"].union(*(self.saves[n] for n in facts["writes"]))

    def why(self, key: tuple, flagged: set[str]) -> set[str]:
        """What one function does itself that puts a record on the list, or cannot be followed."""
        facts, path = self.w.run(key), key[0]
        out = {f"{act} ({path})" for act in facts["acts"] & {"sends", "configures"} if (path, act) not in self.opens}
        out |= {f"changes {n} ({path})" for n in (facts["writes"] | facts["sets"]) & self.config if (path, n) not in self.opens}
        out |= {f"writes {n}, which is on the list ({path})" for n in facts["writes"] & flagged - self.config if (path, n) not in self.opens}
        return out | {f"reaches a call that cannot be followed: {call} ({at})" for at, call in facts["open"] if (at, call) not in self.opens}

    def risky(self, flagged: set[str]) -> set[tuple]:
        out = {k for k in self.every if self.why(k, flagged)}
        todo = list(out)
        while todo:
            new = self.back[todo.pop()] - out
            out |= new
            todo += new
        return out

    def of(self, name: str, flagged: set[str], risky: set[tuple]) -> tuple[set[str], set[tuple], set[tuple]]:
        """(reasons, functions that run, exceptions used). A method of an unnamed object counts when an object of that class can exist."""
        why, seen, made, wait, used = set(), set(self.roots[name]), set(), [], set()
        todo = deque(self.roots[name])
        while todo or wait:
            while todo:
                key = todo.popleft()
                facts = self.w.run(key)
                why |= self.why(key, flagged)
                used |= {o for o in facts["open"] if o in self.opens}
                used |= {(key[0], x) for x in facts["acts"] | facts["writes"] | facts["sets"] if (key[0], x) in self.opens}
                made |= facts["makes"]
                wait += [(call, key[0], self.w.src.funcs[k[0]]["cls"], k) for call, ways in facts["maybe"] for k in ways]
                new = self.after(facts) - seen
                seen |= new
                todo += new
            now = [x for x in wait if x[2] in made or self.w.types_of.get(x[2])]
            wait = [x for x in wait if not (x[2] in made or self.w.types_of.get(x[2]))]
            if not now:
                break
            for call, at, _, key in now:
                if key in risky:
                    if (at, call) in self.opens:
                        used.add((at, call))
                    else:
                        why.add(f"reaches a call that cannot be followed: {call} ({at})")
                elif key not in seen:
                    seen.add(key)
                    todo.append(key)
        return why, seen, used

    def each(self, flagged: set[str], risky: set[tuple]) -> dict[str, list[tuple]]:
        """What each root runs."""
        self.used, self.ran = set(), {}
        for name in self.roots:
            _, self.ran[name], used = self.of(name, flagged, risky)
            self.used |= used
        return {name: list(keys) for name, keys in self.ran.items()}

    def flagged(self) -> dict[str, set[str]]:
        """Record -> reasons, repeated until no record is added because it writes another one."""
        out: dict[str, set[str]] = {}
        while True:
            risky = self.risky(set(out))
            self.used, self.ran, new = set(), {}, {}
            for name in self.roots:
                why, self.ran[name], used = self.of(name, set(out) - {name}, risky)
                self.used |= used
                if why:
                    new[name] = why
            if new.keys() <= out.keys():
                return new
            out = new
