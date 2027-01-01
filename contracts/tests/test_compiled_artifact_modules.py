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
WITH_ENTITIES = "enable-new-entities"  # a module switched on together with the entities it binds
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
@pytest.mark.parametrize("name", (*SAMPLES, WITH_ENTITIES))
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


@pytest.mark.parametrize("name", ["certificationLevel", "manifestDigest"])
def test_0_5_0_binds_every_component_to_its_certification(name):
    for side in ("forward", "inverse"):
        art = sample("configure")
        (art if side == "forward" else art["inverse"])["components"][0].pop(name)
        assert refused(art), side


def test_0_5_0_may_carry_a_derived_reorder():
    art = sample("configure")
    art["steps"].insert(0, {
        "seq": 1, "phase": 6, "kind": "field.reorder", "pointer": "/entities/task/fields", "impact": "config",
        "subject": {"kind": "field", "id": "fields", "parents": [{"kind": "entity", "id": "task"}]}, "ddlImpact": "none",
        "reversible": True, "params": {"order": ["a", "b"], "previousOrder": ["b", "a"]}, "sourceOps": [],
        "derivedFrom": ["/entities/task/fields/a"]})
    assert not refused(art)


# --- the undo mirrors the forward part (9.6)
def _undo_kind(art, kind):
    s = art["inverse"]["steps"][0]
    s.update(kind=kind, phase=11 if kind == "module.enable" else 14,
             ddlImpact="additive" if kind == "module.enable" else "none")


@pytest.mark.parametrize("name,edit", [
    *((n, lambda a: a["inverse"].update(steps=[])) for n in SAMPLES),
    ("enable", lambda a: _undo_kind(a, "module.enable")),
    ("disable", lambda a: _undo_kind(a, "module.disable")),
    ("enable", lambda a: a["inverse"]["steps"].pop()),  # two switched on, one undone
    ("enable", lambda a: a["steps"].pop())])  # the undo touches a module the forward part does not
def test_an_undo_that_does_not_mirror_the_modules_is_refused(name, edit):
    art = sample(name)
    edit(art)
    assert refused(art)


@pytest.mark.parametrize("key", ["crm", "projects", "manufacturing", "marketing"])
def test_the_undo_mirror_holds_for_each_module(key):
    art = sample("configure")
    for side in (art, art["inverse"]):
        s = side["steps"][0]
        s["subject"]["id"], s["pointer"] = key, f"/modules/{key}"
        side["risk"].update(touchesLedgerOrTax=True, requiresTeamReview=True)
    assert not refused(art)
    art["inverse"]["steps"] = []
    assert refused(art)


# --- concept of a new entity (9.3)
def test_a_new_entity_says_which_concepts_it_is_bound_to():
    art = sample(WITH_ENTITIES)
    adds = {s["subject"]["id"]: s["params"].get("concepts") for s in art["steps"] if s["kind"] == "entity.add"}
    assert adds == {"project": ["projects.project"], "task": ["projects.task"], "timesheet": ["projects.timesheet"]}
    on = step(art, "module.enable")
    assert on["seq"] > max(s["seq"] for s in art["steps"] if s["kind"] == "entity.add")


@pytest.mark.parametrize("concepts", [[], ["payroll.run"], ["projects"], ["projects.Task"], "projects.task",
                                      ["projects.task", "projects.task"]])
def test_a_malformed_concept_list_is_refused(concepts):
    art = sample(WITH_ENTITIES)
    step(art, "entity.add")["params"]["concepts"] = concepts
    assert refused(art)


def test_only_entity_add_in_0_5_0_carries_concepts():
    art = sample("configure")
    step(art, "module.configure")["params"]["concepts"] = ["crm.lead"]
    assert refused(art)
    old = load("compiled-artifact-v0-4-initial-build.json")
    assert not refused(old)
    step(old, "entity.add")["params"]["concepts"] = ["crm.customer"]
    assert refused(old)


# --- the module node is tenant data
@pytest.mark.parametrize("value", [
    {"deep": [{"apiKey": "x"}]}, {"deep": {"tenantId": "t_beta"}}, {"deep": {"tenant_id": "t_beta"}},
    {"deep": ["https://user:pass@example.com/x"]}, {"deep": "see https://user@example.com"}, {"deep": "x" * 20001}])
def test_no_secret_tenant_or_login_url_at_any_depth_of_a_module(value):
    for name, key in (("enable", "definition"), ("configure", "before"), ("configure", "after"), ("disable", "definition")):
        art = sample(name)
        step(art, f"module.{name}")["params"][key].update(value)
        assert refused(art), (name, key)


def test_a_very_deep_module_node_is_refused_and_does_not_break_the_validator():
    for depth, ok in ((13, True), (14, False), (400, False)):
        art, value = sample("enable"), {}
        for _ in range(depth):
            value = {"a": value}
        step(art, "module.enable")["params"]["definition"]["deep"] = value
        assert refused(art) is not ok, depth


