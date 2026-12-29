"""compile_blueprint: Blueprint + registry + engine mapping -> compiled artifact (initial build, or base to target with
an embedded inverse when a base revision is given, BPL-039) or refusal.

Pure and deterministic: no clock, no randomness, no I/O beyond reading the contract schemas, inputs never modified.
Order of gates (each fails closed): plain-JSON input, Blueprint validator, environment and registry, component
resolution, engine mapping, step compilation, artifact checks.
"""
from __future__ import annotations

import copy
import hashlib
from typing import Any

from . import artifact as art
from ._deps import ValidationContext, blueprint_hash, bpdiff, canonical, validate
from .components import resolve_components
from .incremental import ledger_or_tax, steps_from_diff
from .mapping import check_mapping
from .result import CompileResult, Issue, Refused, sort_issues
from .backward import forward_refs
from .steps import (closed_cycle_gate, duplicate_step_keys, ledger_or_tax_subjects, post_conditions, risk, skeleton,
                    split_gate, steps_from_ops)


def compile_blueprint(blueprint: Any, registry: Any, engine_mapping: Any, *, environment: str,
                      base: Any = None, adapter_features: Any = None, artifact_schemas: Any = None) -> CompileResult:
    """Compile one Blueprint revision for `environment` ("sandbox" or "production"). With no `base`: the initial-build
    artifact for an empty site. With a `base` revision: the incremental artifact from base to `blueprint`, carrying
    its inverse (BPL-039). `adapter_features` is the target adapter's capabilities().features: a Link cycle among new
    entities, or one an incremental change closes (BPL-079), compiles only when it states splitLinkCycles, else
    CMP-ART-007 (ADR-0075). `artifact_schemas` is the target adapter's capabilities().artifactSchemaVersions
    (ADR-0106): a production artifact is always bound (schema 0.3.0, each component with its certification level and
    manifest digest) and is refused (CMP-ART-008) for an adapter that states a list without 0.3.0; a sandbox artifact
    is bound when the list names 0.3.0 and keeps the pre-binding shape (0.1.0, or 0.2.0 with a derived reorder)
    otherwise, including when no list is given (callers whose adapter speaks only 0.1, until ERP-046). When the list
    names 0.4.0 (ADR-0115, Proposed) the artifact is 0.4.0: bound, every step reference points backward, cycles are
    split into a create step and a later link step (backward.py), and a forward reference left refuses (CMP-ART-009);
    such an adapter must state features.splitLinkCycles, else CMP-ART-007 (the compiler never assumes it). Returns CompileResult(ok, artifact | errors);
    never raises for bad input."""
    try:
        bound = _binding(environment, artifact_schemas)
        backward = isinstance(artifact_schemas, (list, tuple)) and art.BACKWARD_SCHEMA in artifact_schemas
        if backward and not (isinstance(adapter_features, dict) and adapter_features.get("splitLinkCycles") is True):
            return CompileResult(errors=[Issue("CMP-ART-007", "", "an adapter that lists artifact schema 0.4.0 must "
                                               "state features.splitLinkCycles (ADR-0115)")])
        if base is not None:
            return CompileResult(artifact=_compile_change(copy.deepcopy(base), copy.deepcopy(blueprint), registry,
                                                          copy.deepcopy(engine_mapping), environment, adapter_features,
                                                          bound, backward))
        return CompileResult(artifact=_compile(copy.deepcopy(blueprint), registry, copy.deepcopy(engine_mapping),
                                               environment, adapter_features, bound, backward))
    except Refused as r:
        return CompileResult(errors=sort_issues(r.issues))
    except Exception as exc:  # a bug or an input shape no gate anticipated: refuse, never emit
        return CompileResult(errors=[Issue("CMP-INTERNAL-001", "", f"compiler could not run ({type(exc).__name__})")])


def _binding(environment: Any, schemas: Any) -> bool:
    """Whether the artifact is bound (schema 0.3.0, ADR-0106). Fails closed for production."""
    lists_bound = isinstance(schemas, (list, tuple)) and (art.BOUND_SCHEMA in schemas or art.BACKWARD_SCHEMA in schemas)
    if environment == "production":
        if schemas is not None and not lists_bound:
            raise Refused([Issue("CMP-ART-008", "", "a production artifact must be bound to certification levels "
                                                    "(artifact schema 0.3.0), which the target adapter does not accept")])
        return True
    return lists_bound


def _refuse_if(issues: list[Issue]) -> None:
    if issues:
        raise Refused(issues)


