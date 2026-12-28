"""Canonical JSON, hashing, and contract schema validation for the engine adapter."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

try:
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012

    _HAS_JSONSCHEMA = True
except ImportError:  # pragma: no cover - embedded runtime without jsonschema
    Draft202012Validator = None
    Registry = None
    Resource = None
    DRAFT202012 = None
    _HAS_JSONSCHEMA = False


ADAPTER_DIR = Path(__file__).resolve().parent


def _discover_contracts_dir() -> Path | None:
    env_dir = os.environ.get("ORRERY_CONTRACTS_DIR")
    if env_dir:
        p = Path(env_dir)
        if p.is_dir():
            return p
    for parent in ADAPTER_DIR.parents:
        cand = parent / "contracts"
        if (cand / "engine-adapter").is_dir() and (cand / "compiled-artifact.schema.json").is_file():
            return cand
    return None


CONTRACTS_DIR = _discover_contracts_dir()

SCHEMA_OF = {
    "capabilities": ("capabilities", "request"),
    "provision_site": ("site", "provisionRequest"),
    "site_status": ("site", "statusRequest"),
    "plan": ("plan", "request"),
    "preview": ("preview", "request"),
    "apply": ("apply", "request"),
    "rollback": ("rollback", "request"),
    "export_config": ("export-config", "request"),
    "sync_members": ("sync-members", "request"),
    "health": ("health", "request"),
}

_VALIDATOR_CACHE: dict[str, Any] = {}
_REGISTRY_CACHE: tuple[Any, dict[str, dict]] | None = None


def canon(value: Any) -> bytes:
    """Canonical JSON per contracts/engine-adapter.md section 5.8."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def is_revision_ref(value: Any) -> bool:
    """A revisionRef as the adapter stores it (common.schema.json, additionalProperties false): exactly `hash`, a
    non-empty text, and `revision`, a whole number of 1 or more (1.0 included: the schema's "integer" takes it).
    ERP-022: the copy reader and the writer's fallback (no schema validator) share it, so neither drifts."""
    if not isinstance(value, dict) or set(value) != {"hash", "revision"}:
        return False
    num = value["revision"]
    whole = (isinstance(num, int) and not isinstance(num, bool)) or (isinstance(num, float) and num.is_integer())
    return isinstance(value["hash"], str) and value["hash"] != "" and whole and num >= 1


def sha(value: Any) -> str:
    """SHA-256 hex digest with 'sha256:' prefix over canonical JSON."""
    return "sha256:" + hashlib.sha256(canon(value)).hexdigest()


def artifact_hashes(artifact: dict[str, Any]) -> tuple[str, str]:
    """Return (contentHash, artifactId) per contracts/engine-adapter.md section 9.1."""
    body = {k: v for k, v in artifact.items() if k not in ("artifactId", "integrity")}
    digest = sha(body)
    return digest, "art_" + digest[7:39]


def schema_urn(name: str) -> str:
    return f"urn:platform:contract:engine-adapter:{name}:0.1.0"