def test_every_module_of_the_example_blueprint_fits_in_a_step():
    for key, node in load("blueprint-modules-minimal.json")["modules"].items():
        art = sample("configure")
        for side in (art, art["inverse"]):
            s = side["steps"][0]
            s["subject"]["id"], s["pointer"], s["params"] = key, f"/modules/{key}", {"before": node, "after": node}
            side["risk"].update(touchesLedgerOrTax=True, requiresTeamReview=True)
        assert not list(V.iter_errors(art)), key


def test_ordinary_links_and_long_text_stay_allowed_in_a_module():
    art = sample("enable")
    step(art, "module.enable")["params"]["definition"].update(a="https://example.com/@us?mail=a@example.com", b="x" * 20000)
    assert not refused(art)


@pytest.mark.parametrize("version", ["0.1.0", "0.3.0", "0.4.0", "0.5.0"])
@pytest.mark.parametrize("prop", ["/modules", "/modules/crm", "/modules/crm/pipeline"])
def test_a_module_change_cannot_travel_as_a_component_setting(version, prop):
    name = {"0.1.0": "compiled-artifact-v0-1-add-field.json", "0.3.0": "compiled-artifact-v0-3-add-field.json",
            "0.4.0": "compiled-artifact-v0-4-add-workflow-with-approvals.json"}.get(version)
    art = load(name) if name else sample("configure")
    s = {"seq": 1, "phase": 2, "kind": "component.configure", "impact": "config", "pointer": "/components/crm.core",
         "subject": {"kind": "component", "id": "crm.core", "parents": []}, "ddlImpact": "none", "reversible": True,
         "params": {"property": "/parameters/x", "after": {}}, "sourceOps": ["/components/crm.core/parameters/x"]}
    art["steps"].insert(0, s)
    assert art["artifactSchema"] == version and not refused(art)
    s["params"]["property"] = prop
    assert refused(art)
    s["params"]["property"], s["pointer"] = "/parameters/x", prop
    assert refused(art)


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


@pytest.mark.parametrize("key", ["before", "after"])
@pytest.mark.parametrize("money", [{"timesheets": {"billable": True}}, {"timesheets": {"invoicingComponent": "core.sales"}}])
def test_projects_that_bill_hours_ask_for_team_review(key, money):
    art = sample("configure")
    for side in (art, art["inverse"]):  # the same change on projects instead of crm
        s = side["steps"][0]
        s["subject"]["id"], s["pointer"] = "projects", "/modules/projects"
    assert not refused(art)
    step(art, "module.configure")["params"][key].update(money)
    assert refused(art)
    art["risk"].update(touchesLedgerOrTax=True, requiresTeamReview=True)
    assert not refused(art)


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


KEPT = ["component", "entities", "roles"]


def _caps(versions, features, exported):
    return {"adapterId": "change_engine", "adapterVersion": "0.1.0", "contractVersions": ["0.5.0"],
            "artifactSchemaVersions": versions, "versionSets": ["set-example"],
            "stepKinds": [{"kind": "module.enable", "support": "supported"}],
            "limits": {"maxRequestBytes": 1, "maxStepsPerArtifact": 1, "maxMembersPerSync": 1, "planTokenTtlSeconds": 1},
            "exportedProperties": exported, "idempotencyRetentionSeconds": 2592000,
            "features": {"signatureVerification": False, "previewPredictsExport": True, **features}}


@pytest.mark.parametrize("versions,features,exported,ok", [
    (["0.5.0"], {"splitLinkCycles": True}, {"module": KEPT}, True),
    (["0.5.0"], {"splitLinkCycles": True}, {"module": []}, False),
    (["0.5.0"], {"splitLinkCycles": True}, {"module": ["component"]}, False),
    (["0.5.0"], {"splitLinkCycles": True}, {"module": [*KEPT, "provenance"]}, False),
    (["0.5.0"], {"splitLinkCycles": True}, {}, False),
    (["0.5.0"], {}, {"module": KEPT}, False),
    (["0.5.0"], {"splitLinkCycles": False}, {"module": KEPT}, False),
    (["0.4.0"], {}, {}, False), (["0.4.0"], {"splitLinkCycles": True}, {}, True), (["0.3.0"], {}, {}, True)])
def test_capabilities_that_list_0_5_0_say_what_they_keep_of_a_module(versions, features, exported, ok):
    assert adapter("capabilities", "capabilities").is_valid(_caps(versions, features, exported)) is ok


