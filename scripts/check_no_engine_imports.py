#!/usr/bin/env python3
"""QA-022, QA-032, QA-033: no Python file under services/, connectors/, evals/ or infra/ imports frappe, erpnext or
hrms (ADR-0080 point 3), except the documented EXEMPT engine-bench files.

Parses source bytes with ast, so strings and comments never count and a BOM or coding declaration works.
Scans *.py, *.pyi and *.pyw (any letter case). Fails when neither services/ nor connectors/ exists under --root.
Catches:
- import and from-import of a forbidden top-level module, and a static relative import with a forbidden segment
  (from .frappe import x, from . import erpnext: a vendored copy inside services/ or connectors/), and the same
  copy reached by an absolute path that starts with services. or connectors. (import services.vendor.frappe);
- calls that resolve to an import API: importlib.import_module, importlib.__import__, builtins.__import__ and bare
  __import__, importlib.util, importlib.machinery and importlib.abc loaders, runpy.*, pkgutil.resolve_name,
  get_loader, find_loader, get_data and walk_packages, find_spec on a machinery finder (PathFinder.find_spec,
  FileFinder(p).find_spec: a name API like importlib.util.find_spec), and exec, eval and compile (a bytes source is
  decoded). A constant source is parsed and a literal engine import in it is
  forbidden; otherwise every exec and eval is dynamic, because the inner source is read without this file's aliases
  (#523 item 12). compile alone is not flagged: it only builds a code object, and exec or eval of it is.
  An API is resolved through import bindings, star imports from importlib, builtins, runpy and pkgutil, aliases by
  assignment (im = importlib.import_module, also through other names, tuples, := and class or instance attributes),
  a module held on an attribute (self.il = importlib; self.il.import_module(...)), getattr(<import module>, 'name')
  with or without a default (also as builtins.getattr, from builtins import getattr as g, or g = getattr), <module>.__getattribute__('name'),
  __builtins__['__import__'], builtins.__dict__[...] and vars(builtins)[...], .get() or .__getitem__() on any of those
  namespace dicts (any other dict method on them is dynamic), and a submodule reached the same way (getattr(importlib, 'util'), vars(importlib)['util']).
  A getattr, __getattribute__, subscript or .get on those modules with a name that cannot be evaluated is itself an
  unresolved dynamic target, and so is any other use of a module namespace dict (d = builtins.__dict__, f(vars(m))).
  A name bound to two different modules or APIs, or to a module in one place and an API in another, or a builtin name
  (__import__, exec, eval, compile) rebound to any other API anywhere in the file, is conflicted,
  and so is every alias copy of it: a call through it is dynamic and no marker exempts it. A file whose alias pass does
  not settle within MAX_PASSES passes (more than 198 alias hops) is refused as a whole (its tables are incomplete).
The target is the first positional argument or name=; constant strings are evaluated (literals, names assigned once
in the same function or at module level, + concatenation, f-strings of constants; a lambda parameter, a name bound
in a class body and a name declared global or nonlocal are never constant). A relative target is checked
against package= (positional or keyword; import_module, find_spec, resolve_name) and its own segments; a literal
engine package= is forbidden even when the name cannot be evaluated; an __import__ with a level other than a literal
0 is dynamic, because the package comes from its globals argument (#525 re-check), and a constant __import__ fromlist
item that names a vendored copy (__import__('services', fromlist=['frappe'])) is forbidden. Unrelated functions or methods that merely share the
name import_module are not flagged.
A call to a real import API whose target cannot be evaluated fails closed. Two marker comments on the call's line
exempt it (only that case, never a literal forbidden name): '# engine-import-check: validated-loader <reason>' for
importlib.import_module or __import__, and only when the enclosing function binds the module name from the return value of
refuse_engine_module() in a straight-line statement before the import (module, name = refuse_engine_module(spec); the
statement is top level or in a top-level try whose handlers all raise, and the name is stored nowhere else in the function);
'# engine-import-check: repo-owned-loader <reason>' for importlib.util.spec_from_file_location/spec_from_loader or
eval, never for exec, runpy, machinery loaders or a name-based import (QA-032 review, Medium 1 and 2). A marker
counts only in a file that MARKER_SITES lists for that marker, so a new marker site fails until a reviewed diff adds
it (#523 item 13). A marker needs a reason of at least 10 characters inside the same comment token and never exempts a
call with starred or **keyword arguments (Sam #523 round 3). The validated-loader marker never exempts a call that
passes package (import_module's second argument), globals, fromlist or a level other than a literal 0 (lbl #523 B), and
the guard does not count in a function that mentions f_locals, _getframe, currentframe or locals (they can rebind
the guarded name through the frame). For both spec_from_file_location and spec_from_loader a literal engine name
argument, or any string constant anywhere in the call's arguments with a forbidden path segment (checked after path
normalisation, any letter case: Path('/srv/frappe/x.py'), os.path.join('/srv', 'frappe'),
submodule_search_locations=['/srv/frappe']), is forbidden, marker or not; a non-constant path stays exempt under the
marker, a gap listed below. A name that cannot be evaluated outside a call is never exempt. The two real engine loaders that
use the first (services/blueprint/adapter/harness.py make_harness and services/studio/engine.py load_engine) call
refuse_engine_module() (in the first file) before importing.
Prints path:line: message and exits 1 on a hit; otherwise prints OK.

Not covered (known gaps, by design of a static check; review and the runtime guard cover them):
- in a file listed in MARKER_SITES, the repo-owned-loader marker accepts any path: spec_from_file_location(path)
  with that marker can load an EXEMPT file by path (closed by QA-036);
- a validated-loader spec naming an EXEMPT module (STUDIO_ENGINE=infra.dev.docker.isolation.raw_engine_wsgi:x):
  neither this check nor refuse_engine_module refuses it; a package attribute or pkgutil.resolve_name("pkg:mod")
  reaching an EXEMPT module already loaded (QA-036);
- a name rebound through globals()[...] or vars() assignment;
- extensionless Python scripts, sourceless .pyc files, sys.modules lookups of an EXEMPT module, and Python outside SCANNED (see the scope decision below);
- subprocess, os.system, os.exec* or any other child-process or shell call that starts the engine;
- an import API passed around without being called here (map(importlib.import_module, names), a dict of loaders,
  a default argument) and any API reached through a path this check does not resolve (a function that returns the
  module, a module taken from sys.modules or globals(), a lambda wrapper, a decorator, contextlib or functools
  wrappers, ctypes, cffi, zipimport, pickle or marshal loading, sys.meta_path or sys.path_hooks tricks, a
  .pth file or sitecustomize, an import hook installed by a dependency, pydoc.locate, importlib.resources);
- alias forms other than plain assignment (a conditional expression, starred unpacking, a for-loop target, a
  match-case, with or except capture), getattr equivalents (operator.attrgetter or methodcaller,
  inspect.getattr_static), and
  re-exports or private paths on the tracked modules (pkgutil.importlib, importlib._bootstrap._gcd_import,
  import_module.__call__, __import__('importlib').import_module), getattr reached through a type
  (object.__getattribute__(importlib, ...), types.ModuleType.__getattribute__), a machinery finder's find_spec
  reached by getattr or through a finder instance held in a variable (f = FileFinder(p); f.find_spec('frappe'): the
  constructor itself still fails closed), and a vendored-copy fromlist item that is a variable;
- an absolute import of a vendored copy under another name (a copied frappe renamed to something else) or a
  module whose name differs only by letter case on a case-insensitive file system;
- code generated or written to disk at run time, and non-Python files that run Python (notebooks, templates);
- webshop is not in FORBIDDEN here (QA-026 checks it in shipped bundles; ADR-0080 names frappe, erpnext, hrms);
- names bound only in a scope the flow-insensitive alias pass cannot tell apart (it errs towards flagging);
- a module or API name rebound through globals()['n'] = ... or vars()/__dict__ writes, or setattr with a
  starred arguments that hide the value behind a name (the check reads assignments, setattr, builtins.setattr,
  __setattr__ and aliases of setattr with a literal string name, and match, walrus and star-import bindings; a
  variable name is never read, even one assigned once, so a setattr-family call that stores a tracked API or module
  under a non-literal name is itself dynamic; writes through a namespace dict are not read); setattr reached as getattr(builtins, 'setattr')(...) or
  builtins.__dict__['setattr'](...) is not recognised;
- an import API wrapped in a value the alias pass does not unwrap (second-model read of the #523 fix): a conditional
  expression (f = importlib.import_module if c else None), a function or lambda that returns it (g()('x')), a
  builtin passthrough (next(iter([api]))), a dict or list literal holding it ({'a': api}['a'], [api][0]), and
  pkgutil.get_importer(...).find_spec (locates, does not run);
- a code object from compile() run by something other than exec or eval (types.FunctionType and the like);
- the guard is recognised by name and by straight-line dataflow only (a same-named local function in a marker file
  would pass; MARKER_SITES files are reviewed; a name declared global or nonlocal is refused) (no branches, loops or nested functions); what
  refuse_engine_module itself checks is not analysed, and review of each marker line covers the rest;
- a non-constant path under the repo-owned-loader marker, and any eval under that marker (5 reviewed MARKER_SITES);
- the module's own package code runs when an allowed module is imported, before any check: the loaders add a
  fail-closed sys.modules check after the import (an engine module loaded in-process refuses start-up), which
  detects the load, it does not prevent the package's top-level code from running (Q-795);
- a module-level import that rebinds __import__, exec, eval or getattr is not trusted: only `from re|regex import
  compile` as a direct module-level statement, with no other binding or del of compile in the file, is treated as a
  shadow of a builtin (compile alone is not flagged), and even then a compile call with 3 arguments, mode= or
  filename= is judged as the builtin; getattr tracking is never turned off; the check errs towards flagging;
- reaches the security-tooling review of #523 listed and this static check does not follow (review covers them):
  operator.methodcaller('import_module', ...) applied to importlib, a module taken from a container
  ([importlib][0]), `with nullcontext(importlib) as m`, a default-argument alias (def f(im=importlib.import_module)),
  mock.patch('frappe.db') or other string targets that import on use, a subclass of an importlib.abc or machinery
  loader that is never called by name, and a local function named refuse_engine_module in a marker file.
Scope decision (Q-736, resolved yes by Eldon 2026-12-05, done in QA-033): SCANNED is services/, connectors/, evals/
and infra/ (evals/ and infra/ ship or run beside the product). scripts/ (our tooling may name the engine in tests and
checks) and web/ (no Python product code) stay out. The missing-tree rule still needs services/ or connectors/;
evals/ or infra/ alone fails closed. EXEMPT lists the few infra/ files that run inside the engine bench, each with
its reason and every allowed hit pinned by identity (kind, name, import API or statement, source text of the
statement or call): a hit with another identity is reported, the same identity more often than pinned is reported
(hits are never deduplicated; one per import alias and per call), and a pin no hit matches, or a missing file,
fails as a stale exemption. The stale-file check runs only when evals/ or infra/ exists under the root.
Symlinks (files or directories, any suffix) in scanned trees are refused, a scanned tree root that is a symlink is
refused, and an unreadable file or directory fails closed. A file outside EXEMPT must not reach an EXEMPT file: a
static import (absolute, relative resolved against the file path, or star import from its parent package), a
literal import_module, __import__ or run_module target, or an import inside a constant exec or eval source, matched
by full dotted path or any dotted suffix that keeps the file stem. Also still open: an EXEMPT file reached through
sys.modules, an extensionless script and a sourceless .pyc (see Not covered).
Usage: check_no_engine_imports.py [--root <dir containing services/ and connectors/>] [--jobs N]
GOV-102: the files are scanned by up to MAX_WORKERS forked processes (--jobs N sets the number, 1 stays in this process);
each file is judged on its own, output order is the sorted path order, and a worker that raises, exits or dies fails the check.
"""
import argparse
import ast
import io
import multiprocessing
import os
import posixpath
import re
import stat
import sys
import tokenize
import traceback
import types
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

