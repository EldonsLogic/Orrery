"""Contract tests for module steps (compiled artifact 0.5.0, engine-adapter.md 9.3 to 9.7, ADR-0187, BPL-061).

Schema only: what an artifact, `capabilities` and an export may say about a module. That the three samples are what the
Blueprint diff gives is checked in services/blueprint/tests/compiler/test_cmp_module_samples.py.
Run: python3 -m pytest contracts/tests -q (needs jsonschema).
"""
import copy
import hashlib
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

C = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((C / "compiled-artifact.schema.json").read_text(encoding="utf-8"))
DEFS = SCHEMA["$defs"]
V = Draft202012Validator(SCHEMA)
KINDS = {"module.enable", "module.configure", "module.disable"}
SAMPLES = ("enable", "configure", "disable")
OLDER = sorted(p.name for p in (C / "examples").glob("compiled-artifact-*.json") if "-v0-5-" not in p.name)
_REG = Registry().with_resources([(d["$id"], Resource.from_contents(d, default_specification=DRAFT202012)) for d in (
    json.loads(p.read_text(encoding="utf-8")) for p in sorted(C.rglob("*.schema.json"))) if "$id" in d])


def load(name):
    return json.loads((C / "examples" / name).read_text(encoding="utf-8"))


def sample(name):
    return load(f"compiled-artifact-v0-5-module-{name}.json")


def step(art, kind):
    return next(s for s in art["steps"] if s["kind"] == kind)


def refused(art):
    return not V.is_valid(art)


def adapter(name, ref):
    return Draft202012Validator({"$ref": f"urn:platform:contract:engine-adapter:{name}:0.1.0#/$defs/{ref}"}, registry=_REG)


# --- samples
@pytest.mark.parametrize("name", SAMPLES)
def test_the_module_samples_are_valid_and_sealed(name):
    art = sample(name)
    assert not list(V.iter_errors(art))
    for side in (art, art["inverse"]):
        body = {k: v for k, v in side.items() if k not in ("artifactId", "integrity")}
        text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        assert side["artifactSchema"] == "0.5.0"
        assert side["integrity"]["contentHash"] == "sha256:" + digest and side["artifactId"] == "art_" + digest[:32]


def test_the_samples_cover_the_three_kinds():
    assert {s["kind"] for n in SAMPLES for s in sample(n)["steps"]} == KINDS


@pytest.mark.parametrize("name", OLDER)
def test_every_older_sample_is_still_valid(name):
    assert not list(V.iter_errors(load(name)))


# --- versions and phases
@pytest.mark.parametrize("version", ["0.1.0", "0.2.0", "0.3.0", "0.4.0"])
@pytest.mark.parametrize("name", SAMPLES)
def test_an_older_version_carries_no_module_step(name, version):
    art = sample(name)
    for side in (art, art["inverse"]):
        side["artifactSchema"] = version
        if version in ("0.1.0", "0.2.0"):  # pre-binding: leave the module step as the only thing wrong
            for c in side["components"]:
                c.pop("certificationLevel"), c.pop("manifestDigest")
    assert refused(art)
    for side in (art, art["inverse"]):
        side["steps"] = [s for s in side["steps"] if s["kind"] not in KINDS]
    assert not refused(art)


def test_an_inverse_has_the_version_of_its_forward():
    art = sample("enable")
    art["inverse"]["steps"], art["inverse"]["artifactSchema"] = [], "0.4.0"
    assert refused(art)


@pytest.mark.parametrize("name", SAMPLES)
def test_a_module_step_has_one_phase(name):
    for phase in range(0, 23):
        art = sample(name)
        s = step(art, f"module.{name}")
        right = 14 if name == "disable" else 11
        s["phase"] = phase
        assert refused(art) is (phase != right), phase


def _table(name):
    """Phase rules of one table with the kinds they cover, as (rule text without its phase numbers, phases)."""
    out = []
    for rule in DEFS[name]["allOf"]:
        phases = []

        def strip(n):
            if isinstance(n, dict):
                if "phase" in n:
                    phases.append(n["phase"]["const"])
                return {k: strip(v) for k, v in n.items() if k != "phase"}
            return [strip(v) for v in n] if isinstance(n, list) else n
        out.append((json.dumps(strip(rule), sort_keys=True), tuple(phases)))
    return out


def test_the_0_5_0_table_is_the_0_4_0_table_with_two_phases_put_in():
    moved = {**{n: n for n in range(1, 11)}, 11: 12, 12: 13, **{n: n + 2 for n in range(13, 20)}}
    new = _table("phasesV3")
    own = [r for r in new if "module." in r[0]]
    assert [r for r in new if r not in own] == [(t, tuple(moved[p] for p in ps)) for t, ps in _table("phasesV2")]
    assert sorted(p for _, ps in own for p in ps) == [11, 14]


def test_every_step_kind_has_a_phase_in_0_5_0():
    named = json.dumps(DEFS["phasesV3"])
    assert not [k for k in DEFS["stepKind"]["enum"] if f'"{k}"' not in named]


