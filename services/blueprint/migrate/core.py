"""Migration framework. Error codes:

MIG-INPUT-001 not an object / no meta.schemaVersion      MIG-VER-001 malformed version string
MIG-VER-002 unknown version (no step leaves or enters it) MIG-VER-003 future version (above the latest)
MIG-VER-004 downgrade requested                           MIG-PATH-001 no path (gap)
MIG-REG-001 bad registration (malformed, not upward)      MIG-REG-002 duplicate step from a version
MIG-STATE-001 buildState is not draft and no flag         MIG-STEP-001 step raised or returned a non-object
MIG-STEP-002 step touched meta.revision, id or buildState MIG-STEP-003 step set meta.schemaVersion itself
MIG-VALID-001 the document fails the schema of its own version before the first step or after a step, or the result
  (also of a document that is already at the target) fails the validator; a version without a schema fails too
MIG-STATE-002 allow_non_draft is not an OperatorGrant (BPL-047, Q-87)
MIG-STATE-003 the control plane's verifier did not accept the OperatorGrant (or no verifier was supplied)
MIG-STATE-004 a live Blueprint is not migrated with an OperatorGrant (refused; a stricter process is needed)
MIG-STATE-005 the frozen buildState is not one of the known pre-live states (missing, malformed or a future state)
MIG-STATE-002 also covers a grant that fails its checks when migrate() re-validates it (e.g. built with object.__new__) or
  that is bound to another Blueprint id, revision or target version than the one being migrated
MIG-GRANT-001 (ValueError) an OperatorGrant is missing or has a malformed operator, step-up, audit reference or binding
"""
from __future__ import annotations

import copy
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from ._deps import (Report, VersionRefused, check_version, current_version, known_versions, parse_version, run_schema,
                    schema_of, validate)

CURRENT_SCHEMA_VERSION = current_version()  # the last row of contracts/blueprint-versions.json (Q-88)
_VERSION_CODES = {"missing": "MIG-INPUT-001", "malformed": "MIG-VER-001", "unknown": "MIG-VER-002", "newer": "MIG-VER-003"}
_PROTECTED = ("revision", "id", "buildState")
# Pre-live frozen states (contracts/blueprint.schema.json meta.buildState minus draft and live). Anything else that is
# not "draft" is refused, never treated as a known frozen state.
PRE_LIVE_FROZEN = frozenset({"owner_approved", "team_reviewed", "built_in_sandbox", "simulated"})
_GRANT_STRINGS = ("operator", "audit_ref", "blueprint_id", "target_version")
# Cc controls, Cf format characters (bidi overrides, zero-width) and Zl/Zp line and paragraph separators would let a
# grant value display differently from what is stored in an audit log.
_BAD_CATS = frozenset({"Cc", "Cf", "Zl", "Zp"})


def _grant_problem(g: Any) -> str | None:
    """Why a grant is not well formed, or None. Shared by OperatorGrant.__post_init__ and migrate(), so a grant built
    around __post_init__ (object.__new__, a subclass) fails the same checks."""
    for name in _GRANT_STRINGS:
        v = getattr(g, name, None)
        if type(v) is not str or not v.strip() or any(unicodedata.category(c) in _BAD_CATS for c in v):
            return f"{name} must be a non-blank string without control or format characters"
    if getattr(g, "step_up", None) is not True:
        return "step_up must be True"
    rev = getattr(g, "revision", None)
    if type(rev) is not int or rev < 1:
        return "revision must be an integer of at least 1"
    return None
MAX_DEPTH = 64