FORBIDDEN = {"frappe", "erpnext", "hrms"}
PRODUCT = ("services", "connectors")  # code outside the engine process (ADR-0080 point 3); one must exist
SCANNED = PRODUCT + ("evals", "infra")  # QA-033 (Q-736): they ship or run beside the product
# QA-033: files under evals/ or infra/ that run inside the engine bench (its container or its own test runner),
# so ADR-0080 point 3 does not bind them. Each entry pins every allowed hit by identity (kind, forbidden name or
# None, import API or statement, and the source text of the statement or call, QA-033 line-by-line review, items
# 6 and 11): a hit whose identity is not pinned is reported (swapping a target or an API changes the identity),
# the same identity more often than pinned is reported (stacking), and a pin no hit matches fails as a stale
# exemption. A dynamic pin binds the call's text, not its data: changing a variable the pinned call reads (a path
# or a module list defined elsewhere in the file) is not detected, so review every diff to an EXEMPT file.
# Never add services/ or connectors/ files here, and no services/ or connectors/ code may import an
# EXEMPT file.
EXEMPT = {
    "infra/dev/docker/isolation/raw_engine_wsgi.py": (
        [("forbidden", "frappe", "import frappe", "import frappe"),
         ("forbidden", "frappe", "from frappe.app import application_with_statics",
          "from frappe.app import application_with_statics  # noqa: E402  imported after the patch on purpose")],
        "SEC-004 throwaway-bench WSGI entry: runs in the engine process, mounted only by "
        "docker-compose.isolation.yml, refuses to start outside a sec004 project; the two engine imports are pinned"),
    # The two spec_from_file_location hits below move to repo-owned-loader markers when the infra test files are
    # edited (plan row QA-034); until then they are pinned by identity.
    "infra/dev/docker/tests/test_erp_014_accounting_properties.py": (
        [("dynamic", None, "importlib.util.spec_from_file_location",
          "spec = importlib.util.spec_from_file_location(\"erp_014_accounting_properties\", _SUITE)")],
        "load_tests shim: spec_from_file_location on a fixed repo path, the engine app's own ERP-014 suite"),
    "infra/dev/docker/tests/test_erp_031_real_bench_valuation.py": (
        [("dynamic", None, "importlib.import_module",
          "real = unittest.defaultTestLoader.loadTestsFromTestCase(getattr(importlib.import_module(module), cls))")],
        "imports the engine app's own change_engine.tests live classes named in run_real_bench_ci.VALUATION_LAYERS "
        "to compare test counts"),
    # Main's QA-021 eval test loads the repo's own scripts/check_eval_floors.py by a repo-constant path (two sites); it
    # is not an engine-bench file and cannot take a marker without editing a file this PR does not own, so it is pinned.
    "evals/tests/test_qa021.py": (
        [("dynamic", None, "importlib.util.spec_from_file_location",
          "spec = importlib.util.spec_from_file_location(\"check_eval_floors\", tc.aw.REPO + \"/scripts/check_eval_floors.py\")")] * 2,
        "spec_from_file_location on the repo's own scripts/check_eval_floors.py, a repo-constant path, two sites"),
    "infra/dev/docker/tests/test_inf_015_redis_hardening.py": (
        [("dynamic", None, "importlib.util.spec_from_file_location",
          "spec = importlib.util.spec_from_file_location(\"run_isolation_suite\", "
          "DOCKER_DIR / \"isolation/run_isolation_suite.py\")"),
         ("dynamic", None, "builtins.exec",
          "exec(smoke.REACH_PROBE, self.ns)  # noqa: S102 - the probe source is a constant in this repo")],
        "spec_from_file_location on the repo's isolation/run_isolation_suite.py and exec of the repo-constant "
        "smoke REACH_PROBE source"),
}
SUFFIXES = {".py", ".pyi", ".pyw"}
MARKER = "engine-import-check: validated-loader"  # import_module/__import__ in a function that calls the guard
OWNED_MARKER = "engine-import-check: repo-owned-loader"  # a file-path loader or an eval over repo-owned input
GUARD = "refuse_engine_module"
MIN_REASON = 10  # characters of reason a marker comment must carry
MARKER_SITES = {  # the only files whose marker comments count (#523 item 13); a new site needs a reviewed diff here
    "services/blueprint/adapter/harness.py": MARKER,
    "services/studio/engine.py": MARKER,
    "services/blueprint/tokens/brand_tools.py": OWNED_MARKER,
    "services/discovery/interview/catalog.py": OWNED_MARKER,
    "services/operate/runtime/untrusted.py": OWNED_MARKER,
    "services/blueprint/tests/test_engine_mapping.py": OWNED_MARKER,
    "services/gateway/redact_check.py": OWNED_MARKER,  # PLT-043: reviewed redact step by fixed path
}
IMPORT_APIS = {"importlib.import_module", "importlib.__import__", "builtins.__import__"}
EXEC_APIS = {"builtins.exec", "builtins.eval", "builtins.compile"}
NAME_APIS = {"importlib.util.find_spec", "importlib.util.resolve_name", "pkgutil.resolve_name",
             "pkgutil.get_loader", "pkgutil.find_loader", "runpy.run_module", "pkgutil.get_data",
             "pkgutil.walk_packages", "pkgutil.iter_importers"}
