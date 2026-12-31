"""Assemble, seal and check the compiled artifact (contracts/compiled-artifact.schema.json 0.5.0, engine-adapter.md 9)."""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator

from . import modules
from ._deps import CONTRACTS, accepted, canonical, manifest_digest
from .result import Issue, ptr

ARTIFACT_SCHEMA = "0.1.0"  # pre-binding (ADR-0106): sandbox artifacts for an adapter that does not list 0.3.0
DERIVED_SCHEMA = "0.2.0"  # pre-binding with a derived reorder step (ADR-0072)
BOUND_SCHEMA = "0.3.0"  # ADR-0106: components carry certificationLevel and manifestDigest; derived reorders allowed
BACKWARD_SCHEMA = "0.4.0"  # ADR-0115 (Proposed): 0.3.0 plus backward-only step references, create then link
MODULE_SCHEMA = "0.5.0"  # ADR-0187 (Proposed): 0.4.0 plus module steps, only for a diff at or below /modules
COMPILER = {"name": "bpl-compiler", "version": "0.1.0"}
ALGORITHM = "sha256-canonical-json-v1"
MEMBERSHIP_KINDS = {"field.add", "option.add", "field.quarantine", "option.quarantine"}  # what a derived reorder follows
MAX_BYTES = 1_048_576
MAX_STEPS = 500
MAX_POST_CONDITIONS = 1000
MAX_COMPONENTS = 200
MAX_PARAMS_DEPTH = 32
SECRET_KEY = re.compile(r"[Pp]assword|[Ss]ecret|[Aa]pi_?[Kk]ey|[Tt]oken|[Cc]redential")  # $defs.noSecretKeys
ENGINE_NAME = re.compile(r"(?i)frappe|erpnext")  # ADP-C-006 denylist, ADR-0016 (steps and checks only)


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    schema = json.loads((CONTRACTS / "compiled-artifact.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def content_hash(artifact: dict) -> str:
    """9.1: sha256 over the canonical JSON of the artifact without artifactId and integrity."""
    body = {k: v for k, v in artifact.items() if k not in ("artifactId", "integrity")}
    return "sha256:" + hashlib.sha256(canonical(body)).hexdigest()


def seal(artifact: dict) -> dict:
    digest = content_hash(artifact)
    artifact["integrity"] = {"algorithm": ALGORITHM, "contentHash": digest, "signature": None}
    artifact["artifactId"] = "art_" + digest[len("sha256:"):len("sha256:") + 32]
    return artifact


def component_entries(resolved: dict[str, dict], bound: bool) -> list[dict]:
    """`components`: one entry per resolved manifest, sorted by id. Bound (0.3.0, ADR-0106): level and digest come from
    the same registry manifest the compile resolved, never from the Blueprint or a caller."""
    if not bound:
        return [{"id": cid, "version": m["version"]} for cid, m in sorted(resolved.items())]
    return [{"id": cid, "version": m["version"], "certificationLevel": m["certification"]["level"],
             "manifestDigest": manifest_digest(m)} for cid, m in sorted(resolved.items())]


def assemble(*, blueprint_ref: dict, engine_target: dict, components: list[dict], steps: list[dict],
             skipped: list[dict], post_conditions: list[dict], risk: dict, kind: str = "forward",
             inverse: dict | None = None, bound: bool = False, backward: bool = False, with_modules: bool = False) -> dict:
    """The sealed artifact. An embedded `inverse` must already be sealed: it is hashed as it stands (9.1). `bound`:
    schema 0.3.0, `components` built with component_entries(..., bound=True) (ADR-0106)."""
    derived = any("derivedFrom" in s for s in steps)
    schema = MODULE_SCHEMA if with_modules else BACKWARD_SCHEMA if backward else BOUND_SCHEMA if bound else \
        DERIVED_SCHEMA if derived else ARTIFACT_SCHEMA
    art = {"artifactSchema": schema, "artifactId": "", "kind": kind, "compiler": dict(COMPILER),
           "blueprint": blueprint_ref, "engineTarget": engine_target, "components": components, "steps": steps,
           "skippedOps": skipped, "postConditions": post_conditions, "risk": risk, "inverse": inverse, "integrity": {}}
    return seal(art)


def _depth(value: Any) -> int:
    if isinstance(value, dict):
        return 1 + max((_depth(v) for v in value.values()), default=0)
    if isinstance(value, list):
        return 1 + max((_depth(v) for v in value), default=0)
    return 0


def _secret_keys(value: Any, path: str) -> list[str]:
    hits = []
    if isinstance(value, dict):
        for k, v in sorted(value.items()):
            if SECRET_KEY.search(k):
                hits.append(path + "/" + k)
            hits += _secret_keys(v, path + "/" + k)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            hits += _secret_keys(v, f"{path}/{i}")
    return hits


def check(artifact: dict) -> list[Issue]:
    """Schema plus the x-validator-rules this side can check. Any issue refuses the compile (fail closed)."""
    issues = [Issue("CMP-ART-004", ptr(*e.absolute_path), f"artifact schema: {e.validator} failed")
              for e in accepted.errors(accepted.ARTIFACT, artifact, _validator().iter_errors)]
    if not issues:  # else the shape of a module step is not known
        issues += modules.check(artifact)
    size = len(canonical(artifact))
    for name, actual, allowed in (("bytes", size, MAX_BYTES), ("steps", len(artifact["steps"]), MAX_STEPS),
                                  ("postConditions", len(artifact["postConditions"]), MAX_POST_CONDITIONS),
                                  ("components", len(artifact["components"]), MAX_COMPONENTS)):
        if actual > allowed:
            issues.append(Issue("CMP-ART-003", "/" + name if name != "bytes" else "",
                                f"artifact {name} {actual} over the limit {allowed}"))
    for s in artifact["steps"]:
        where = ptr("steps", s["seq"] - 1, "params")
        for hit in _secret_keys(s["params"], where):
            issues.append(Issue("CMP-ART-002", hit, "secret-like key in step params"))
        prop = s["params"].get("property")  # a property pointer names keys too: /default/api_key
        if isinstance(prop, str) and any(SECRET_KEY.search(seg.replace("~1", "/").replace("~0", "~"))
                                         for seg in prop.split("/")[1:]):
            issues.append(Issue("CMP-ART-002", where + "/property", "secret-like key in a step property pointer"))
        if _depth(s["params"]) > MAX_PARAMS_DEPTH:
            issues.append(Issue("CMP-ART-003", where, f"params nesting deeper than {MAX_PARAMS_DEPTH}"))
    issues += _derived_issues(artifact)
    neutral = canonical({"steps": artifact["steps"], "postConditions": artifact["postConditions"]}).decode("utf-8")
    if ENGINE_NAME.search(neutral):
        issues.append(Issue("CMP-ART-005", "/steps", "an engine product name appears in steps or post-conditions"))
    if artifact["artifactId"] != "art_" + artifact["integrity"]["contentHash"][7:39] or \
            artifact["integrity"]["contentHash"] != content_hash(artifact):
        issues.append(Issue("CMP-ART-004", "/integrity", "content hash or artifact id does not match"))
    return issues


def _derived_issues(artifact: dict) -> list[Issue]:
    """x-validator-rules for a derived reorder (ADR-0072): each derivedFrom op sits directly under the step's collection
    and is implemented by another step; an embedded inverse has the same artifactSchema."""
    issues = []
    implemented = {p: s["kind"] for s in artifact["steps"] for p in s["sourceOps"]}
    for s in artifact["steps"]:
        for i, p in enumerate(s.get("derivedFrom", ())):
            child = p.startswith(s["pointer"] + "/") and "/" not in p[len(s["pointer"]) + 1:]
            if not child or p not in implemented:
                issues.append(Issue("CMP-ART-004", ptr("steps", s["seq"] - 1, "derivedFrom", i),
                                    "derivedFrom names no add or remove op of this collection that a step implements"))
            elif implemented[p] not in MEMBERSHIP_KINDS:
                issues.append(Issue("CMP-ART-004", ptr("steps", s["seq"] - 1, "derivedFrom", i),
                                    "derivedFrom must name an add or remove op, not " + implemented[p]))
    inv = artifact.get("inverse")
    if isinstance(inv, dict) and inv.get("artifactSchema") != artifact["artifactSchema"]:
        issues.append(Issue("CMP-ART-004", "/inverse/artifactSchema", "inverse and forward artifact schemas differ"))
    if isinstance(inv, dict):
        back = {s.get("pointer") for s in inv.get("steps", ()) if isinstance(s, dict) and "derivedFrom" in s}
        for s in artifact["steps"]:
            if "derivedFrom" in s and s["pointer"] not in back:
                issues.append(Issue("CMP-ART-004", ptr("steps", s["seq"] - 1),
                                    "derived reorder has no inverse derived reorder at the same pointer"))
    return issues


def to_bytes(value: Any) -> bytes:
    """The file form the CLI writes: sorted keys, two-space indent, UTF-8, trailing newline. Same input, same bytes."""
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