@pytest.mark.parametrize("modules,ok", [
    (None, True), ({"crm": {"component": "crm.core"}}, True), ({}, False), ([], False), ({"crm": {}}, False),
    ({"crm": {"component": "crm.core", "provenance": {"source": "owner"}}}, False),
    ({"marketing": {"emailTemplates": [{"id": "a", "provenance": {}}]}}, False), ({"crm": []}, False),
    ({"payroll": {}}, False)])
def test_an_export_holds_active_modules_by_key(modules, ok):
    doc = {"exportSchema": "0.1.0", "engineTarget": {"adapter": "change_engine", "versionSet": "set-example"},
           "blueprintId": None, "revision": None,
           "sections": {"settings": {}, **{k: [] for k in ("components", "locations", "entities", "roles", "workflows",
                                                           "approvals", "reports")}}}
    if modules is not None:
        doc["sections"]["modules"] = copy.deepcopy(modules)
    assert adapter("export-config", "export").is_valid(doc) is ok


# --- documents that stay after an undo (engine-adapter.md 5.6.6)
KEPT_SAMPLE = "engine-adapter-apply-compensated-kept-documents.json"


@pytest.mark.parametrize("name", ["apply", "rollback"])
def test_the_sample_of_an_undone_switch_on_counts_the_documents_that_stay(name):
    answer, art = load(KEPT_SAMPLE), sample("enable")
    whole = Draft202012Validator({"$ref": f"urn:platform:contract:engine-adapter:{name}:0.1.0"}, registry=_REG)
    answer["result"]["operation"] = name
    assert not list(whole.iter_errors(answer))
    out = answer["result"]
    assert out["artifactId"] == art["artifactId"] and out["site"]["applied"]["revision"] == art["blueprint"]["base"]
    assert out["keptDocuments"] == {"manufacturing": 2, "projects": 1}


@pytest.mark.parametrize("kept,ok", [
    ({"manufacturing": 1}, True),
    ({"crm": 1, "manufacturing": 2500, "marketing": 1, "projects": 7}, True),
    ({}, False),  # nothing stays: the field is left out
    ({"manufacturing": 0}, False),
    ({"manufacturing": -1}, False),
    ({"manufacturing": "2"}, False),
    ({"stock": 1}, False),
    # a number for each module, and no place for an id, a title or a name
    ({"manufacturing": ["MFG-WO-2026-00001"]}, False),
    ({"manufacturing": {"count": 1, "ids": ["Huda-Ali"]}}, False),
    ({"manufacturing": 1, "documents": [{"id": "doc_1"}]}, False),
])
def test_what_stays_is_counted_by_module_and_not_named(kept, ok):
    out = load(KEPT_SAMPLE)["result"]
    out["keptDocuments"] = kept
    assert adapter("apply", "outcome").is_valid(out) is ok


@pytest.mark.parametrize("status,ok", [("compensated", True), ("recovery_required", True), ("in_progress", False), ("applied", True),
                                       ("already_applied", False), ("rejected", False), ("failed_clean", False)])
def test_only_a_run_that_came_to_its_end_counts_documents(status, ok):
    out = load(KEPT_SAMPLE)["result"]
    out["status"] = status
    if status in ("in_progress", "applied", "already_applied"):
        del out["error"]
    assert adapter("apply", "outcome").is_valid(out) is ok
    del out["keptDocuments"]
    assert adapter("apply", "outcome").is_valid(out)


# --- the ranges of a member's roles (engine-adapter.md 5.9, ADR-0039 item 24)
CONFLICT = {"memberRef": "m_bbbbbbbb", "entities": ["customer", "sales_order"]}


@pytest.mark.parametrize("change,ok", [
    ({}, True),
    ({"retryable": True}, False),
    ({"details": {"fields": ["/members/roleIds"]}}, False),  # it does not say who
    ({"details": {"conflicts": []}}, False),
    ({"details": {"conflicts": [{"memberRef": "m_bbbbbbbb"}]}}, False),
    ({"details": {"conflicts": [{"memberRef": "m_bbbbbbbb", "entities": []}]}}, False),
    ({"details": {"conflicts": [{**CONFLICT, "memberRef": "huda@example.test"}]}}, False),
    ({"details": {"conflicts": [{**CONFLICT, "displayName": "Huda"}]}}, False),
    ({"details": {"conflicts": [{**CONFLICT, "entities": ["Sales Order"]}]}}, False),
    ({"code": "unknown_role", "messageKey": "errors.adapter.unknown_role"}, False),  # no other code names members
])
def test_scope_conflict_names_the_members_and_a_retry_does_not_mend_it(change, ok):
    error = Draft202012Validator({"$ref": "urn:platform:contract:engine-adapter:error:0.1.0"}, registry=_REG)
    body = {"code": "scope_conflict", "messageKey": "errors.adapter.scope_conflict", "retryable": False,
            "details": {"fields": ["/members/roleIds"], "conflicts": [CONFLICT]}, **change}
    assert error.is_valid(body) is ok
    assert adapter("sync-members", "response").is_valid({"ok": False, "auditId": "aud_example00000001", "error": body}) is ok