FINDERS = ("PathFinder", "FileFinder", "BuiltinImporter", "FrozenImporter", "WindowsRegistryFinder")
# a machinery finder's find_spec takes a module name like importlib.util.find_spec (independent review of #525)
FINDER_SPECS = {f"importlib.machinery.{f}.find_spec" for f in FINDERS}
NAME_APIS |= FINDER_SPECS
LOADER_APIS = {"importlib.util.spec_from_file_location", "importlib.util.spec_from_loader"}  # module_from_spec only
# takes a spec these (or find_spec) already produced, so it is not flagged on its own
MODULES = {"importlib", "importlib.util", "importlib.machinery", "importlib.abc", "builtins", "runpy", "pkgutil"}
STAR_NAMES = {  # names a star import from each module binds that are import APIs
    "importlib": ["import_module", "__import__"],
    "builtins": ["__import__", "exec", "eval", "compile"],
    "runpy": ["run_module", "run_path"],
    "pkgutil": ["resolve_name", "get_loader", "find_loader", "get_data", "walk_packages", "iter_importers"],
    "importlib.util": ["find_spec", "resolve_name", "spec_from_file_location", "spec_from_loader"],
    "importlib.machinery": ["SourceFileLoader", "SourcelessFileLoader", "ExtensionFileLoader", "PathFinder",
                            "FileFinder", "BuiltinImporter", "FrozenImporter", "WindowsRegistryFinder"],
    "importlib.abc": ["Loader", "MetaPathFinder", "PathEntryFinder", "ResourceLoader", "InspectLoader",
                      "ExecutionLoader", "FileLoader", "SourceLoader", "Finder"],
}
FRAME_NAMES = {"f_locals", "_getframe", "currentframe", "locals"}  # can rebind a local behind the guard's back
DICT_METHODS = frozenset(dir(dict))
DYNAMIC = object()  # a target that cannot be evaluated
MAX_PASSES = 200  # alias passes; a file that never settles is refused as a whole
MAX_WORKERS = 32  # GOV-102: most worker processes; measured on 88 cores: 16 -> 7.3 s, 32 -> 4.8 s, 88 -> 3.3 s (old 93 s)
MIN_FILES_PER_WORKER = 16  # GOV-102: a small tree is scanned in this process, no pool


def forbidden_segment(module):
    for seg in (module or "").split("."):
        if seg in FORBIDDEN:
            return seg
    return None


def absolute_hit(module):
    """forbidden name for an absolute module: the engine itself, or an engine-named segment anywhere in the path
    (adapter.frappe, vendor.frappe: service directories are import roots, lbl #523 item 16)."""
    return forbidden_segment(module or "")


def unsafe_names(tree):
    """Names whose constant value the scope tables cannot pin down: lambda parameters, names bound in a class
    body or by a match-case capture, and names declared global or nonlocal anywhere. Evaluating them is DYNAMIC (fail closed)."""
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Lambda):
            a = n.args
            out.update(x.arg for x in a.posonlyargs + a.args + a.kwonlyargs + [y for y in (a.vararg, a.kwarg) if y])
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            out.update(n.names)
        elif isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name:
            out.add(n.name)  # a case capture rebinds the name (#525 line-by-line)
        elif isinstance(n, ast.MatchMapping) and n.rest:
            out.add(n.rest)
        elif isinstance(n, ast.ClassDef):
            for st in n.body:
                for x in ast.walk(st):
                    if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store):
                        out.add(x.id)
                    if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        out.add(x.name)
    return out


def comments_by_line(data):
    out = {}
    try:
        for tok in tokenize.tokenize(io.BytesIO(data).readline):
            if tok.type == tokenize.COMMENT:
                out[tok.start[0]] = tok.string
    except (tokenize.TokenError, SyntaxError):
        pass
    return out


def classify(full):
    """The kind of an import API by its dotted name, or None."""
    if full in IMPORT_APIS:
        return "import"
    if full in EXEC_APIS:
        return "exec"
    if full in NAME_APIS:
        return "name"
    if full in LOADER_APIS or full.startswith(("runpy.", "importlib.machinery.", "importlib.abc.")):
        return "always"  # file or loader based: the target is never a module name we can read
    return None


def star_apis(module):
    return [f"{module}.{n}" for n in STAR_NAMES.get(module, [])]


