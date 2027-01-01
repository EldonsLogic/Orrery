"""OPR-021, Q-105: a tool's `source.component` is the resolved `id@version` from the compiled artifact, never the
Blueprint's bare id or range. Without the artifact it is null (unverified). The checker rechecks it from the same
artifact and refuses a component it cannot verify."""
import copy
import json
import subprocess
import sys

import pytest
from conftest import FIXTURE, OPERATE
from toolapi import check_tool_api, generate_tool_api


def codes(issues):
    return {i.code for i in issues}


def implemented(bp):
    return sorted({c["component"] for e in bp["entities"] for c in e.get("components") or []
                   if c.get("mode") == "implements"})


def artifact(bp, versions=None):
    ids = implemented(bp)
    versions = versions or {}
    return {"artifactSchema": "0.1.0", "blueprint": {"id": bp["meta"]["id"], "base": None,
                          "target": {"hash": "sha256:" + "0" * 64, "revision": bp["meta"]["revision"]},
                          "diffHash": None},
            "components": [{"id": i, "version": versions.get(i, "0.1.0")} for i in ids]}


def tool(res, name):
    return next(t for t in res.tools if t["name"] == name)


def test_without_artifact_component_is_null(bp):
    res = generate_tool_api(bp)
    assert res.ok
    assert {t["source"]["component"] for t in res.tools} == {None}
    assert check_tool_api(res.definition_set()) == []


def test_component_resolved_from_artifact(bp):
    art = artifact(bp, {"core.sales_order": "0.1.3"})
    res = generate_tool_api(bp, compiled=art)
    assert res.ok, [str(e) for e in res.errors]
    assert tool(res, "sales_order.create")["source"]["component"] == "core.sales_order@0.1.3"
    assert tool(res, "sales_order.transition")["source"]["component"] == "core.sales_order@0.1.3"
    assert tool(res, "report.run")["source"]["component"] is None  # platform tools implement no component
    assert check_tool_api(res.definition_set(), compiled=art) == []


def test_artifact_for_another_revision_or_blueprint_refused(bp):
    art = artifact(bp)
    art["blueprint"]["target"]["revision"] += 1
    res = generate_tool_api(bp, compiled=art)
    assert not res.ok and not res.tools and "TAPI-COMPILED-002" in codes(res.errors)
    art = artifact(bp)
    art["blueprint"]["id"] = "another-tenant-blueprint"
    assert "TAPI-COMPILED-002" in codes(generate_tool_api(bp, compiled=art).errors)


@pytest.mark.parametrize("rev", [True, 1.0])
def test_blueprint_revision_must_be_an_integer_to_match(bp, rev):
    """#650 partner review Low 2: True and 1.0 equal 1 in Python; they do not match artifact revision 1."""
    art = artifact(bp)
    bp["meta"]["revision"] = rev
    res = generate_tool_api(bp, compiled=art)
    assert not res.ok and "TAPI-COMPILED-002" in codes(res.errors)


def test_blueprint_without_id_never_matches_an_artifact(bp):
    """#650 partner review Low 3: a missing meta.id is refused when an artifact is given; the artifact's id must
    match the compiled-artifact schema pattern."""
    good = artifact(bp)
    del bp["meta"]["id"]
    assert "TAPI-COMPILED-002" in codes(generate_tool_api(bp, compiled=good).errors)  # well-formed artifact
    for bad_id in ("", None):
        art = copy.deepcopy(good)
        art["blueprint"]["id"] = bad_id
        res = generate_tool_api(bp, compiled=art)
        assert not res.ok and "TAPI-COMPILED-001" in codes(res.errors), bad_id
    assert generate_tool_api(bp).ok  # without an artifact the id is not needed
    bp2 = copy.deepcopy(bp)
    bp2["meta"]["id"] = "Bad_Id"
    art = artifact(bp2)
    assert "TAPI-COMPILED-001" in codes(generate_tool_api(bp2, compiled=art).errors)


def test_component_missing_from_artifact_refused(bp):
    art = artifact(bp)
    art["components"] = [c for c in art["components"] if c["id"] != "core.sales_order"]
    res = generate_tool_api(bp, compiled=art)
    assert not res.ok and "TAPI-COMPILED-002" in codes(res.errors)