# --- the step itself
@pytest.mark.parametrize("name,edit", [
    ("configure", lambda s: s["params"].pop("before")),
    ("configure", lambda s: s["params"].pop("after")),
    ("configure", lambda s: s["params"].update(property="/pipeline")),
    ("configure", lambda s: s["params"].update(definition=s["params"]["after"])),
    ("configure", lambda s: s["params"].update(after=None)),
    ("configure", lambda s: s["params"]["after"].update(apiKey="x")),
    ("enable", lambda s: s["params"].pop("definition")),
    ("enable", lambda s: s["params"].update(after={})),
    ("disable", lambda s: s["params"].pop("definition")),
    ("enable", lambda s: s.update(ddlImpact="none")),
    ("configure", lambda s: s.update(ddlImpact="none")),
    ("disable", lambda s: s.update(ddlImpact="additive")),
    ("configure", lambda s: s["subject"].update(kind="component")),
    ("configure", lambda s: s["subject"].update(parents=[{"kind": "module", "id": "crm"}])),
    ("configure", lambda s: s["subject"].update(id="manufacturing")),  # the pointer says crm
    ("configure", lambda s: s.update(pointer="/modules/crm/pipeline")),
    ("configure", lambda s: (s["subject"].update(id="payroll"), s.update(pointer="/modules/payroll"))),
    ("configure", lambda s: s.update(sourceOps=[]))])
def test_a_malformed_module_step_is_refused(name, edit):
    art = sample(name)
    edit(step(art, f"module.{name}"))
    assert refused(art)


def test_a_module_has_one_step_at_most():
    art = sample("disable")
    again = copy.deepcopy(art["steps"][0])
    again.update(seq=1, kind="module.enable", phase=11, ddlImpact="additive")  # on and off in one artifact
    art["steps"] = [again, {**art["steps"][0], "seq": 2}]
    assert refused(art)
    assert len(sample("enable")["steps"]) == 2 and not refused(sample("enable"))  # one each for two modules


def test_only_a_module_step_has_a_module_subject():
    art = load("compiled-artifact-v0-4-add-workflow-with-approvals.json")
    assert not refused(art)
    art["steps"][0]["subject"]["kind"] = "module"
    assert refused(art)


def test_a_change_that_cannot_be_undone_may_say_so():
    art = sample("configure")
    step(art, "module.configure")["reversible"] = False
    art["risk"]["irreversibleSteps"] = 1
    assert not refused(art)


@pytest.mark.parametrize("name", ["enable", "disable"])
@pytest.mark.parametrize("flag", ["touchesLedgerOrTax", "requiresTeamReview"])
def test_a_manufacturing_step_always_asks_for_team_review(name, flag):
    art = sample(name)
    assert any(s["pointer"] == "/modules/manufacturing" for s in art["steps"]) and art["risk"][flag] is True
    art["risk"][flag] = False
    assert refused(art)


def test_the_modules_named_here_are_modules_of_the_blueprint():
    """A module the Blueprint gains later stays refused here until it is given a ledger rule (ADR-0187)."""
    known = json.loads((C / "blueprint.schema.json").read_text(encoding="utf-8"))["$defs"]["modules"]["properties"]
    named = set(json.loads((C / "engine-adapter/export-config.schema.json").read_text(encoding="utf-8"))
                ["$defs"]["export"]["properties"]["sections"]["properties"]["modules"]["properties"])
    assert named == {"crm", "projects", "manufacturing", "marketing"} <= set(known)
    for key in named:
        assert f'"/modules/{key}"' in json.dumps(DEFS["step"])


# --- the adapter's side
@pytest.mark.parametrize("name", ["plan", "preview", "apply", "rollback"])
def test_the_four_requests_take_the_current_artifact(name):
    text = (C / f"engine-adapter/{name}.schema.json").read_text(encoding="utf-8")
    assert f'"{SCHEMA["$id"]}"' in text and SCHEMA["$id"].endswith(":0.5.0") and SCHEMA["version"] == "0.5.0"


def _caps(versions, features, exported):
    return {"adapterId": "change_engine", "adapterVersion": "0.1.0", "contractVersions": ["0.5.0"],
            "artifactSchemaVersions": versions, "versionSets": ["set-example"],
            "stepKinds": [{"kind": "module.enable", "support": "supported"}],
            "limits": {"maxRequestBytes": 1, "maxStepsPerArtifact": 1, "maxMembersPerSync": 1, "planTokenTtlSeconds": 1},
            "exportedProperties": exported, "idempotencyRetentionSeconds": 2592000,
            "features": {"signatureVerification": False, "previewPredictsExport": True, **features}}


@pytest.mark.parametrize("versions,features,exported,ok", [
    (["0.5.0"], {"splitLinkCycles": True}, {"module": ["component"]}, True),
    (["0.5.0"], {"splitLinkCycles": True}, {}, False),
    (["0.5.0"], {}, {"module": ["component"]}, False),
    (["0.5.0"], {"splitLinkCycles": False}, {"module": ["component"]}, False),
    (["0.4.0"], {}, {}, False), (["0.4.0"], {"splitLinkCycles": True}, {}, True), (["0.3.0"], {}, {}, True)])
def test_capabilities_that_list_0_5_0_say_what_they_keep_of_a_module(versions, features, exported, ok):
    assert adapter("capabilities", "capabilities").is_valid(_caps(versions, features, exported)) is ok


@pytest.mark.parametrize("modules,ok", [
    (None, True), ({"crm": {"component": "crm.core"}}, True), ({}, False), ([], False), ({"crm": []}, False),
    ({"payroll": {}}, False)])
def test_an_export_holds_active_modules_by_key(modules, ok):
    doc = {"exportSchema": "0.1.0", "engineTarget": {"adapter": "change_engine", "versionSet": "set-example"},
           "blueprintId": None, "revision": None,
           "sections": {"settings": {}, **{k: [] for k in ("components", "locations", "entities", "roles", "workflows",
                                                           "approvals", "reports")}}}
    if modules is not None:
        doc["sections"]["modules"] = copy.deepcopy(modules)
    assert adapter("export-config", "export").is_valid(doc) is ok