def _load_registry() -> tuple[Any, dict[str, dict]] | None:
    global _REGISTRY_CACHE
    if _REGISTRY_CACHE is not None:
        return _REGISTRY_CACHE
    if not _HAS_JSONSCHEMA or CONTRACTS_DIR is None:
        return None
    registry, by_id = Registry(), {}
    for path in sorted(CONTRACTS_DIR.rglob("*.schema.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        resource = Resource.from_contents(data, default_specification=DRAFT202012)
        registry = registry.with_resource(data["$id"], resource)
        by_id[data["$id"]] = data
    _REGISTRY_CACHE = (registry, by_id)
    return _REGISTRY_CACHE


def _validator_for(ref: str) -> Any | None:
    if ref in _VALIDATOR_CACHE:
        return _VALIDATOR_CACHE[ref]
    loaded = _load_registry()
    if loaded is None:
        return None
    registry, _ = loaded
    validator = Draft202012Validator({"$ref": ref}, registry=registry)
    _VALIDATOR_CACHE[ref] = validator
    return validator


def _esc(seg: Any) -> str:
    return str(seg).replace("~", "~0").replace("/", "~1")


def _fields_of(errors: list[Any]) -> list[str]:
    fields: set[str] = set()
    for err in errors:
        base = "".join("/" + _esc(p) for p in err.absolute_path)
        if err.validator == "additionalProperties" and isinstance(err.instance, dict):
            known = set(err.schema.get("properties", {}))
            for key in err.instance:
                if key not in known:
                    fields.add(base + "/" + _esc(key))
        elif err.validator == "maxProperties" and isinstance(err.instance, dict):
            known = set(err.schema.get("properties", {}))
            extra = [k for k in err.instance if k not in known]
            if extra:
                for key in extra:
                    fields.add(base + "/" + _esc(key))
            else:
                fields.add(base or "/")
        else:
            fields.add(base or "/")
    return sorted(f[:256] for f in fields)[:32]


_ULID_RE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")
_TENANT_RE = re.compile(r"^(t_[a-z0-9_]{3,63}|platform)$")
_SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$")
_CORR_RE = re.compile(r"^[A-Za-z0-9_.:-]+$")
_SUPPORT_GRANT_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
_SERVICES = {"control_plane", "compiler", "simulator", "operate_gateway", "identity", "observability"}


def _newline_violations(context: Any) -> list[str]:
    """Pointers of context identifiers that the schema patterns accept only through a trailing newline."""
    if not isinstance(context, dict):
        return []
    bad: list[str] = []
    for key, rx in (("contractVersion", _SEMVER_RE), ("requestId", _ULID_RE), ("correlationId", _CORR_RE), ("tenantId", _TENANT_RE)):
        value = context.get(key)
        if isinstance(value, str) and not rx.fullmatch(value):
            bad.append(f"/context/{key}")
    caller = context.get("caller")
    who = caller.get("onBehalfOf") if isinstance(caller, dict) else None
    grant = who.get("supportGrantId") if isinstance(who, dict) else None
    if isinstance(grant, str) and not _SUPPORT_GRANT_RE.fullmatch(grant):
        bad.append("/context/caller/onBehalfOf/supportGrantId")
    return bad


def validate_context(context: Any) -> list[str]:
    """Validate envelope context, returning JSON pointer fields for any violation."""
    validator = _validator_for(schema_urn("common") + "#/$defs/context")
    if validator is not None:
        errors = list(validator.iter_errors(context))
        # JSON Schema `pattern` is a search, and `$` also matches before a final "\n", so the schema alone accepts
        # "t_abcd\n". The same identifier grammars are re-checked with fullmatch (SEC-022 follow-up 2).
        fields = [("/context" + f if f != "/" else "/context") for f in _fields_of(errors)] if errors else []
        return sorted(set(fields) | set(_newline_violations(context)))[:32]

    # Pure-Python fallback when jsonschema / contracts dir is unavailable
    if not isinstance(context, dict):
        return ["/context"]
    bad: list[str] = []
    req = {"contractVersion", "requestId", "correlationId", "tenantId", "caller", "deadlineMs"}
    for key in context:
        if key not in req:
            bad.append(f"/context/{_esc(key)}")
    for key in req - set(context):
        bad.append("/context")
    if "contractVersion" in context and not (isinstance(context["contractVersion"], str) and _SEMVER_RE.fullmatch(context["contractVersion"])):
        bad.append("/context/contractVersion")
    if "requestId" in context and not (isinstance(context["requestId"], str) and _ULID_RE.fullmatch(context["requestId"])):
        bad.append("/context/requestId")
    if "correlationId" in context and not (isinstance(context["correlationId"], str) and _CORR_RE.fullmatch(context["correlationId"])):
        bad.append("/context/correlationId")
    if "tenantId" in context and not (isinstance(context["tenantId"], str) and _TENANT_RE.fullmatch(context["tenantId"])):
        bad.append("/context/tenantId")
    deadline = context.get("deadlineMs")
    if "deadlineMs" in context and (isinstance(deadline, bool) or not isinstance(deadline, int) or not (1 <= deadline <= 3600000)):
        bad.append("/context/deadlineMs")
    caller = context.get("caller")
    if "caller" in context:
        if not isinstance(caller, dict) or set(caller) != {"service", "onBehalfOf"}:
            bad.append("/context/caller")
        else:
            if caller.get("service") not in _SERVICES:
                bad.append("/context/caller/service")
            who = caller.get("onBehalfOf")
            if who is not None:
                if not isinstance(who, dict) or "kind" not in who or "id" not in who:
                    bad.append("/context/caller/onBehalfOf")
                elif who.get("kind") == "support" and not (
                    isinstance(who.get("supportGrantId"), str) and _SUPPORT_GRANT_RE.fullmatch(who["supportGrantId"])
                ):
                    bad.append("/context/caller/onBehalfOf")
    return sorted(set(bad))[:32]


# The top-level input keys of the operations that carry an artifact, as (required, allowed), from their request schemas
# (additionalProperties false). Without a schema validator the fallback below still refuses a missing or an unknown key,
# so no build checks one artifact and runs another (RULES 42 H1 on ERP-046); a test pins these to the schema files.
ARTIFACT_OP_INPUT_KEYS = {
    "plan": ({"artifact"}, {"artifact"}),
    "preview": ({"artifact"}, {"artifact", "includeExport"}),
    "apply": ({"idempotencyKey", "artifact", "planToken", "approvals"},) * 2,
    "rollback": ({"idempotencyKey", "forwardArtifact", "reason", "approvals"},) * 2,
}


_PROVISION_KEYS = frozenset({"idempotencyKey", "engineTarget", "countryPack", "siteClass", "blueprintId"})


def validate_operation_request(op: str, context: dict[str, Any], inp: dict[str, Any]) -> list[str]:
    """Validate full {context, input} against the operation schema."""
    schema_name, schema_def = SCHEMA_OF[op]
    validator = _validator_for(schema_urn(schema_name) + "#/$defs/" + schema_def)
    if validator is not None:
        errors = list(validator.iter_errors({"context": context, "input": inp}))
        if not errors:
            return []
        return _fields_of(errors)

    # Pure-Python minimal structural fallback
    if op in ("capabilities", "site_status", "export_config", "health"):
        if inp:
            return [f"/input/{_esc(k)}" for k in sorted(inp)]
        return []
    if op in ARTIFACT_OP_INPUT_KEYS:
        required, allowed = ARTIFACT_OP_INPUT_KEYS[op]
        bad = [f"/input/{_esc(k)}" for k in inp if k not in allowed]
        # ERP-022: what apply stores as `applied` is read back from the site's copy; a target the copy reader refuses
        # would block the site the apply just changed (the engine image ships no schema validator)
        art = inp.get("artifact") if op == "apply" else None
        bp = art.get("blueprint") if isinstance(art, dict) else None
        if isinstance(bp, dict) and not is_revision_ref(bp.get("target")):
            bad.append("/input/artifact/blueprint/target")
        return sorted(bad + (["/input"] if not required <= set(inp) else []))
    if op == "provision_site":
        # ERP-022: the site's copy stores these; the copy reader refuses what the schema would refuse, so the writer
        # never stores it (an unknown key in engineTarget, an empty id, a site class outside the enum)
        bad = [f"/input/{_esc(k)}" for k in inp if k not in _PROVISION_KEYS]
        bad += ["/input"] if not _PROVISION_KEYS <= set(inp) else []
        target = inp.get("engineTarget")
        if "engineTarget" in inp and not (isinstance(target, dict) and set(target) == {"adapter", "versionSet"}
                                          and all(isinstance(v, str) and v for v in target.values())):
            bad.append("/input/engineTarget")
        bad += [f"/input/{k}" for k in ("blueprintId", "countryPack", "idempotencyKey")
                if k in inp and not (isinstance(inp[k], str) and inp[k])]
        if "siteClass" in inp and inp["siteClass"] not in ("sandbox", "production"):
            bad.append("/input/siteClass")
        return sorted(bad)
    return []