def test_every_error_code_has_a_row_in_the_table_and_the_table_no_other():
    schema = json.loads((C / "engine-adapter/error.schema.json").read_text(encoding="utf-8"))
    text = (C / "engine-adapter.md").read_text(encoding="utf-8")
    rows = [line.split("|") for line in text[text.index("| Code | When | Retryable |"):].split("\n\n")[0].splitlines()[2:]]
    table = {r[1].strip(" `"): r[-2].strip() for r in rows}
    assert set(table) == set(schema["properties"]["code"]["enum"])
    assert table["scope_conflict"] == "no"


# --- why a role step waits for a module (engine-adapter.md 5.6.6)
OFF = {"role": "sales_rep", "entity": "crm_activity", "module": "crm"}


@pytest.mark.parametrize("more,ok", [
    ({"reasonCode": "module_off", "moduleOff": [OFF]}, True),
    ({"reasonCode": "module_off", "moduleOff": [OFF, {**OFF, "entity": "bom", "module": "manufacturing"}]}, True),
    ({"reasonCode": "module_off"}, False),  # the code alone does not tell a person what to do
    ({"reasonCode": "module_off", "moduleOff": []}, False),
    ({"reasonCode": "module_off", "moduleOff": [OFF], "disposition": "gated"}, False),
    ({"reasonCode": "module_off", "moduleOff": [{k: v for k, v in OFF.items() if k != "role"}]}, False),
    ({"reasonCode": "module_off", "moduleOff": [{k: v for k, v in OFF.items() if k != "entity"}]}, False),
    ({"reasonCode": "module_off", "moduleOff": [{k: v for k, v in OFF.items() if k != "module"}]}, False),
    ({"reasonCode": "module_off", "moduleOff": [{**OFF, "note": "x"}]}, False),
    ({"reasonCode": "module_off", "moduleOff": [{**OFF, "entity": "CRM Activity"}]}, False),
    ({"reasonCode": "module_off", "moduleOff": [{**OFF, "module": "stock"}]}, False),
    ({"reasonCode": "unsupported_value_type", "moduleOff": [OFF]}, False),
    ({"moduleOff": [OFF], "disposition": "ok"}, False),
    ({"reasonCode": "unsupported_value_type"}, True),
])
def test_a_step_that_waits_for_a_module_names_role_entity_and_module(more, ok):
    assert adapter("plan", "plan").is_valid(_plan(more)) is ok


def _plan(step, **more):
    return {"planToken": "pln_example000000000001", "artifactId": sample("enable")["artifactId"], "siteConfigHash": "sha256:" + "0" * 64,
            "verdict": "rejected", "steps": [{"seq": 1, "disposition": "blocked", "ddlImpact": "none", **step}],
            "storage": {"additive": 0, "semantic": 0, "statementCount": 0}, "evidenceRef": "evd_example01", "expiresInSeconds": 900, **more}


@pytest.mark.parametrize("more,ok", [
    ({}, True), ({"carriedOutBy": "rollback"}, True), ({"carriedOutBy": "apply"}, True), ({"carriedOutBy": "plan"}, False), ({"carriedOutBy": None}, False),
    ({"cannotBeUndone": True}, True), ({"cannotBeUndone": False}, False),  # what is not said is not denied: an older answer never has it
    ({"undoneBy": "rollback"}, False),
])
def test_a_plan_says_who_carries_it_out_and_that_it_cannot_be_undone(more, ok):
    assert adapter("plan", "plan").is_valid(_plan({"reasonCode": "undo_not_current"}, **more)) is ok


def test_the_sample_plan_of_a_stored_undo_stands_for_a_rollback():
    answer, art = load("engine-adapter-plan-stored-undo.json"), sample("enable")
    assert not list(Draft202012Validator({"$ref": "urn:platform:contract:engine-adapter:plan:0.1.0"}, registry=_REG).iter_errors(answer))
    out = answer["result"]
    assert out["artifactId"] == art["inverse"]["artifactId"] and out["carriedOutBy"] == "rollback"
    assert [s["seq"] for s in out["steps"]] == [s["seq"] for s in art["inverse"]["steps"]] and out["verdict"] == "needs_gate_approval"


def test_the_plan_reason_codes_of_the_text_are_those_of_the_schema():
    codes = json.loads((C / "engine-adapter/plan.schema.json").read_text(encoding="utf-8"))["$defs"]["reasonCode"]["enum"]
    text = (C / "engine-adapter.md").read_text(encoding="utf-8")
    line = text[text.index("### 5.4 Plan reason codes"):].splitlines()[1]
    assert {c for c in codes if f"`{c}`" in line} == set(codes) and {"module_off", "undo_not_current"} <= set(codes)
