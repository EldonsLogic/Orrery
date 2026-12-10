"""Tool source provenance (OPR-021, Q-105): the resolved component version comes from the compiled artifact.

The Blueprint names components by id (and the library by range); only the compiled artifact's `components` list holds
the resolved `{id, version}` pairs (contracts/compiled-artifact.schema.json). Without an artifact `source.component`
is null and the tool source counts as unverified. A malformed artifact, one for another Blueprint or revision, or one
that does not resolve a component the Blueprint implements is refused (fail closed).

Limits (#650 review findings 4 and 6), requirements on the publish path (Q-157, Q-162):
- The artifact is matched to the Blueprint by id and target revision. `blueprint.target.hash` must be present and
  well formed, but is not yet compared with the Blueprint's own hash (bpdiff `blueprint_hash()`); publish must
  compare it.
- A set built without an artifact has null sources and still passes the checker, and `sign_set` signs it; a set
  built for publish must be built with the artifact.
- The artifact's own `integrity.contentHash` and `artifactId` are not checked here; publish must verify them.
"""
from __future__ import annotations

import re

from .result import Issue

# contracts/compiled-artifact.schema.json: the component id pattern, and `$defs.semver` with ASCII digits only
# Always used with fullmatch: `$` alone would accept one trailing newline.
_COMP_ID = re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){1,3}")
_SEMVER = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?")
_RESOLVED = re.compile(_COMP_ID.pattern + "@" + _SEMVER.pattern)
_SHA256 = re.compile(r"sha256:[a-f0-9]{64}")
_BLUEPRINT_ID = re.compile(r"[a-z0-9][a-z0-9-]{2,63}")  # compiled-artifact.schema.json blueprint.id
ANY_ID = object()  # the checker has no Blueprint, so it cannot match the id
_COMP_KEYS = {"id", "version", "packageHash"}
# Schema 0.3.0 (ADR-0106) binds every component to its registry manifest: both keys required there, absent before.
_BOUND_KEYS = {"certificationLevel", "manifestDigest"}
_LEVELS = ("draft", "tested", "reviewed", "certified", "regulated")  # component.manifest.schema.json levels
_SCHEMAS = {"0.1.0": False, "0.2.0": False, "0.3.0": True}  # artifactSchema -> bound


def resolved_components(compiled, blueprint_id, revision) -> tuple[dict | None, list[Issue]]:
    """-> ({component id: version} or None when no artifact is given, issues). `blueprint_id` is the Blueprint's
    meta.id (a missing one never matches) or ANY_ID for the checker; the target revision must equal `revision`,
    which must be an integer (True and 1.0 never match 1)."""
    if compiled is None:
        return None, []
    bad = [Issue("TAPI-COMPILED-001", "/compiled", "compiled artifact must be an object with a known artifactSchema "
                 "(0.1.0, 0.2.0 or 0.3.0), a blueprint id and target, and a components list of unique entries with a "
                 "resolved semver version; in 0.3.0 each entry also carries certificationLevel and manifestDigest")]
    schema = compiled.get("artifactSchema") if isinstance(compiled, dict) else None
    bound = _SCHEMAS.get(schema) if isinstance(schema, str) else None  # a list or object is refused, never hashed
    if bound is None:  # unknown or missing schema version: never guessed
        return None, bad
    bpr = compiled.get("blueprint") if isinstance(compiled, dict) else None
    target = bpr.get("target") if isinstance(bpr, dict) else None
    comps = compiled.get("components") if isinstance(compiled, dict) else None
    if not _full(_BLUEPRINT_ID, bpr.get("id") if isinstance(bpr, dict) else None) \
            or not isinstance(target, dict) or set(target) != {"hash", "revision"} or not _full(_SHA256, target["hash"]) \
            or type(target["revision"]) is not int or target["revision"] < 1 or not isinstance(comps, list):
        return None, bad
    out: dict[str, str] = {}
    for c in comps:
        if not isinstance(c, dict) or not set(c) <= _COMP_KEYS | _BOUND_KEYS or not _full(_COMP_ID, c.get("id")) \
                or not _full(_SEMVER, c.get("version")) or c["id"] in out \
                or ("packageHash" in c and not _full(_SHA256, c["packageHash"])):
            return None, bad
        if bound and (not _BOUND_KEYS <= set(c) or not isinstance(c["certificationLevel"], str)
                      or c["certificationLevel"] not in _LEVELS or not _full(_SHA256, c["manifestDigest"])):
            return None, bad
        if not bound and set(c) & _BOUND_KEYS:
            return None, bad
        out[c["id"]] = c["version"]
    if (blueprint_id is not ANY_ID and bpr["id"] != blueprint_id) or type(revision) is not int \
            or target["revision"] != revision:
        return None, [Issue("TAPI-COMPILED-002", "/compiled/blueprint",
                            "compiled artifact is for another Blueprint or revision than this tool set")]
    return out, []


def _full(pattern, value) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def source_component(component_id, resolved: dict | None) -> tuple[str | None, bool]:
    """-> (value for `source.component`, ok). ok is False when an artifact is given but does not resolve the id."""
    if component_id is None or resolved is None:
        return None, True
    if component_id not in resolved:
        return None, False
    return f"{component_id}@{resolved[component_id]}", True


def check_sources(tools: list, compiled, revision, add) -> None:
    """Checker side: every `source.component` is null or a resolved `id@version`; a non-null one needs a compiled
    artifact for the set's revision that resolves that id to that version. The set records no artifact digest, so
    this proves agreement with the artifact given, not that it is the one the set was built from."""
    resolved, issues = resolved_components(compiled, ANY_ID, revision)
    if issues:
        add("TAPI-SOURCE-002", "/compiled", issues[0].fact)
        resolved = {}
    for i, t in enumerate(tools):
        if not isinstance(t, dict):
            continue
        p = f"/tools/{t.get('name', i)}/source"
        src = t.get("source")
        comp = src.get("component") if isinstance(src, dict) else None
        if not isinstance(src, dict) or (comp is not None and (not _full(_RESOLVED, comp))):
            add("TAPI-SOURCE-001", p, "source.component must be null or a resolved component id@version")
            continue
        if comp is None:
            continue
        cid, ver = comp.split("@", 1)
        if resolved is None:
            add("TAPI-SOURCE-002", p, "a resolved component needs the compiled artifact the set was built with")
        elif resolved.get(cid) != ver:
            add("TAPI-SOURCE-002", p, f"{comp!r} is not the version the compiled artifact resolves")