@dataclass(frozen=True)
class OperatorGrant:
    """Permission to migrate a frozen (non-draft) revision (Q-87, BPL-047). Only the control plane builds one, for a
    staff operator who passed step-up sign-in, with the audit record already written (`audit_ref`). A caller of the
    migration cannot pass a plain flag. `migrate()` also asks a verifier the control plane supplies
    (`grant_verifier`) whether the operator is staff, the step-up is fresh, the audit record exists and the grant is
    unused; without that verifier a frozen revision is refused. The verifier is a hook the caller supplies, NOT a security
    boundary: any caller can pass `lambda g: True` and anyone can build a grant. Until the control plane's real
    verifier lands (open work in the BPL-047 row), the only guards are the repo-wide scan that keeps this name out of other code and code review. The
    verifier runs after the steps and the result check, so a failed migration does not use up the grant; a live
    Blueprint is refused (MIG-STATE-004). The grant is bound to one Blueprint id, revision and target version (ADR-0047 action
    binding): migrate() refuses it for any other (MIG-STATE-002); tenant binding comes with the real verifier. Approvals bind to content: the migrated revision is
    reset to `draft` (it drops out of `owner_approved`), so a person approves it again before it is built."""
    operator: str
    step_up: bool
    audit_ref: str
    blueprint_id: str  # bound to the one revision and target it was issued for; migrate() refuses any other
    revision: int
    target_version: str

    def __post_init__(self) -> None:
        problem = _grant_problem(self)
        if problem:
            raise ValueError(f"MIG-GRANT-001 an operator grant needs an operator, a passed step-up, an audit reference "
                             f"and its binding (Blueprint id, revision, target version): {problem}")


@dataclass(frozen=True, order=True)
class Issue:
    code: str
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.code} {self.path or '/'}: {self.message}"


@dataclass(frozen=True)
class StepRecord:
    from_version: str
    to_version: str
    changes: tuple  # tuple of {"path", "op": add|remove|replace, "before"?, "after"?}, sorted by path


@dataclass
class MigrationResult:
    blueprint: dict | None = None
    from_version: str | None = None
    to_version: str | None = None
    steps: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    grant: "OperatorGrant | None" = None  # who migrated a frozen revision, for the audit trail
    requires_reapproval: bool = False  # a migrated frozen revision was reset to draft and must be approved again
    previous_build_state: str | None = None  # the state the frozen revision had before the reset

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def noop(self) -> bool:
        return self.ok and not self.steps


class Registry:
    """Steps keyed by from_version. One step leaves a version, so a path is a single chain: no branches, no cycles."""

    def __init__(self, latest: str = CURRENT_SCHEMA_VERSION, known: Iterable[str] = ()) -> None:
        """`known`: versions that exist whether or not a step names them, so a forgotten step is a gap, not an
        unknown version."""
        if parse_version(latest) is None:
            raise ValueError("MIG-REG-001 malformed latest version")
        self._steps: dict[str, tuple[str, Callable[[dict], dict]]] = {}
        self._base_latest = latest
        self._known = {latest, *known}

    def register(self, from_version: str, to_version: str):
        """Decorator. The step takes a deep copy of the document and returns the migrated document. It must not set
        meta.schemaVersion (the framework does) and must not change meta.revision, meta.id or meta.buildState."""
        a, b = parse_version(from_version), parse_version(to_version)
        if a is None or b is None:
            raise ValueError("MIG-REG-001 malformed version")
        if b <= a:
            raise ValueError("MIG-REG-001 a step must go upward (from < to)")
        if from_version in self._steps:
            raise ValueError("MIG-REG-002 a step from this version is already registered")

        def deco(fn: Callable[[dict], dict]):
            self._steps[from_version] = (to_version, fn)
            return fn
        return deco

    @property
    def latest(self) -> str:
        vs = [self._base_latest] + [t for t, _ in self._steps.values()]
        return max(vs, key=lambda v: parse_version(v))

    def known(self) -> set:
        return self._known | set(self._steps) | {t for t, _ in self._steps.values()}

    def path(self, start: str, target: str):
        """Steps from start to target, or an Issue. Walks the single chain; a hop that overshoots is a gap."""
        chain, cur, seen = [], start, {start}
        while cur != target:
            nxt = self._steps.get(cur)
            if nxt is None or parse_version(nxt[0]) > parse_version(target):
                return Issue("MIG-PATH-001", "/meta/schemaVersion", f"no registered path from {start} to {target} (stops at {cur})")
            if nxt[0] in seen:
                return Issue("MIG-PATH-001", "/meta/schemaVersion", "cycle in registered steps")
            seen.add(nxt[0])
            chain.append((cur, nxt[0], nxt[1]))
            cur = nxt[0]
        return chain