def _gates(bp: Any, registry: Any, mapping: Any, environment: str) -> dict:
    """Every gate before step compilation; returns the resolved components."""
    try:
        bpdiff.model.validate_input(bp)
    except bpdiff.BpdError as e:
        raise Refused([Issue("CMP-INPUT-001", "", f"Blueprint is not plain JSON ({e.code})")])
    if not hasattr(registry, "is_eligible") or not hasattr(registry, "as_validation_context_registry"):
        raise Refused([Issue("CMP-REG-002", "", "registry must be a component Registry")])

    report = validate(bp, ValidationContext(registry=registry.as_validation_context_registry()))
    _refuse_if([Issue(i.code, i.path, i.message) for i in report.errors])
    target = bp["meta"].get("engineTarget") or {}
    if not isinstance(target.get("versionSet"), str):
        raise Refused([Issue("CMP-BP-001", "/meta/engineTarget/versionSet",
                             "an engine version set is required to compile")])

    resolved, issues = resolve_components(bp, registry, environment)
    if not any(i.code == "CMP-ENV-001" for i in issues):
        issues += check_mapping(mapping, bp, resolved, environment)
    _refuse_if(issues)
    return resolved


def _compile(bp: Any, registry: Any, mapping: Any, environment: str, features: Any = None, bound: bool = False,
             backward: bool = False) -> dict:
    resolved = _gates(bp, registry, mapping, environment)
    meta, target = bp["meta"], bp["meta"]["engineTarget"]
    d = bpdiff.diff(skeleton(bp), bp, from_empty=True)
    steps, skipped, issues = steps_from_ops(d["ops"], backward=backward)
    issues += split_gate(steps, features) + (forward_refs(steps) if backward else [])
    issues += [Issue("CMP-ART-006", key[1], "duplicate step key") for key in duplicate_step_keys(steps)]
    _refuse_if(issues)
    artifact = art.assemble(
        blueprint_ref={"id": meta["id"], "base": None, "diffHash": None,
                       "target": {"hash": blueprint_hash(bp), "revision": meta["revision"]}},
        engine_target={"adapter": target["adapter"], "versionSet": target["versionSet"]},
        components=art.component_entries(resolved, bound),
        steps=steps, skipped=skipped, post_conditions=post_conditions(steps, bp),
        risk=risk(d["risk"], steps, ledger_or_tax_subjects(steps, resolved)), bound=bound, backward=backward)
    _refuse_if(art.check(artifact))
    return artifact


def _ref(bp: dict) -> dict:
    return {"hash": blueprint_hash(bp), "revision": bp["meta"]["revision"]}


def _side(d: dict, frm: dict, to: dict, resolved: dict, both: dict, inverse: dict | None, features: Any = None,
          bound: bool = False, backward: bool = False) -> dict:
    """One artifact of an incremental compile: forward (d = diff(base, target)) or its inverse (d = invert(diff))."""
    steps, skipped, issues = steps_from_diff(d, frm, to, restores=inverse is None, backward=backward)
    issues += forward_refs(steps) if backward else []
    if inverse is not None:  # forward only (BPL-079): the inverse removes what the forward added
        issues += closed_cycle_gate(frm, to, features)
    _refuse_if(issues + split_gate(steps, features))
    meta, target = to["meta"], to["meta"]["engineTarget"]
    artifact = art.assemble(
        blueprint_ref={"id": meta["id"], "base": _ref(frm), "target": _ref(to),
                       "diffHash": "sha256:" + hashlib.sha256(canonical(d)).hexdigest()},
        engine_target={"adapter": target["adapter"], "versionSet": target["versionSet"]},
        components=art.component_entries(resolved, bound),
        steps=steps, skipped=skipped, post_conditions=post_conditions(steps, to),
        risk=risk(d["risk"], steps, ledger_or_tax(steps, both, frm, to)),
        kind="inverse" if inverse is None else "forward", inverse=inverse, bound=bound, backward=backward)
    _refuse_if(art.check(artifact))
    return artifact


def _compile_change(base: Any, bp: Any, registry: Any, mapping: Any, environment: str, features: Any = None,
                    bound: bool = False, backward: bool = False) -> dict:
    """Incremental compile (BPL-039): forward from diff(base, target), inverse from invert(diff) (contract 9.6)."""
    try:
        base_resolved = _gates(base, registry, mapping, environment)
    except Refused as r:
        raise Refused([Issue(i.code, i.path, "base revision: " + i.message) for i in r.issues])
    resolved = _gates(bp, registry, mapping, environment)
    bm, tm = base["meta"], bp["meta"]
    if bm["id"] != tm["id"]:
        raise Refused([Issue("CMP-INC-001", "/meta/id", "base and target are different Blueprints")])
    if bm["engineTarget"] != tm["engineTarget"]:
        raise Refused([Issue("CMP-INC-002", "/meta/engineTarget",
                             "an engine target change is not an incremental compile")])
    if tm["revision"] < bm["revision"] or (tm["revision"] == bm["revision"] and _ref(base) != _ref(bp)):
        raise Refused([Issue("CMP-INC-003", "/meta/revision", "target revision must follow the base revision")])
    d = bpdiff.diff(base, bp)
    both = {**base_resolved, **resolved}
    inverse = _side(bpdiff.invert(d), bp, base, base_resolved, both, None, features, bound, backward)
    return _side(d, base, bp, resolved, both, inverse, features, bound, backward)
