"""The compiler refuses a mapping that reaches a rigid engine field or whose concepts differ from the Blueprint's
binding (contracts/engine-mapping.md 0.3.0 rules 8 and 9, How a concept reaches the adapter; ADR-0121; BPL-062).

CMP-MAP-009: a Blueprint field lands on a rigid engine field, or on a record or row the rigid list does not know.
CMP-MAP-010: a mapping entry's concepts differ from the Blueprint's binding, or its records from the rigid list's.
CMP-MAP-011: a module setting the adapter writes reaches a rigid field or an unknown record.
"""
import copy
import json

import pytest

from compiler.mapping import check_mapping

import cmp_helpers as H

EX = H.REPO / "contracts" / "examples"
MOD_MAPPING = json.loads((EX / "engine-mapping-modules.json").read_text(encoding="utf-8"))
MOD_BP = json.loads((H.REPO / MOD_MAPPING["blueprintRef"]["fixture"]).read_text(encoding="utf-8"))
NEW = {"CMP-MAP-009", "CMP-MAP-010", "CMP-MAP-011"}


def _issues(mapping=None, bp=None, environment="sandbox", codes=NEW):
    mp = copy.deepcopy(MOD_MAPPING if mapping is None else mapping)
    issues = check_mapping(mp, copy.deepcopy(MOD_BP if bp is None else bp), {}, environment)
    return [(i.code, i.path) for i in issues if i.code in codes]


def _entry(m, name):
    return next(e for e in m["entities"] if e["blueprintEntity"] == name)


def _field(name, engine_field, **extra):
    return {"blueprintField": name, "blueprintType": "text", "engineField": engine_field, "engineType": "Data", **extra}


def _broken(change):
    m = copy.deepcopy(MOD_MAPPING)
    change(m)
    return m


def _activity_record(kind, **changes):
    def change(m):
        next(r for r in _entry(m, "crm_activity")["engineRecords"] if kind in r["activityTypes"]).update(changes)
    return change


def _bom_without_concepts(m):
    bom = _entry(m, "bom")
    bom["fields"] = [_field("bom_item", "rm_cost_as_per", blueprintType="string")]
    bom.pop("concepts")


def _with_engine_field(entity, engine_field):
    return lambda m: _entry(m, entity)["fields"][0].update(engineField=engine_field)


def _bom_child(m):
    m["entities"].append({
        "blueprintEntity": "bom_line", "engineDocType": "BOM Item", "kind": "child", "submittable": False,
        "ledgerEffect": "none", "parent": {"blueprintEntity": "bom", "relation": "lines", "engineField": "items"},
        "fields": [_field("price", "rate")]})


# --- the shipped examples ----------------------------------------------------------------------------------------

def test_the_modules_example_passes_the_new_checks():
    assert _issues() == []


def test_the_golden_path_still_compiles_for_sandbox():
    assert H.compile_fixture().ok


def test_the_production_inputs_resolve_the_golden_path_exception():
    bp, reg, mp = H.production_inputs()
    assert H.compile_blueprint(bp, reg, mp, environment="production").ok


# --- rule 8: rigid targets ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("change, where", [
    (_with_engine_field("work_order", "skip_transfer"), "/entities/{work_order}/fields/0"),
    (_with_engine_field("timesheet", "billing_rate"), "/entities/{timesheet}/fields/0"),
    (_bom_child, "/entities/{bom_line}/fields/0"),
    (lambda m: _entry(m, "timesheet")["fields"].append(_field(
        "rate", None, via={"engineDocType": "Timesheet Detail", "engineField": "billing_rate", "key": {}})),
     "/entities/{timesheet}/fields/-1"),
    (lambda m: _entry(m, "item")["fields"].append(_field(
        "account", None, via={"engineDocType": "Item Default", "engineField": "expense_account", "key": {}})),
     "/entities/{item}/fields/-1"),
    (lambda m: _entry(m, "work_order")["fields"].append(_field(
        "entry", None, via={"engineDocType": "Stock Entry", "engineField": "remarks", "key": {}})),
     "/entities/{work_order}/fields/-1"),
    (_activity_record("follow_up", engineDocType="Opportunity", fieldTargets={"subject": "currency", "due_at": None}),
     "/entities/{crm_activity}/engineRecords"),
    (_activity_record("note", engineDocType="Timesheet Detail",
                      asRowsOf={"engineDocTypes": ["Timesheet"], "engineField": "time_logs"},
                      fieldTargets={"subject": "billing_rate", "due_at": None}),
     "/entities/{crm_activity}/engineRecords"),
    (_activity_record("call", engineDocType="Project", fixedValues={"company": "x"}),
     "/entities/{crm_activity}/engineRecords"),
    (_bom_without_concepts, "/entities/{bom}/fields/0"),
    (lambda m: _entry(m, "item")["fields"][0].update(engineField="valuation_rate"), "/entities/{item}/fields/0"),
], ids=["engineField", "engineRow", "child_entry", "via_row", "via_item_row", "via_unknown_record",
        "fieldTargets", "fieldTargets_as_rows", "fixedValues", "no_concepts_marker", "bound_item_valuation_rate"])