REGISTRY = Registry(known=known_versions())
register = REGISTRY.register  # module-level decorator on the default registry


def diff_changes(a: Any, b: Any, path: str = "", depth: int = 0) -> list:
    """Deterministic JSON-pointer change list between two documents."""
    if depth > MAX_DEPTH:
        return [{"path": path, "op": "replace", "before": None, "after": None}]
    out: list = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            p = f"{path}/{str(k).replace('~', '~0').replace('/', '~1')}"
            if k not in b:
                out.append({"path": p, "op": "remove", "before": a[k]})
            elif k not in a:
                out.append({"path": p, "op": "add", "after": b[k]})
            else:
                out.extend(diff_changes(a[k], b[k], p, depth + 1))
    elif isinstance(a, list) and isinstance(b, list):
        for i in range(max(len(a), len(b))):
            p = f"{path}/{i}"
            if i >= len(b):
                out.append({"path": p, "op": "remove", "before": a[i]})
            elif i >= len(a):
                out.append({"path": p, "op": "add", "after": b[i]})
            else:
                out.extend(diff_changes(a[i], b[i], p, depth + 1))
    elif a != b or type(a) is not type(b):
        out.append({"path": path, "op": "replace", "before": a, "after": b})
    return out


def _fail(*issues: Issue) -> MigrationResult:
    return MigrationResult(errors=sorted(issues))


def _invalid(doc: dict, when: str, full: bool = False) -> list:
    """Why the document does not fit the version it names: its schema, or the whole validator for the final one."""
    try:
        rep = Report()
        if full:
            rep = validate(doc)
        else:
            run_schema(doc, schema_of(doc), rep)
    except VersionRefused as exc:
        return [Issue("MIG-VALID-001", "/meta/schemaVersion", f"{when}: {exc}")]
    except Exception as exc:
        return [Issue("MIG-VALID-001", "/", f"{when}: validator could not run ({type(exc).__name__})")]
    return [Issue("MIG-VALID-001", i.path, f"{when}: {i.code}: {i.message}") for i in rep.errors]


def migrate(blueprint: Any, target_version: str | None = None, *, allow_non_draft: "OperatorGrant | None" = None,
            grant_verifier: "Callable[[OperatorGrant], bool] | None" = None, registry: Registry | None = None, validate_result: bool = True) -> MigrationResult:
    """Migrate a copy of `blueprint` to `target_version` (default: latest). Never mutates the input, never raises. The
    document is checked against its schema before the first step and after every step. `validate_result=False` skips
    these checks and is for tests with made-up versions only."""
    reg = registry or REGISTRY
    try:
        return _migrate(blueprint, target_version, allow_non_draft, grant_verifier, reg, validate_result)
    except RecursionError:
        return _fail(Issue("MIG-INPUT-001", "/", "document nested too deeply"))
    except Exception as exc:  # fail closed
        return _fail(Issue("MIG-STEP-001", "/", f"migration failed to run ({type(exc).__name__})"))