class Env:
    """Flow-insensitive tables for one file: module aliases and names bound to import APIs."""

    def __init__(self, tree):
        self.mods = {"__builtins__": "builtins"}
        self.funcs = {}  # bare name -> dotted API (imports, star imports, aliases)
        self.attrs = {}  # attribute name -> dotted API (class or instance attribute aliases)
        self.modattrs = {}  # attribute name -> dotted module (self.il = importlib, C.u = importlib.util)
        self.bare = {n: "builtins." + n for n in ("__import__", "exec", "eval", "compile")}
        self.shadow = set()  # builtin names imported from elsewhere (re.compile) are not the builtin
        self.getattrs = {"getattr"}  # names bound to builtins.getattr
        self.setattrs = {"setattr"}  # names bound to builtins.setattr
        self.conflicts = set()  # names bound to two different modules or APIs: a call through one is never trusted
        self.unsettled = False  # the alias pass hit MAX_PASSES: hits_in refuses the whole file
        top_level = {id(n) for n in tree.body if isinstance(n, ast.ImportFrom)}  # direct statements only
        nodes = list(ast.walk(tree))
        for node in nodes:
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.asname is None:  # `import importlib.util` binds the top name only
                        top = a.name.split(".")[0]
                        if top in MODULES:
                            self._set(self.mods, top, top)
                    elif a.name in MODULES:
                        self._set(self.mods, a.asname, a.name)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                for a in node.names:
                    if a.name == "*":
                        for full in star_apis(node.module):
                            self._set(self.funcs, full.rsplit(".", 1)[1], full)
                        continue
                    full = f"{node.module}.{a.name}"
                    if full in MODULES:
                        self._set(self.mods, a.asname or a.name, full)
                    elif classify(full):
                        self._set(self.funcs, a.asname or a.name, full)
                    elif full == "builtins.getattr":
                        self.getattrs.add(a.asname or a.name)
                    elif full == "builtins.setattr":
                        self.setattrs.add(a.asname or a.name)
                    elif a.name == "compile" and (a.asname or a.name) == "compile" and node.module in ("re", "regex") \
                            and id(node) in top_level:
                        self.shadow.add(a.asname or a.name)  # the only shadow: re.compile, never exec, eval or __import__
        state = lambda: repr((self.mods, self.funcs, self.attrs, self.modattrs, sorted(self.getattrs),
                              sorted(self.setattrs), sorted(self.conflicts)))
        for _ in range(MAX_PASSES):  # aliases of aliases, until nothing changes (second-model read of #523)
            before = state()
            for node in nodes:
                self._assign(node)
            # a name bound to getattr or setattr and also to a module or API is a conflict
            self.conflicts |= (self.getattrs | self.setattrs) & (set(self.funcs) | set(self.mods))
            # so is a name bound to a module in one table and to a callable API in another: _set only compares
            # values within one table (Sam #523 fix-check at ca19f698, items 7 and 14); copies inherit it in _bind
            self.conflicts |= (set(self.mods) | set(self.modattrs)) & (set(self.funcs) | set(self.attrs)
                                                                        | set(self.bare))
            # a builtin name (__import__, exec, eval, compile) rebound to another API anywhere, also by an attribute
            # write on any object or in a function that is never called, is conflicted (Fable read of #523, item 6)
            self.conflicts |= {k for k, v in self.bare.items()
                               if self.funcs.get(k, v) != v or self.attrs.get(k, v) != v}
            if before == state():
                break
        else:  # never settled: aliases the pass never reached are untracked, so the whole file is unresolved
            self.unsettled = True  # (Sam #523 fix-check at ca19f698, new Medium)
        # a shadow only holds when nothing else binds or deletes the name (del compile, def compile, x import compile)
        for name in list(self.shadow):
            binds = [n for n in nodes if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del))]
            binds += [n for n in nodes if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name]
            binds += [a for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names
                      if (a.asname or a.name) == name]
            if len(binds) != 1:  # the one binding is the re/regex import itself
                self.shadow.discard(name)
        for name in self.shadow:
            self.bare.pop(name, None)

    def _set(self, table, key, value):
        """Record a binding. A name ever bound to two different modules or APIs is a conflict, not last-wins: a
        call through it fails closed and no marker exempts it (lbl #523 items 7 and 14)."""
        if table.get(key, value) != value:
            self.conflicts.add(key)
        table[key] = value

    def touches_conflict(self, node):
        return any(isinstance(x, ast.Name) and x.id in self.conflicts
                   or isinstance(x, ast.Attribute) and x.attr in self.conflicts
                   or self.lookup_name(x) in self.conflicts for x in ast.walk(node))

    def _bind(self, target, value):
        if isinstance(target, (ast.Tuple, ast.List)) and isinstance(value, (ast.Tuple, ast.List)) \
                and len(target.elts) == len(value.elts):
            for t, v in zip(target.elts, value.elts):
                self._bind(t, v)
            return
        if isinstance(target, ast.Name):
            key, table = target.id, self.funcs
        elif isinstance(target, ast.Attribute):
            key, table = target.attr, self.attrs  # class or instance attribute alias, matched by attribute name
        else:
            return
        if self.touches_conflict(value):  # a copy of a conflicted name is itself conflicted (Sam #523 items 7, 14)
            self.conflicts.add(key)
        if table is self.funcs and self.is_getattr(value):
            self.getattrs.add(key)
            return
        if table is self.funcs and self.is_setattr(value):
            self.setattrs.add(key)
            return
        mod = self.module_of(value)
        if mod:
            if table is self.funcs:
                self._set(self.mods, key, mod)
                self._set(self.modattrs, key, mod)  # a class-body name is also reached as C.name or self.name
            else:
                self._set(self.modattrs, key, mod)
            return
        full = self.api_of(value)
        if full:
            self._set(table, key, full)
            if table is self.funcs:
                self._set(self.attrs, key, full)  # a class-body name is also reached as C.name or self.name
            else:
                self._set(self.funcs, key, full)

    def _assign(self, node):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                self._bind(t, node.value)
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            self._bind(node.target, node.value)
        elif isinstance(node, ast.NamedExpr):
            self._bind(node.target, node.value)
        elif isinstance(node, ast.Call):
            write = self.setattr_write(node)
            if write and isinstance(self.const(write[1]), str):
                # setattr(c, "load", api) binds like c.load = api (read back by Sam #523 item 8 lookups)
                self._bind(ast.Attribute(value=write[0], attr=self.const(write[1]), ctx=ast.Store()), write[2])

    def tracked_store(self, node):
        """True for a setattr-family call that stores an import API or module under a name that is not a literal
        string (setattr(C, n, importlib.import_module)): the attribute it creates cannot be matched later (Fable read
        of #523, item 7)."""
        if not isinstance(node, ast.Call):
            return False
        write = self.setattr_write(node)
        if write:
            return not isinstance(self.const(write[1]), str) and bool(self.api_of(write[2]) or self.module_of(write[2]))
        # starred or keyword arguments hide the name and the value: any tracked API or module among them is dynamic
        if self.is_setattr(node.func) or isinstance(node.func, ast.Attribute) and node.func.attr == "__setattr__":
            return any(self.api_of(x) or self.module_of(x)
                       for arg in [*node.args, *(k.value for k in node.keywords)] for x in ast.walk(arg))
        return False

    def is_setattr(self, node):
        if isinstance(node, ast.Name):
            return node.id in self.setattrs
        return isinstance(node, ast.Attribute) and node.attr == "setattr" and self.module_of(node.value) == "builtins"

    def setattr_write(self, node):
        """(object, name node, value) for setattr(o, n, v) or an alias, builtins.setattr, o.__setattr__(n, v) and
        object.__setattr__(o, n, v); else None."""
        if node.keywords or any(isinstance(a, ast.Starred) for a in node.args):
            return None
        if self.is_setattr(node.func) and len(node.args) == 3:
            return tuple(node.args)
        if isinstance(node.func, ast.Attribute) and node.func.attr == "__setattr__":
            if len(node.args) == 2:
                return node.func.value, node.args[0], node.args[1]
            if len(node.args) == 3:
                return tuple(node.args)
        return None

    def module_of(self, node):
        """Dotted module name when node is a Name or attribute chain naming a tracked module."""
        if isinstance(node, ast.Name):
            return self.mods.get(node.id)
        if isinstance(node, ast.Attribute):
            base = self.module_of(node.value)
            if base and f"{base}.{node.attr}" in MODULES:
                return f"{base}.{node.attr}"
            return self.modattrs.get(node.attr)  # a module held on an attribute, matched by attribute name
        reach = self.named_reach(node) if isinstance(node, ast.Call) else None
        if reach is None and isinstance(node, ast.Subscript) and self.module_dict(node.value):
            reach = (self.module_dict(node.value), node.slice)
        if reach:  # getattr(importlib, "util"), vars(importlib)["util"]
            name = self.const(reach[1])
            if isinstance(name, str) and f"{reach[0]}.{name}" in MODULES:
                return f"{reach[0]}.{name}"
        name = self.lookup_name(node)  # getattr(c, "il") after c.il = importlib (Sam #523 item 8)
        return self.modattrs.get(name) if name else None

    def is_getattr(self, node):
        """True for builtins.getattr reached as getattr, builtins.getattr or an alias of either."""
        if isinstance(node, ast.Name):
            return node.id in self.getattrs
        return isinstance(node, ast.Attribute) and node.attr == "getattr" and self.module_of(node.value) == "builtins"

    def api_of(self, node):
        """Dotted API name for an expression that is an import API (not called), or None."""
        if isinstance(node, ast.NamedExpr):
            return self.api_of(node.value)
        if isinstance(node, ast.Name):
            return self.funcs.get(node.id) or self.bare.get(node.id)
        if isinstance(node, ast.Attribute):
            if node.attr == "find_spec":  # PathFinder.find_spec, pf.find_spec (pf = PathFinder), FileFinder(p).find_spec
                cls = self.api_of(node.value.func if isinstance(node.value, ast.Call) else node.value)
                if cls and f"{cls}.find_spec" in FINDER_SPECS:
                    return f"{cls}.find_spec"
            base = self.module_of(node.value)
            if base:
                full = f"{base}.{node.attr}"
                if classify(full):
                    return full
            return self.attrs.get(node.attr)  # also importlib.im = importlib.import_module; importlib.im(...)
        reach = self.named_reach(node)
        if reach:
            base, name_node = reach
            name = self.const(name_node)
            if isinstance(name, str) and classify(f"{base}.{name}"):
                return f"{base}.{name}"
        if isinstance(node, ast.Subscript) and self.module_dict(node.value):
            base = self.module_dict(node.value)
            name = self.const(node.slice)
            if isinstance(name, str) and classify(f"{base}.{name}"):
                return f"{base}.{name}"
        # a rebound attribute read by a constant lookup on any object: getattr(c, "load"), vars(m)["im"],
        # m.__dict__.get("im") (Sam #523 item 8); matched by attribute name like a plain attribute read
        name = self.lookup_name(node)
        return self.attrs.get(name) if name else None

    def namespace(self, node):
        """True for an object's namespace dict: __builtins__, x.__dict__ or vars(x), whatever x is."""
        return self.module_dict(node) is not None or isinstance(node, ast.Attribute) and node.attr == "__dict__" \
            or isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "vars" \
            and len(node.args) == 1 and not node.keywords

    def lookup_target(self, node):
        """Name node of a by-name attribute lookup on any object: getattr(x, n[, d]), x.__getattribute__(n),
        vars(x)[n], x.__dict__[n], x.__dict__.get(n[, d]) or .__getitem__(n); else None."""
        if isinstance(node, ast.Subscript):
            return node.slice if self.namespace(node.value) else None
        if not isinstance(node, ast.Call) or node.keywords or any(isinstance(a, ast.Starred) for a in node.args):
            return None
        if self.is_getattr(node.func) and len(node.args) in (2, 3):
            return node.args[1]
        if isinstance(node.func, ast.Attribute) and node.func.attr == "__getattribute__" and len(node.args) == 1:
            return node.args[0]
        if isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "__getitem__", "pop", "setdefault") \
                and len(node.args) in (1, 2) and self.namespace(node.func.value):
            return node.args[0]
        return None

    def lookup_name(self, node):
        """The constant attribute name a by-name lookup reads, or None."""
        target = self.lookup_target(node)
        name = self.const(target) if target is not None else None
        return name if isinstance(name, str) else None

    def module_dict(self, node):
        """Module name when node is the namespace dict of a tracked module: __builtins__, m.__dict__, vars(m)."""
        if isinstance(node, ast.Name) and node.id == "__builtins__":
            return "builtins"
        if isinstance(node, ast.Attribute) and node.attr == "__dict__":
            return self.module_of(node.value)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "vars" \
                and len(node.args) == 1:
            return self.module_of(node.args[0])
        return None

    def named_reach(self, node):
        """(module, name node) for getattr(<module>, name[, default]) or <module dict>.get(name[, default])."""
        if not isinstance(node, ast.Call) or node.keywords or any(isinstance(a, ast.Starred) for a in node.args):
            return None
        if self.is_getattr(node.func) and len(node.args) in (2, 3) and self.module_of(node.args[0]):
            return self.module_of(node.args[0]), node.args[1]
        if isinstance(node.func, ast.Attribute) and node.func.attr == "__getattribute__" and len(node.args) == 1 \
                and self.module_of(node.func.value):
            return self.module_of(node.func.value), node.args[0]
        if isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "__getitem__") \
                and len(node.args) in (1, 2) and self.module_dict(node.func.value):
            return self.module_dict(node.func.value), node.args[0]
        return None

    def unresolved(self, node):
        """True when node reaches into a tracked module with a name we cannot read (getattr(importlib, n))."""
        if isinstance(node, ast.Call) and self.is_getattr(node.func) \
                and node.args and self.module_of(node.args[0]):
            if len(node.args) < 2 or not isinstance(self.const(node.args[1]), str) \
                    or any(isinstance(a, ast.Starred) for a in node.args):
                return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and (node.func.attr in ("get", "__getitem__") and self.module_dict(node.func.value)
                     or node.func.attr == "__getattribute__" and self.module_of(node.func.value)):
            if not node.args or isinstance(node.args[0], ast.Starred) or node.keywords \
                    or not isinstance(self.const(node.args[0]), str):
                return True
        if isinstance(node, ast.Subscript) and self.module_dict(node.value):
            return not isinstance(self.const(node.slice), str)
        if (self.attrs or self.modattrs) and self.lookup_target(node) is not None and self.lookup_name(node) is None:
            return True  # a non-constant lookup in a file that stores import APIs or modules on attributes
        return False

    def const(self, node):
        v = evaluate(node, [{}])
        return None if v is DYNAMIC else v