def test_a_rigid_or_unknown_target_is_refused(change, where):
    bad = _broken(change)
    names = [e["blueprintEntity"] for e in bad["entities"]]
    name = where.split("{")[1].split("}")[0]
    i = names.index(name)
    prefix = f"/entities/{i}/"
    hits = [p for c, p in _issues(bad) if c == "CMP-MAP-009"]
    assert hits and all(p.startswith(prefix) for p in hits), hits


def test_an_unknown_record_on_a_concept_entry_is_refused():
    bad = _broken(lambda m: _entry(m, "customer").update(engineDocType="Journal Entry"))
    assert ("CMP-MAP-009" in {c for c, _ in _issues(bad)})


def test_a_target_off_a_concept_record_is_out_of_scope():
    """Rule 8 is keyed on concept records; the golden path's sales documents are not in the rigid list's scope."""
    golden = H.mapping()
    so = _entry(golden, "sales_order")
    assert so["engineDocType"] == "Sales Order"
    assert [i for i in check_mapping(golden, H.blueprint(), {}, "sandbox") if i.code in NEW] == []


# --- the golden-path exception: narrow, never for production, never once the item is bound -------------------------

def _golden_issues(mp=None, bp=None, environment="sandbox"):
    mp = H.mapping() if mp is None else mp
    return [(i.code, i.path) for i in check_mapping(mp, H.blueprint() if bp is None else bp, {}, environment)
            if i.code in NEW]


def _item_field(mp, name):
    item = _entry(mp, "item")
    return next(f for f in item["fields"] if f["blueprintField"] == name)


def test_the_golden_exception_is_refused_for_production():
    mp = H.mapping()
    mp["status"] = "verified"
    mp["engine"]["versionSet"] = H.blueprint()["meta"]["engineTarget"]["versionSet"]
    item = H.mapping()["entities"].index(_entry(H.mapping(), "item"))
    hits = _golden_issues(mp, environment="production")
    assert {c for c, _ in hits} == {"CMP-MAP-009"}
    item_fields = [f["blueprintField"] for f in H.mapping()["entities"][item]["fields"]]
    hit_fields = {item_fields[int(p.rsplit("/", 1)[1])] for _, p in hits}
    assert hit_fields == {"cost_price", "selling_price"}
    assert all(p.startswith(f"/entities/{item}/fields/") for _, p in hits)


@pytest.mark.parametrize("environment", ["staging", "", "Production", "dev"])
def test_the_golden_exception_is_refused_for_an_unexpected_environment(environment):
    hits = _golden_issues(H.mapping(), environment=environment)
    assert {c for c, _ in hits} == {"CMP-MAP-009"}


def test_the_golden_exception_is_refused_for_a_verified_sandbox_mapping():
    mp = H.mapping()
    mp["status"] = "verified"
    assert {c for c, _ in _golden_issues(mp)} == {"CMP-MAP-009"}


def test_the_golden_exception_is_refused_once_the_item_is_bound_to_manufacturing_item():
    bp = H.blueprint()
    bp["modules"] = {"manufacturing": {"entities": {"item": "item"}}}
    codes = {c for c, _ in _golden_issues(bp=bp)}
    assert "CMP-MAP-009" in codes and "CMP-MAP-010" in codes  # rigid target, and an entry without the concept


@pytest.mark.parametrize("field, change", [
    ("cost_price", {"engineField": "standard_rate"}),
    ("cost_price", {"engineField": "opening_stock"}),
    ("selling_price", {"via": {"engineDocType": "Item Price", "engineField": "currency", "key": {}}}),
    ("selling_price", {"via": {"engineDocType": "Stock Entry", "engineField": "remarks", "key": {}}}),
], ids=["other_valuation_field", "opening_stock", "other_item_price_field", "other_unknown_record"])
def test_the_golden_exception_does_not_widen(field, change):
    mp = H.mapping()
    _item_field(mp, field).update(change)
    assert "CMP-MAP-009" in {c for c, _ in _golden_issues(mp)}


def test_the_golden_exception_holds_for_the_exact_pair_only_on_its_own_entity():
    """The same two targets on another entity than the one the contract names are refused."""
    mp = H.mapping()
    item = _entry(mp, "item")
    item["blueprintEntity"] = "customer"  # same record and fields, but not the pinned item entity
    assert "CMP-MAP-009" in {c for c, _ in _golden_issues(mp)}