def _migrate(blueprint, target, allow_non_draft, verifier, reg, validate_result) -> MigrationResult:
    if allow_non_draft is not None and (type(allow_non_draft) is not OperatorGrant  # exact type: a subclass could skip the checks
                                          or _grant_problem(allow_non_draft)):  # re-validated: __post_init__ can be skipped
        return _fail(Issue("MIG-STATE-002", "/", "allow_non_draft must be a well-formed OperatorGrant issued by the control plane"))
    try:
        start = check_version(blueprint, reg.known())
    except VersionRefused as exc:
        return _fail(Issue(_VERSION_CODES[exc.kind], "/meta/schemaVersion", str(exc)))
    meta = blueprint["meta"]
    if target is None:
        target = reg.latest
    elif parse_version(target) is None:
        return _fail(Issue("MIG-VER-001", "/", "target version is not X.Y.Z"))
    latest = parse_version(reg.latest)
    if parse_version(target) > latest:
        return _fail(Issue("MIG-VER-003", "/", f"target {target} is newer than the latest known version {reg.latest}"))
    if target not in reg.known():
        return _fail(Issue("MIG-VER-002", "/", f"target {target} is not a known version"))
    if parse_version(target) < parse_version(start):
        return _fail(Issue("MIG-VER-004", "/", f"downgrade {start} to {target} is not supported"))
    if start == target:  # already there: no step, still checked and still a copy
        problems = _invalid(blueprint, f"already {target}", full=True) if validate_result else []
        return _fail(*problems) if problems else MigrationResult(copy.deepcopy(blueprint), start, target, [], [])
    frozen = meta.get("buildState") != "draft"
    if frozen and allow_non_draft is None:
        return _fail(Issue("MIG-STATE-001", "/meta/buildState",
                           "only a draft is migrated by default; a frozen revision is migrated only by the control plane "
                           "with an OperatorGrant"))
    if frozen and meta.get("buildState") == "live":
        return _fail(Issue("MIG-STATE-004", "/meta/buildState",
                           "a live Blueprint is not migrated with this grant; it needs a stricter process that does not exist yet"))
    if frozen and not (isinstance(meta.get("buildState"), str) and meta["buildState"] in PRE_LIVE_FROZEN):
        return _fail(Issue("MIG-STATE-005", "/meta/buildState", "a frozen Blueprint must be in a known pre-live build state"))
    if frozen and (type(meta.get("revision")) is not int or (meta.get("id"), meta.get("revision"), target) != (
            allow_non_draft.blueprint_id, allow_non_draft.revision, allow_non_draft.target_version)):
        return _fail(Issue("MIG-STATE-002", "/", "the operator grant is bound to another Blueprint id, revision or target version"))
    chain = reg.path(start, target)
    if isinstance(chain, Issue):
        return _fail(chain)
    doc = copy.deepcopy(blueprint)
    problems = _invalid(doc, f"before the first step, as {start}") if validate_result else []
    if problems:
        return _fail(*problems)
    records = []
    for frm, to, fn in chain:
        before = copy.deepcopy(doc)
        try:
            out = fn(copy.deepcopy(doc))
        except Exception as exc:
            return _fail(Issue("MIG-STEP-001", "/", f"step {frm}->{to} raised {type(exc).__name__}"))
        if not isinstance(out, dict) or not isinstance(out.get("meta"), dict):
            return _fail(Issue("MIG-STEP-001", "/", f"step {frm}->{to} did not return a Blueprint object"))
        if out["meta"].get("schemaVersion") != frm:
            return _fail(Issue("MIG-STEP-003", "/meta/schemaVersion", f"step {frm}->{to} must leave schemaVersion to the framework"))
        for k in _PROTECTED:
            if out["meta"].get(k) != before["meta"].get(k) or (k in before["meta"]) != (k in out["meta"]):
                return _fail(Issue("MIG-STEP-002", f"/meta/{k}", f"step {frm}->{to} changed meta.{k}"))
        out["meta"]["schemaVersion"] = to
        problems = _invalid(out, f"after step {frm}->{to}", full=to == target) if validate_result else []
        if problems:
            return _fail(*problems)
        records.append(StepRecord(frm, to, tuple(diff_changes(before, out))))
        doc = out
    if frozen:  # last, so a failed migration never uses up a single-use grant
        try:
            accepted = verifier is not None and verifier(allow_non_draft) is True
        except Exception:
            accepted = False
        if not accepted:
            return _fail(Issue("MIG-STATE-003", "/", "the control plane did not confirm the operator grant (staff operator, fresh "
                                                     "step-up, audit record written, not used before); pass its grant_verifier"))
    previous = meta.get("buildState") if frozen else None
    if frozen:
        doc["meta"]["buildState"] = "draft"  # approval binds to content: the migrated revision needs a new approval
    return MigrationResult(doc, start, target, records, [], allow_non_draft if frozen else None, frozen, previous)
