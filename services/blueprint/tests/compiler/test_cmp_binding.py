"""Certification binding in compiled artifacts (compiled-artifact 0.3.0, ADR-0106, BPL-086): every component entry, in
the forward artifact and its inverse, carries the level and manifest digest of the registry manifest the compile
resolved for that side. The digest here is recomputed with hashlib, not with the helper the compiler uses.
Bound means: always for production; for sandbox when the target adapter lists artifact schema 0.3.0."""
import copy
import hashlib
import json

import cmp_helpers as H
from compiler import compile_blueprint

BOUND = ["0.1.0", "0.2.0", "0.3.0"]  # the fake adapter's artifactSchemaVersions


def _digest(m: dict) -> str:
    body = json.dumps(m, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(body).hexdigest()


def _expected(reg, bp: dict) -> list[dict]:
    out = []
    for b in sorted(bp["components"], key=lambda c: c["id"]):
        m = reg.resolve(b["id"], b["versionRange"])
        out.append({"id": b["id"], "version": m["version"], "certificationLevel": m["certification"]["level"],
                    "manifestDigest": _digest(m)})
    return out


def test_initial_build_binds_each_component_to_its_resolved_manifest():
    reg = H.registry()
    r = compile_blueprint(H.blueprint(), reg, H.mapping(), environment="sandbox", artifact_schemas=BOUND)
    a = r.artifact
    assert a["artifactSchema"] == "0.3.0" and not list(H.ARTIFACT_VALIDATOR.iter_errors(a))
    assert a["components"] == _expected(reg, H.blueprint())


def test_forward_and_inverse_bind_their_own_side():
    """The target adds core.extra (reviewed): the forward binds the target's resolved manifests, core.extra included,
    the inverse the base's. (A version change of a bound component is not compilable yet: CMP-ART-001.)"""
    mans = copy.deepcopy(H.manifests())
    extra = copy.deepcopy(next(m for m in mans if m["id"] == "core.customer"))
    extra["id"] = "core.extra"
    extra["certification"] = {**extra["certification"], "level": "reviewed", "reviewedBy": ["someone-else"]}
    reg = H.registry(mans + [extra])
    base = H.blueprint()
    t = copy.deepcopy(base)
    t["meta"]["revision"] = base["meta"]["revision"] + 1
    t["components"].append({"id": "core.extra", "versionRange": "^0.1.0",
                            "provenance": copy.deepcopy(t["components"][0]["provenance"])})
    r = compile_blueprint(t, reg, H.mapping(), environment="sandbox", base=base, artifact_schemas=BOUND)
    assert r.ok, [str(e) for e in r.errors]
    fwd, inv = r.artifact, r.artifact["inverse"]
    assert fwd["components"] == _expected(reg, t) and inv["components"] == _expected(reg, base)
    added = next(c for c in fwd["components"] if c["id"] == "core.extra")
    assert added["certificationLevel"] == "reviewed" and added["manifestDigest"] == _digest(extra)
    assert "core.extra" not in {c["id"] for c in inv["components"]} and inv["artifactSchema"] == "0.3.0"


def test_a_level_in_the_blueprint_is_never_carried():
    """Levels come from the registry, not from caller data: a binding that claims a level is refused by the
    Blueprint validator and never reaches the artifact."""
    bp = H.blueprint()
    bp["components"][0]["certificationLevel"] = "regulated"
    r = H.compile_fixture(bp=bp)
    assert [(e.code, e.path) for e in r.errors] == [("BP-SCHEMA-001", "/components/0")]


def test_sandbox_without_0_3_0_keeps_the_pre_binding_shape():
    """An adapter that speaks only 0.1 (the real one until ERP-046), or a caller that names none, gets 0.1.0."""
    for schemas in (None, ["0.1.0"]):
        a = compile_blueprint(H.blueprint(), H.registry(), H.mapping(), environment="sandbox",
                              artifact_schemas=schemas).artifact
        assert a["artifactSchema"] == "0.1.0" and all(set(c) == {"id", "version"} for c in a["components"])


def test_production_is_always_bound_and_refused_for_an_adapter_without_0_3_0():
    bp, reg, mp = H.production_inputs()
    for schemas in (None, BOUND):
        r = compile_blueprint(bp, reg, mp, environment="production", artifact_schemas=schemas)
        assert r.ok and r.artifact["artifactSchema"] == "0.3.0", [str(e) for e in r.errors]
        assert all(c["certificationLevel"] in ("certified", "regulated") for c in r.artifact["components"])
    for schemas in (["0.1.0"], ["0.1.0", "0.2.0"], [], "0.3.0"):
        r = compile_blueprint(bp, reg, mp, environment="production", artifact_schemas=schemas)
        assert [e.code for e in r.errors] == ["CMP-ART-008"], schemas