def test_malformed_artifact_refused(bp):
    for mutate in (lambda a: a.pop("components"),
                   lambda a: a.__setitem__("components", "core.sales_order@0.1.0"),
                   lambda a: a["components"].append(copy.deepcopy(a["components"][0])),  # duplicate id
                   lambda a: a["components"][0].__setitem__("version", "^0.1"),  # a range, not a resolved version
                   lambda a: a["components"][0].__setitem__("id", "Core.X"),
                   lambda a: a.__setitem__("blueprint", None),
                   # #650 review finding 4: target.hash is required and well formed; no extra keys
                   lambda a: a["blueprint"]["target"].pop("hash"),
                   lambda a: a["blueprint"]["target"].__setitem__("hash", "sha256:XYZ"),
                   lambda a: a["blueprint"]["target"].__setitem__("extra", 1),
                   lambda a: a["blueprint"]["target"].__setitem__("revision", True),
                   lambda a: a["components"][0].__setitem__("extra", 1),
                   lambda a: a["components"][0].__setitem__("packageHash", "md5:00"),
                   # #650 review finding 5: a trailing newline is not a match
                   lambda a: a["components"][0].__setitem__("id", a["components"][0]["id"] + "\n"),
                   lambda a: a["components"][0].__setitem__("version", "0.1.0\n")):
        art = artifact(bp)
        mutate(art)
        res = generate_tool_api(bp, compiled=art)
        assert not res.ok and "TAPI-COMPILED-001" in codes(res.errors), art
    assert "TAPI-COMPILED-001" in codes(generate_tool_api(bp, compiled=["not", "an", "object"]).errors)
    art = artifact(bp)
    art["components"][0]["packageHash"] = "sha256:" + "a" * 64  # optional in the schema, accepted when well formed
    assert generate_tool_api(bp, compiled=art).ok


def test_checker_refuses_a_component_with_a_trailing_newline(bp):
    art = artifact(bp)
    d = generate_tool_api(bp, compiled=art).definition_set()
    for t in d["tools"]:
        if t["name"] == "customer.get":
            t["source"]["component"] += "\n"
    assert "TAPI-SOURCE-001" in codes(check_tool_api(d, compiled=art))


def test_checker_refuses_tampered_or_unverifiable_component(bp):
    art = artifact(bp)
    d = generate_tool_api(bp, compiled=art).definition_set()
    assert check_tool_api(d) and "TAPI-SOURCE-002" in codes(check_tool_api(d))  # no artifact: cannot verify
    other = artifact(bp, {"core.sales_order": "0.2.0"})
    assert "TAPI-SOURCE-002" in codes(check_tool_api(d, compiled=other))
    late = artifact(bp)
    late["blueprint"]["target"]["revision"] += 1
    assert "TAPI-SOURCE-002" in codes(check_tool_api(d, compiled=late))
    plain = generate_tool_api(bp).definition_set()
    for t in plain["tools"]:
        if t["name"] == "customer.get":
            t["source"]["component"] = "core.customer"  # a bare id is not a resolved version
    assert "TAPI-SOURCE-001" in codes(check_tool_api(plain))


def test_real_compiled_artifact_example_resolves():
    from toolapi.provenance import resolved_components
    art = json.loads((OPERATE.parents[1] / "contracts/examples/compiled-artifact-v0-1-add-field.json").read_text("utf-8"))
    resolved, issues = resolved_components(art, art["blueprint"]["id"], art["blueprint"]["target"]["revision"])
    assert issues == [] and resolved == {c["id"]: c["version"] for c in art["components"]}
    assert resolved_components(art, art["blueprint"]["id"], art["blueprint"]["base"]["revision"])[1]  # base, not target


def test_cli_compiled_option(bp, tmp_path):
    env = {"PYTHONPATH": str(OPERATE), "PATH": ""}
    art = tmp_path / "artifact.json"
    art.write_text(json.dumps(artifact(bp)))
    ok = subprocess.run([sys.executable, "-m", "toolapi", str(FIXTURE), "--compiled", str(art)], capture_output=True, env=env)
    assert ok.returncode == 0, ok.stderr
    assert "core.sales_order@0.1.0" in {t["source"]["component"] for t in json.loads(ok.stdout)["tools"]}
    bad = artifact(bp)
    bad["blueprint"]["target"]["revision"] += 1
    art.write_text(json.dumps(bad))
    r = subprocess.run([sys.executable, "-m", "toolapi", str(FIXTURE), "--compiled", str(art)], capture_output=True, env=env)
    assert r.returncode == 1 and r.stdout == b"" and b"TAPI-COMPILED-002" in r.stderr