def scope_vars(scope):
    """name -> list of assigned value nodes (None for non-constant bindings) in one scope, not nested ones."""
    table = {}

    def add(name, value):
        table.setdefault(name, []).append(value)

    if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
        a = scope.args
        for arg in a.posonlyargs + a.args + a.kwonlyargs + [x for x in (a.vararg, a.kwarg) if x]:
            add(arg.arg, None)
    stack = list(scope.body)
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            add(n.name, None)
            continue
        if isinstance(n, ast.Lambda):  # a walrus target inside a lambda is not a constant either
            for x in ast.walk(n):
                if isinstance(x, ast.NamedExpr) and isinstance(x.target, ast.Name):
                    add(x.target.id, None)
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
        elif isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name:  # match captures bind names too
            add(n.name, None)
        elif isinstance(n, ast.MatchMapping) and n.rest:
            add(n.rest, None)
        stack.extend(ast.iter_child_nodes(n))
    return table


def evaluate(node, scopes, depth=0, raw=False):
    """A constant string for node, or DYNAMIC. scopes is the innermost-first list of variable tables. With raw, a
    bytes constant is returned as bytes (exec, eval and compile accept bytes source), so the caller lets the Python
    parser decode it and honour its coding declaration (Sam #523 review 4 Low 2); bytes and str never mix."""
    if depth > 20:
        return DYNAMIC
    if isinstance(node, ast.Constant):
        if raw and isinstance(node.value, bytes):
            return node.value
        return node.value if isinstance(node.value, str) else DYNAMIC
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = evaluate(node.left, scopes, depth + 1, raw), evaluate(node.right, scopes, depth + 1, raw)
        if DYNAMIC in (left, right) or type(left) is not type(right):
            return DYNAMIC
        return left + right
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.FormattedValue):
                if v.conversion != -1 or v.format_spec is not None:
                    return DYNAMIC
                v = v.value
            val = evaluate(v, scopes, depth + 1, raw)
            if not isinstance(val, str):  # DYNAMIC, or bytes that an f-string would format as their repr
                return DYNAMIC
            parts.append(val)
        return "".join(parts)
    if isinstance(node, ast.Name):
        for i, table in enumerate(scopes):
            if "*" in table:
                return DYNAMIC
            if node.id in table:
                values = table[node.id]
                if len(values) != 1 or values[0] is None:
                    return DYNAMIC
                return evaluate(values[0], scopes[i:], depth + 1, raw)
    return DYNAMIC


def check_name_target(name):
    if name.startswith("."):
        seg = forbidden_segment(name)
        return ("forbidden", seg) if seg else None
    hit = absolute_hit(name.split(":")[0])
    return ("forbidden", hit) if hit else None


def path_hit(path):
    """forbidden engine name for a file path with an engine segment (after normalisation, any letter case; frappe.py
    is the engine's file too), else None."""
    for seg in posixpath.normpath(path.replace("\\", "/")).split("/"):
        if seg.lower().split(".")[0] in FORBIDDEN:
            return seg.lower().split(".")[0]
    return None