# --- concept binding -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("change_mapping, change_bp", [
    (lambda m: _entry(m, "lead")["concepts"].append("crm.opportunity"), None),
    (lambda m: _entry(m, "customer").update(concepts=["crm.contact"]), None),
    (None, lambda b: b["modules"]["crm"]["entities"].update(lead="contact")),
    (lambda m: m["entities"].remove(_entry(m, "lead")), None),
    (lambda m: _entry(m, "lead").update(engineDocType="Opportunity"), None),
    (lambda m: _entry(m, "crm_activity")["engineRecords"].pop(), None),
], ids=["extra_concept", "other_concept", "binding_moved", "bound_concept_unmapped", "wrong_record",
        "missing_record"])
def test_a_concept_that_differs_from_its_binding_is_refused(change_mapping, change_bp):
    mp = _broken(change_mapping) if change_mapping else copy.deepcopy(MOD_MAPPING)
    bp = copy.deepcopy(MOD_BP)
    if change_bp:
        change_bp(bp)
    assert "CMP-MAP-010" in {c for c, _ in _issues(mp, bp)}


def test_a_concept_with_no_record_in_the_rigid_list_is_refused():
    bad = _broken(lambda m: _entry(m, "lead").update(concepts=["crm.lead", "crm.quote"]))
    bp = copy.deepcopy(MOD_BP)
    bp["modules"]["crm"]["entities"]["quote"] = "lead"
    assert "CMP-MAP-010" in {c for c, _ in _issues(bad, bp)}


# --- rule 9: settings the adapter writes ---------------------------------------------------------------------------

@pytest.mark.parametrize("target, owned", [
    ({"engineDocType": "Work Order", "engineField": "skip_transfer"}, False),
    ({"engineDocType": "Item", "engineField": "valuation_rate"}, False),
    ({"engineDocType": "Timesheet Detail", "engineField": "is_billable"}, False),
    ({"engineDocType": "Stock Entry", "engineField": "remarks"}, False),
    ({"engineDocType": "Task", "engineField": "company"}, True),
], ids=["record", "item", "row", "unknown_record", "adapter_owned_rigid"])
def test_an_adapter_setting_on_a_rigid_or_unknown_target_is_refused(target, owned):
    def change(m):
        s = next(s for s in m["moduleSettings"] if s["setting"] == "projects.taskStatuses")
        s["engineTargets"].append({**target, **({"adapterOwned": True} if owned else {})})
    assert "CMP-MAP-011" in {c for c, _ in _issues(_broken(change))}


def test_the_new_checks_reach_compile_blueprint():
    """Wired into the compile gate, not only the helper: a bound golden item refuses the whole compile."""
    mp = H.mapping()
    _item_field(mp, "cost_price")["engineField"] = "standard_rate"
    assert "CMP-MAP-009" in H.codes(H.compile_fixture(mp=mp))


# --- review findings (Sonnet, round 1) -----------------------------------------------------------------------------

def test_a_via_to_a_rigid_field_from_an_out_of_scope_entry_is_refused():
    mp = H.mapping()
    so = _entry(mp, "sales_order")
    so["fields"][0] = {**so["fields"][0], "engineField": None,
                       "via": {"engineDocType": "Item", "engineField": "valuation_rate", "key": {}}}
    hits = [p for c, p in _golden_issues(mp) if c == "CMP-MAP-009"]
    assert hits == [f"/entities/{mp['entities'].index(so)}/fields/0"]


def test_a_via_key_on_a_rigid_field_is_refused():
    bad = _broken(lambda m: _entry(m, "item")["fields"].append(_field(
        "label", None, via={"engineDocType": "Item", "engineField": "description", "key": {"valuation_rate": "x"}})))
    assert "CMP-MAP-009" in {c for c, _ in _issues(bad)}


def test_the_golden_exception_does_not_cover_another_via_key():
    mp = H.mapping()
    _item_field(mp, "selling_price")["via"]["key"]["currency"] = "x"
    assert "CMP-MAP-009" in {c for c, _ in _golden_issues(mp)}


def test_an_entity_mapped_twice_is_refused():
    bad = _broken(lambda m: m["entities"].append(copy.deepcopy(_entry(m, "lead"))))
    assert ("CMP-MAP-009", f"/entities/{len(bad['entities']) - 1}/blueprintEntity") in _issues(bad)


def test_a_field_engine_field_on_a_multi_record_entry_is_refused():
    bad = _broken(lambda m: _entry(m, "crm_activity")["fields"][0].update(engineField="subject"))
    assert "CMP-MAP-009" in {c for c, _ in _issues(bad)}