def unpacked(node):
    """True when a call passes starred positional or **keyword arguments (its target cannot be read)."""
    return any(isinstance(a, ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords)


def check_call(node, api, kind, scopes, depth=0, targets=None, pkg=()):
    """Return ('forbidden', name) | ('dynamic', None) | None for one resolved import-API call."""
    if unpacked(node):
        return ("dynamic", None)
    kw = {k.arg: k.value for k in node.keywords}
    if kind == "always":
        if api in LOADER_APIS:  # a literal engine name or path is forbidden, marker or not (lbl #523 A)
            target = node.args[0] if node.args else kw.get("name")
            name = evaluate(target, scopes) if target is not None else DYNAMIC
            if name is not DYNAMIC and check_name_target(name):
                return check_name_target(name)
            loc = node.args[1] if len(node.args) > 1 else kw.get("location")
            values = [evaluate(loc, scopes, raw=True)] if loc is not None else []
            # any string constant anywhere in the arguments: Path('/srv/frappe/x.py'), os.path.join('/srv', 'frappe'),
            # submodule_search_locations=['/srv/frappe']
            values += [evaluate(c, scopes, raw=True) for arg in node.args + [k.value for k in node.keywords]
                       for c in ast.walk(arg) if isinstance(c, ast.Constant)]
            for path in values:
                if isinstance(path, bytes):  # a bytes path names the same file as its file-system decoding
                    path = path.decode("utf-8", "surrogateescape")
                seg = path_hit(path) if isinstance(path, str) else None
                if seg:
                    return ("forbidden", seg)
        return ("dynamic", None)
    if kind == "exec":
        src = node.args[0] if node.args else kw.get("source")
        text = evaluate(src, scopes, raw=True) if src is not None else DYNAMIC
        if api == "builtins.compile" and text is DYNAMIC:
            return None  # compile alone runs nothing; exec, eval and loaders of its result are flagged themselves
        if text is DYNAMIC or depth > 3:
            return ("dynamic", None)
        try:
            sub = ast.parse(text)
        except (SyntaxError, ValueError):
            return ("dynamic", None)
        inner = hits_in(sub, depth=depth + 1, pkg=pkg)
        if targets is not None and api != "builtins.compile":
            # exec and eval run the source in the caller's package: report every nested target at the call's own
            # line; compile alone runs nothing, and exec or eval of its result is flagged dynamic (#525 fix-check)
            nested = []
            targets.extend((node.lineno, n) for _l, n in module_names(sub, pkg))
            hits_in(sub, depth=depth + 1, targets=nested, pkg=pkg)
            targets.extend((node.lineno, n) for _l, n in nested)
        for h in inner:
            if h[3] == "forbidden":
                return ("forbidden", h[4])
            if h[3] == "unresolved":  # the inner source's aliases never settled: never clean
                return ("dynamic", None)
        # the inner source is scanned without the outer file's aliases, so exec and eval always fail closed
        # (#523 item 12); a constant compile source with no engine import is harmless
        return None if api == "builtins.compile" else ("dynamic", None)
    first = {"runpy.run_module": "mod_name", "pkgutil.resolve_name": "name", "pkgutil.get_loader": "module_or_name",
             "pkgutil.find_loader": "fullname", "importlib.util.find_spec": "name", "pkgutil.get_data": "package",
             **{f: "fullname" for f in FINDER_SPECS},
             "pkgutil.walk_packages": "path", "pkgutil.iter_importers": "fullname",
             "importlib.util.resolve_name": "name"}.get(api, "name")
    target = node.args[0] if node.args else kw.get(first, kw.get("name"))
    pkg_val = None
    if api in ("importlib.import_module", "importlib.util.resolve_name", "importlib.util.find_spec"):
        # package= is judged before a dynamic name returns: a literal engine package is forbidden either way
        pkg_node = node.args[1] if len(node.args) > 1 else kw.get("package")
        pkg_val = evaluate(pkg_node, scopes) if pkg_node is not None else None
        if isinstance(pkg_val, str) and absolute_hit(pkg_val):
            # find_spec uses package only for a relative name (#525 review): an unused package argument next to a
            # readable absolute name is harmless, so only a relative, unreadable or missing name is judged by it
            absolute_name = None
            if api == "importlib.util.find_spec" and target is not None:
                absolute_name = evaluate(target, scopes)
            if not (isinstance(absolute_name, str) and not absolute_name.startswith(".")):
                return ("forbidden", absolute_hit(pkg_val))
    if target is None:
        return ("dynamic", None)
    name = evaluate(target, scopes)
    if name is DYNAMIC:
        return ("dynamic", None)
    if ":" in name:  # pkgutil.resolve_name("pkg.mod:attr"): the module is the part before the colon
        mod, _, attr = name.partition(":")
        if targets is not None and attr:
            targets.append((node.lineno, f"{mod.lstrip('.')}.{attr.split('.')[0]}"))
        name = mod
    if targets is not None:
        targets.append((node.lineno, name.lstrip(".")))
        if api.endswith("__import__"):  # __import__("pkg", fromlist=["module"]) reaches pkg.module
            fl = node.args[3] if len(node.args) > 3 else kw.get("fromlist")
            base = name.lstrip(".")
            if isinstance(fl, (ast.List, ast.Tuple)):
                for item in fl.elts:
                    sub = evaluate(item, scopes)
                    if isinstance(sub, str):
                        targets.append((node.lineno, f"{base}.{sub}"))
                    else:  # an element that cannot be read: fail closed like a variable fromlist
                        targets.append((node.lineno, f"{base}.*"))
            elif fl is not None and not (isinstance(fl, ast.Constant) and not fl.value):
                targets.append((node.lineno, f"{base}.*"))  # variable fromlist: any submodule may be named
    if api.endswith("__import__"):  # a level resolves the name against globals' __package__, which is not read
        lvl = node.args[4] if len(node.args) > 4 else kw.get("level")
        if lvl is not None and not (isinstance(lvl, ast.Constant) and lvl.value == 0):
            return check_name_target(name) or ("dynamic", None)
    if api.endswith("__import__"):  # a constant fromlist naming a vendored copy: __import__('services', fromlist=['frappe'])
        fl = node.args[3] if len(node.args) > 3 else kw.get("fromlist")
        for item in fl.elts if isinstance(fl, (ast.List, ast.Tuple)) else []:
            sub = evaluate(item, scopes)
            hit = absolute_hit(f"{name}.{sub}") if isinstance(sub, str) else None
            if hit:
                return ("forbidden", hit)
    if pkg_val is DYNAMIC and name.startswith("."):
        return ("dynamic", None)
    if isinstance(pkg_val, str) and targets is not None and name.startswith("."):
        targets.append((node.lineno, pkg_val + "." + name.lstrip(".")))
    return check_name_target(name)


def hits_in(tree, comments=None, depth=0, targets=None, pkg=(), rel=None):
    """Hits as (line, end_line, col, kind, name, api); targets collects evaluated literal import targets."""
    comments = comments or {}
    env = Env(tree)
    if env.unsettled:  # tables are incomplete, so no call in this file can be judged (fail closed)
        return [(1, 1, 0, "unresolved", None, "unresolved")]  # the 6-field hit shape
    unsafe = unsafe_names(tree)

    star = any(isinstance(x, ast.ImportFrom) and any(a.name == "*" for a in x.names) for x in ast.walk(tree))

    def scope_table(scope):
        table = scope_vars(scope)
        if star and scope is tree:  # a module-level star import can rebind any module name; a function's own binding wins
            table = {k: [None] for k in table}
        for name in unsafe:
            table.setdefault(name, []).append(None)  # never a single constant
        return table

    module_vars = scope_table(tree)
    if any(isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names) for n in ast.walk(tree)):
        module_vars["*"] = [None]  # a star import may rebind any module-level name: none is constant
    site = MARKER_SITES.get(rel)
    found = []
    dict_ok = set()  # namespace-dict nodes read with a constant name, or reached through an attribute
    call_funcs = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Subscript) and env.module_dict(n.value):
            dict_ok.add(id(n.value))
        elif isinstance(n, ast.Attribute):
            if env.module_dict(n.value) and n.attr in DICT_METHODS:
                # only a called .get or .__getitem__ is judged (named_reach, unresolved); .copy(), .pop() and the
                # rest, or .get passed on uncalled, leave the namespace dict unchecked (#523 advisor)
                if n.attr in ("get", "__getitem__") and id(n) in call_funcs:
                    dict_ok.add(id(n.value))
            else:
                dict_ok.add(id(n.value))  # m.__dict__, __builtins__.x: the attribute itself is judged
        elif isinstance(n, ast.Call) and n.args and env.module_of(n.args[0]) and env.is_getattr(n.func):
            dict_ok.add(id(n.args[0]))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "vars":
            for a in n.args:
                dict_ok.add(id(a))

    def marked(node, marker):
        """The marker sits in one comment token on the call's lines and that same token carries a reason of at least
        MIN_REASON characters (Sam #523 Low; a second comment never supplies the reason, lbl #523 D)."""
        end = getattr(node, "end_lineno", node.lineno) or node.lineno
        for n in range(node.lineno, end + 1):
            text = comments.get(n, "")
            if marker in text:
                return len(text.split(marker, 1)[1].strip()) >= MIN_REASON
        return False

    def plain_import(node):
        """No package, globals, fromlist or non-zero level: those change what a validated name imports (lbl #523 B).
        __import__'s locals (position 2) is ignored by Python; level may be a literal 0."""
        zero = lambda v: isinstance(v, ast.Constant) and v.value == 0 and type(v.value) is int
        for i, a in enumerate(node.args[1:], 1):
            if not (i == 2 or i == 4 and zero(a)):
                return False
        return all(k.arg in ("name", "locals") or k.arg == "level" and zero(k.value) for k in node.keywords)

    def report(node, kind, name, api=None, guarded=False):
        end = getattr(node, "end_lineno", node.lineno) or node.lineno
        exempt = False
        if api is not None and not unpacked(node):  # only a resolved, plain-argument call can carry a marker
            if site == MARKER and marked(node, MARKER):
                exempt = classify(api) == "import" and guarded and plain_import(node)
            elif site == OWNED_MARKER and marked(node, OWNED_MARKER):
                exempt = api in LOADER_APIS or api == "builtins.eval"
        if kind == "forbidden" or not exempt:
            found.append((node.lineno, end, node.col_offset, kind, name, api or "unresolved"))

    def add_static(node, name, api):
        found.append((node.lineno, getattr(node, "end_lineno", node.lineno) or node.lineno, node.col_offset,
                      "forbidden", name, api))

    def is_guard_call(n):
        return isinstance(n, ast.Call) and (getattr(n.func, "id", None) == GUARD
                                            or getattr(n.func, "attr", None) == GUARD)

    def guard_binding(fn):
        """(module name, line after which it is guarded) when the function body, in straight-line order, binds the
        module name from the guard's return value (`module, name = refuse_engine_module(spec)`, or a single name),
        and the name is stored nowhere else in the function; else None. The guard may sit in a top-level try whose
        handlers all end in raise. Anything else (a branch, loop, nested def, a rebound name, a mention of f_locals,
        _getframe, currentframe or locals, which can rebind the name through the frame) gives None."""
        if any(isinstance(x, ast.Name) and x.id in FRAME_NAMES or isinstance(x, ast.Attribute) and x.attr in FRAME_NAMES
               or isinstance(x, ast.Constant) and x.value in FRAME_NAMES for x in ast.walk(fn)):
            return None
        for st in fn.body:
            if isinstance(st, ast.Try) and not st.orelse and not st.finalbody and st.handlers \
                    and all(h.body and isinstance(h.body[-1], ast.Raise) for h in st.handlers):
                cands = st.body
            else:
                cands = [st]
            for c in cands:
                if isinstance(c, ast.Assign) and len(c.targets) == 1 and is_guard_call(c.value):
                    tgt = c.targets[0]
                    first = tgt.elts[0] if isinstance(tgt, ast.Tuple) and tgt.elts else tgt
                    if not isinstance(first, ast.Name) or any(
                            not isinstance(e, ast.Name) for e in (tgt.elts if isinstance(tgt, ast.Tuple) else [tgt])):
                        continue
                    stores = [x for x in ast.walk(fn) if isinstance(x, ast.Name) and x.id == first.id
                              and isinstance(x.ctx, (ast.Store, ast.Del))]
                    # names bound through a string field, not an ast.Name: match captures, star and mapping-rest
                    # patterns and `except ... as name` (independent re-check of #523)
                    stores += [x for x in ast.walk(fn) if (isinstance(x, (ast.MatchAs, ast.MatchStar))
                                                           and x.name == first.id)
                               or (isinstance(x, ast.MatchMapping) and x.rest == first.id)
                               or (isinstance(x, ast.ExceptHandler) and x.name == first.id)]
                    others = [x for x in ast.walk(fn) if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef,
                                                                       ast.ClassDef)) and x is not fn
                              and x.name == first.id] + [
                        a for a in ast.walk(fn) if isinstance(a, ast.arg) and a.arg == first.id]
                    imports = [x for x in ast.walk(fn) if isinstance(x, (ast.Import, ast.ImportFrom))
                               and any((al.asname or al.name).split(".")[0] == first.id for al in x.names)]
                    shared = any(isinstance(x, (ast.Global, ast.Nonlocal)) and first.id in x.names
                                 for x in ast.walk(fn))
                    if len(stores) == 1 and not others and not imports and not shared:
                        return first.id, c.end_lineno
        return None

    def is_guarded(call, guard):
        """The import call comes after the guard and names the module bound from its return value."""
        if not guard:
            return False
        arg = call.args[0] if call.args else next((k.value for k in call.keywords if k.arg == "name"), None)
        return isinstance(arg, ast.Name) and arg.id == guard[0] and call.lineno > guard[1]

    def visit(node, scopes, guarded=None):
        if isinstance(node, ast.Import):
            for alias in node.names:  # one hit per alias, so stacked aliases never merge
                if absolute_hit(alias.name):
                    add_static(node, absolute_hit(alias.name), f"import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            dots = "." * node.level
            for alias in node.names:
                if node.level == 0:
                    seg = absolute_hit(node.module) or (alias.name if alias.name in FORBIDDEN else None)
                else:  # a vendored copy named like the engine inside our own tree
                    seg = forbidden_segment(node.module) or (alias.name if alias.name in FORBIDDEN else None)
                if seg:
                    add_static(node, seg, f"from {dots}{node.module or ''} import {alias.name}")
        elif isinstance(node, ast.Call):
            if env.touches_conflict(node.func):
                report(node, "dynamic", None)  # a name bound to two different APIs or modules; never exempt
            full = env.api_of(node.func)
            if full is None and isinstance(node.func, ast.Name) and node.func.id in env.shadow \
                    and (len(node.args) >= 3 or any(k.arg in ("mode", "filename") for k in node.keywords)):
                full = "builtins.compile"  # re.compile never takes 3 arguments or mode=; the builtin does (lbl #523 E)
            if full:
                result = check_call(node, full, classify(full), scopes, depth, targets, pkg)
                if result:
                    report(node, *result, api=full, guarded=is_guarded(node, guarded))
        if env.tracked_store(node):
            report(node, "dynamic", None)  # an API or module stored under a name this check cannot read
        if env.unresolved(node) or (env.module_dict(node) and id(node) not in dict_ok):
            report(node, "dynamic", None)  # any other use of a module namespace dict (d = builtins.__dict__)
        inner = scopes
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            inner = [scope_table(node)] + scopes
            guarded = guard_binding(node)
        for child in ast.iter_child_nodes(node):
            visit(child, inner, guarded)

    visit(tree, [module_vars])
    return found


def scan_paths(root, problems):
    """Python files and every symlink under the scanned trees. Symlinks (files or directories, any suffix) and
    unreadable directories are reported in problems; a symlinked tree root is refused (QA-033 review, 7 and 10)."""
    out = []
    for d in SCANNED:
        base = root / d
        if base.is_symlink():
            problems.append(f"{d}: scanned tree root is a symlink; fail closed (ADR-0080, QA-033)")
            continue
        if not base.is_dir():
            continue

        def fail(err, d=d):
            raise err

        try:
            for cur, dirs, files in os.walk(base, followlinks=False, onerror=fail):
                for name in dirs + files:
                    p = Path(cur) / name
                    if p.is_symlink():
                        out.append(p)
                    elif name in files and p.suffix.lower() in SUFFIXES:
                        out.append(p)
        except OSError as e:
            problems.append(f"{d}: cannot read directory ({e.__class__.__name__}: {e.filename}); fail closed "
                            "(ADR-0080, QA-033)")
    return sorted(out)


def exempt_modules():
    """Dotted module path of each EXEMPT file (infra/a/b.py -> infra.a.b)."""
    return {rel: rel[:-3].replace("/", ".") for rel in EXEMPT}


def module_names(tree, pkg):  # -> [(line, name)]
    """Candidate module names for each static import: absolute, relative (resolved against the package parts pkg
    of the file) and 'parent.*' for a star import."""
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend((node.lineno, a.name) for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                keep = len(pkg) - (node.level - 1)
                base = list(pkg[:max(keep, 0)]) if keep > 0 else []
                mod = ".".join(base + ([node.module] if node.module else []))
            else:
                mod = node.module or ""
            if not mod:
                names.extend((node.lineno, a.name) for a in node.names)  # from . import x, unknown package
            for a in node.names:
                names.append((node.lineno, f"{mod}.*" if a.name == "*" else f"{mod}.{a.name}" if mod else a.name))
            if mod:
                names.append((node.lineno, mod))
    return names


def matches_exempt(cand, mod):
    """cand reaches EXEMPT module mod by its full path or by any dotted suffix of it that keeps the file stem
    (a bare stem after sys.path.insert, isolation.raw_engine_wsgi), or is a star import of its parent package."""
    parts = mod.split(".")
    if cand.endswith(".*") or cand == "*":
        parent = cand[:-2] if cand != "*" else ""
        pp = ".".join(parts[:-1])
        return bool(parent) and (pp == parent or pp.endswith("." + parent))
    for k in range(len(parts)):
        suffix = ".".join(parts[k:])
        if f".{suffix}." in f".{cand}.":  # at dotted boundaries; a resolved relative path carries a prefix
            return True
    return False


def exempt_import(tree, rel):
    """Sorted (line, module) hits for code that reaches an EXEMPT file: any static import (also relative and star),
    any evaluated literal import target (import_module, __import__, run_module, ...) and imports inside a constant
    exec source. Product code must not re-export the engine (QA-033 review, item 8; sys.modules stays a gap)."""
    mods = exempt_modules()
    pkg = tuple(rel.split("/")[:-1])
    found = []
    seen = []
    hits_in(tree, targets=seen, pkg=pkg)  # call targets, with nested exec sources
    for line, cand in module_names(tree, pkg) + seen:
        for m in mods.values():
            if matches_exempt(cand, m) and (line, m) not in found:
                found.append((line, m))
    return sorted(found)


def scan_file(root, rel):
    """Check one scanned file; return its problem lines in the order main() prints them. Every file is judged on its
    own (the only shared data are the constants above), so a worker process can run this for any file."""
    problems = []
    path = Path(root) / rel
    if path.is_symlink():
        problems.append(f"{rel}: symlink refused; fail closed (ADR-0080, QA-033)")
        return problems
    try:
        if not stat.S_ISREG(path.lstat().st_mode):  # a FIFO or device would block or lie
            problems.append(f"{rel}: not a regular file; fail closed (ADR-0080, QA-033)")
            return problems
        data = path.read_bytes()
        tree = ast.parse(data, filename=str(path))
        hits = hits_in(tree, comments_by_line(data), rel=rel)
        exempt_hits = [] if rel in EXEMPT else exempt_import(tree, rel)
    except (RecursionError, MemoryError):
        problems.append(f"{rel}: too deeply nested to check; fail closed (ADR-0080, QA-033)")
        return problems
    except OSError as e:
        problems.append(f"{rel}: cannot read file ({e.__class__.__name__}); fail closed (ADR-0080, QA-033)")
        return problems
    except (SyntaxError, UnicodeDecodeError, ValueError) as e:
        line = (getattr(e, "lineno", None) or 1) if isinstance(e, SyntaxError) else 1
        problems.append(f"{rel}:{line}: cannot parse ({e.__class__.__name__}); fail closed (ADR-0080)")
        return problems
    encoding = tokenize.detect_encoding(io.BytesIO(data).readline)[0]  # the cookie ast honours (#525)
    lines = re.split(r"\r\n|\r|\n", data.decode(encoding, errors="replace"))  # the lines ast counts
    pins = Counter(tuple(p) for p in EXEMPT[rel][0]) if rel in EXEMPT else Counter()
    for line, mod in exempt_hits:  # exempt files run in the bench and are not checked
        problems.append(f"{rel}:{line}: imports exempt engine-bench file {mod}; product code must not "
                        "re-export the engine (ADR-0080)")
    for line, end, _col, kind, name, api in sorted(hits):
        text = " ".join(x.strip() for x in lines[line - 1:end])
        ident = (kind, name, api, text)
        if kind != "unresolved" and pins[ident] > 0:  # an unsettled file is never pinned clean
            pins[ident] -= 1
            continue
        if kind == "forbidden":
            problems.append(f"{rel}:{line}: forbidden engine import {name} (ADR-0080)")
        elif kind == "unresolved":
            problems.append(f"{rel}:{line}: alias resolution did not settle within {MAX_PASSES} passes; the "
                            "whole file is unresolved, fail closed (ADR-0080); simplify its aliases")
        else:
            problems.append(f"{rel}:{line}: dynamic import target cannot be checked (ADR-0080); add "
                            "'# engine-import-check: validated-loader <reason>' (a function that calls refuse_engine_module) or "
                            "'# engine-import-check: repo-owned-loader <reason>' (file-path loader, repo-owned input); "
                            "a marker counts only in a file listed in MARKER_SITES; no marker exempts a name bound to two "
                            "import APIs or modules, or an API stored under a computed name: rename or simplify it")
    for ident, count in sorted(pins.items(), key=str):
        if count > 0:
            problems.append(f"{rel}: stale exemption (pinned {ident[0]} {ident[2]!r} not found, {count}x); "
                            "update EXEMPT (QA-033)")
    return problems


def _scan_file_args(args):
    return scan_file(*args)


def worker_count(jobs, files):
    """How many processes to use: --jobs when given, else the usable cores up to MAX_WORKERS (measured, GOV-102);
    never more than one per MIN_FILES_PER_WORKER files, and 1 (no pool at all) on a small tree or without fork."""
    if jobs is None:
        try:
            jobs = len(os.sched_getaffinity(0))
        except AttributeError:
            jobs = os.cpu_count() or 1
        jobs = min(jobs, MAX_WORKERS)
    if "fork" not in multiprocessing.get_all_start_methods():
        return 1  # a spawned worker could not find this module when it was loaded by path; stay serial
    return max(1, min(jobs, files // MIN_FILES_PER_WORKER))


def scan_files(root, rels, jobs=None):
    """problems for every file in rels, concatenated in rels order whatever the number of workers. A worker that
    raises or dies raises here (BrokenProcessPool or the worker's own exception): main() turns it into a failure."""
    workers = worker_count(jobs, len(rels))
    if workers == 1:
        return [scan_file(root, rel) for rel in rels]
    # A forked worker finds _scan_file_args by this module's name in sys.modules. A module loaded by path
    # (spec_from_file_location, as the tests do) is not registered there, so register a stand-in that holds the
    # same functions for the pool's life.
    standin = None if __name__ in sys.modules else types.ModuleType(__name__)
    if standin is not None:
        standin.__dict__.update(globals())
        sys.modules[__name__] = standin
    try:
        with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("fork")) as pool:
            return list(pool.map(_scan_file_args, [(root, rel) for rel in rels],
                                 chunksize=max(1, len(rels) // (workers * 8))))
    finally:
        if standin is not None and sys.modules.get(__name__) is standin:
            del sys.modules[__name__]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--jobs", type=int, default=None, help="worker processes (default: usable cores, up to "
                    f"{MAX_WORKERS}; 1 scans in this process)")
    args = ap.parse_args(argv)
    if args.jobs is not None and args.jobs < 1:
        ap.error("--jobs must be 1 or more")
    root = Path(args.root)
    if not any((root / d).is_dir() for d in PRODUCT):
        print(f"{root}: neither services/ nor connectors/ exists under --root; nothing to check, fail closed "
              "(ADR-0080)")
        return 1
    problems = []
    if any((root / d).is_dir() for d in SCANNED if d not in PRODUCT):
        for rel in sorted(EXEMPT):
            if not (root / rel).is_file():
                problems.append(f"{rel}: stale exemption (file missing); remove it from EXEMPT (QA-033)")
    rels = [path.relative_to(root).as_posix() for path in scan_paths(root, problems)]
    try:
        for found in scan_files(root, rels, args.jobs):
            problems.extend(found)
    except (Exception, SystemExit) as e:  # a worker raised, exited or died: its files were not all checked, so never pass
        traceback.print_exc()
        problems.append(f"{root}: a scan worker failed ({e.__class__.__name__}: {e}); not every file was checked, "
                        "fail closed (GOV-102)")
    if problems:
        print("\n".join(problems))
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
