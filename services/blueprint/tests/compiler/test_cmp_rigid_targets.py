"""The compiler refuses a mapping that reaches a rigid engine field or whose concepts differ from the Blueprint's
binding (contracts/engine-mapping.md 0.4.0 rules 8 to 10, How a concept reaches the adapter; ADR-0121; BPL-062).

CMP-MAP-009: a Blueprint field lands on a rigid engine field, or on a record or row the rigid list does not know.
CMP-MAP-010: a mapping entry's concepts differ from the Blueprint's binding, or its records from the rigid list's.
CMP-MAP-011: a module setting the adapter writes reaches a rigid field or an unknown record.
"""
import copy
import json

import pytest

from compiler.components import resolve_components
from compiler.mapping import check_mapping
from compiler.rigid import setting_exists

import cmp_helpers as H
import module_samples as M

EX = H.REPO / "contracts" / "examples"
MOD_MAPPING = json.loads((EX / "engine-mapping-modules.json").read_text(encoding="utf-8"))
MOD_BP = json.loads((H.REPO / MOD_MAPPING["blueprintRef"]["fixture"]).read_text(encoding="utf-8"))
RESOLVED = resolve_components(MOD_BP, H.registry(M.manifests()), "sandbox")[0]  # each module's component is there
NEW = {"CMP-MAP-009", "CMP-MAP-010", "CMP-MAP-011"}


def _issues(mapping=None, bp=None, environment="sandbox", codes=NEW):
    mp = copy.deepcopy(MOD_MAPPING if mapping is None else mapping)
    issues = check_mapping(mp, copy.deepcopy(MOD_BP if bp is None else bp), RESOLVED, environment)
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


# --- review findings (Fable, round 1, PR #747) ----------------------------------------------------------------------

def _hits(issues, code="CMP-MAP-009"):
    return [p for c, p in issues if c == code]


def _child(name, parent, table, record, fields, kind="child"):
    return {"blueprintEntity": name, "engineDocType": record, "kind": kind, "submittable": False, "ledgerEffect": "none",
            "parent": {"blueprintEntity": parent, "relation": "lines", "engineField": table}, "fields": fields}


def _master(name, record, fields):
    return {"blueprintEntity": name, "engineDocType": record, "kind": "master", "submittable": False,
            "ledgerEffect": "none", "fields": fields}


def _at(mp, name):
    return f"/entities/{[e['blueprintEntity'] for e in mp['entities']].index(name)}/"


def test_h2_a_known_row_type_is_checked_under_a_parent_the_list_does_not_know():
    """Supplier `accounts` -> Party Account `account`, and Item Group `item_defaults` -> Item Default."""
    mp = H.mapping()
    _entry(mp, "customer")["engineDocType"] = "Supplier"
    mp["entities"] += [_child("supplier_account", "customer", "accounts", "Party Account", [_field("account", "account")]),
                       _master("item_group", "Item Group", [_field("group_name", "item_group_name")]),
                       _child("group_default", "item_group", "item_defaults", "Item Default",
                              [_field("account", "expense_account")])]
    hits = _hits(_golden_issues(mp))
    assert hits == [_at(mp, "supplier_account") + "fields/0", _at(mp, "group_default") + "fields/0"]


@pytest.mark.parametrize("change", [
    _activity_record("note", asRowsOf={"engineDocTypes": ["Item"], "engineField": "notes"},
                     fieldTargets={"subject": "expense_account", "due_at": None}),
    lambda m: _entry(m, "timesheet")["fields"][0].update(engineRow="CRM Note", engineField="billing_rate"),
], ids=["note_rows_of_item", "timesheet_row_labelled_crm_note"])
def test_h3_a_wrong_row_label_does_not_hide_a_rigid_field(change):
    hits = _hits(_issues(_broken(change)))
    assert hits, hits


def test_h3_a_wrong_row_label_on_an_out_of_scope_parent_is_refused():
    mp = H.mapping()
    mp["entities"].append(_child("customer_note", "customer", "notes", "CRM Note", [_field("account", "account")]))
    assert _hits(_golden_issues(mp)) == [_at(mp, "customer_note") + "fields/0"]
    msgs = [i.message for i in check_mapping(mp, H.blueprint(), {}, "sandbox") if i.code == "CMP-MAP-009"]
    assert "a rigid engine field (Customer/CRM Note.account)" in msgs[0]  # rigid in a Customer row, whatever the label


def test_h3_an_unlisted_row_label_under_a_known_record_is_refused_in_scope():
    bad = _broken(lambda m: _entry(m, "timesheet")["fields"][0].update(engineRow="Timesheet Line"))
    assert _hits(_issues(bad)) == [_at(bad, "timesheet") + "fields/0"]


def _via(record, field="description"):
    return {"engineField": None, "via": {"engineDocType": record, "engineField": field, "key": {}}}


@pytest.mark.parametrize("change", [
    {"engineField": "Grand_Total"},
    {"engineField": "item_defaults.expense_account"},
    {"engineField": "grand_total "},
    {"engineField": "grand_total\n"},
    _via("item"),
    _via("Item\u200b"),
    _via(" Item Default"),
    _via("Item  Default"),
    _via("Stock\u200bEntry"),
    _via("Item", "Valuation_Rate"),
], ids=["capitalised_field", "dotted_field", "trailing_space", "trailing_newline", "lower_case_record", "hidden_char", "leading_space",
        "double_space", "hidden_char_unlisted_record", "capitalised_via_field"])
def test_m1_other_spellings_are_refused_from_an_out_of_scope_entry(change):
    mp = H.mapping()
    _entry(mp, "sales_order")["fields"][0].update(change)
    assert _hits(_golden_issues(mp)) == [_at(mp, "sales_order") + "fields/0"]


def test_m1_a_record_name_that_differs_only_in_case_is_refused_on_an_unbound_entry():
    mp = H.mapping()
    _entry(mp, "item")["engineDocType"] = "item"
    assert _hits(_golden_issues(mp))


@pytest.mark.parametrize("setting, target", [
    ("projects.taskStatuses", {"engineDocType": "Task", "engineField": "Status"}),
    ("projects.taskStatuses", {"engineDocType": "task", "engineField": "status"}),
    ("projects.taskStatuses", {"engineDocType": "Customer", "engineField": "default_price_list\n"}),
    ("manufacturing.bom.multiLevel", {"engineDocType": "work order", "engineField": "use_multi_level_bom"}),
], ids=["field", "record", "trailing_newline", "record_from_certified_component"])
def test_m1_a_setting_with_another_spelling_is_refused(setting, target):
    bad = _broken(lambda m: next(s for s in m["moduleSettings"] if s["setting"] == setting)
                  ["engineTargets"].append(target))
    assert _hits(_issues(bad), "CMP-MAP-011")


def test_m2_a_rigid_table_field_is_a_target():
    def change(m):
        m["entities"].append(_child("item_default", "item", "item_defaults", "Item Default",
                                    [_field("warehouse", "default_warehouse")]))
        _entry(m, "item")["engineRows"] = [{"engineDocType": "Item Tax", "engineField": "taxes"}]
        _activity_record("note", asRowsOf={"engineDocTypes": ["Customer"], "engineField": "accounts"})(m)
    bad = _broken(change)
    hits = _hits(_issues(bad))
    note = next(k for k, r in enumerate(_entry(bad, "crm_activity")["engineRecords"]) if "note" in r["activityTypes"])
    assert _at(bad, "item_default") + "parent/engineField" in hits
    assert _at(bad, "item") + "engineRows/0/engineField" in hits
    assert _at(bad, "crm_activity") + f"engineRecords/{note}/asRowsOf/engineField" in hits


@pytest.mark.parametrize("change, where", [
    (lambda m: _entry(m, "sales_order_line")["parent"].update(blueprintEntity="order"), "parent/blueprintEntity"),
    (lambda m: _entry(m, "sales_order_line").pop("parent"), "kind"),
], ids=["parent_without_entry", "child_without_parent"])
def test_m3_a_child_must_hang_off_a_mapped_parent(change, where):
    mp = H.mapping()
    change(mp)
    assert _at(mp, "sales_order_line") + where in _hits(_golden_issues(mp))


# M4: one test per scope and exception guard.

def _unknown_customer(drop_concepts=False, drop_binding=False):
    mp = _broken(lambda m: _entry(m, "customer").update(engineDocType="Journal Entry"))
    if drop_concepts:
        _entry(mp, "customer").pop("concepts")
    bp = copy.deepcopy(MOD_BP)
    if drop_binding:
        bp["modules"]["crm"]["entities"].pop("customer")
    return _hits(_issues(mp, bp))


def test_m4_scope_by_concepts_alone():
    assert _unknown_customer(drop_binding=True)


def test_m4_scope_by_binding_alone():
    assert _unknown_customer(drop_concepts=True)


def test_m4_scope_by_concept_record_alone():
    mp = _broken(lambda m: _entry(m, "lead").pop("concepts"))
    _entry(mp, "lead")["fields"][0]["engineRow"] = "Lead Line"
    bp = copy.deepcopy(MOD_BP)
    bp["modules"]["crm"]["entities"].pop("lead")
    assert _hits(_issues(mp, bp)) == [_at(mp, "lead") + "fields/0"]


def test_m4_scope_through_the_parent():
    bad = _broken(lambda m: m["entities"].append(_child("bom_line", "bom", "items", "BOM Line", [_field("qty", "qty")])))
    assert _hits(_issues(bad)) == [_at(bad, "bom_line") + "fields/0"]


def test_m4_a_safe_field_of_a_listed_row_passes():
    bad = _broken(lambda m: m["entities"].append(_child("bom_line", "bom", "items", "BOM Item", [_field("qty", "qty")])))
    assert _issues(bad) == []


def test_m4_a_child_of_a_multi_record_entry_has_no_single_record():
    bad = _broken(lambda m: m["entities"].append(
        _child("note_line", "crm_activity", "notes", "CRM Note", [_field("note", "note")])))
    at = _at(bad, "note_line")
    assert _hits(_issues(bad)) == [at + "parent/engineField", at + "fields/0"]


@pytest.mark.parametrize("change", [
    lambda e: e.update(concepts=["manufacturing.item"]),
    lambda e: e.update(parent={"blueprintEntity": "customer", "relation": "items", "engineField": "items"}),
], ids=["concepts", "parent"])
def test_m4_the_golden_exception_needs_no_concepts_and_no_parent(change):
    mp = H.mapping()
    change(_entry(mp, "item"))
    j = _entry(mp, "item")["fields"].index(_item_field(mp, "selling_price"))
    assert _at(mp, "item") + f"fields/{j}" in _hits(_golden_issues(mp))


def test_m4_as_rows_of_reaches_the_parent_record():
    bad = _broken(_activity_record("note", asRowsOf={"engineDocTypes": ["Customer"], "engineField": "notes"},
                                   fieldTargets={"subject": "advance_account", "due_at": None}))
    assert _hits(_issues(bad))


@pytest.mark.parametrize("fm", [
    {"engineField": None, "via": {"engineDocType": "Item Default", "engineField": "expense_account", "key": {}}},
    {"engineRow": "Item", "engineField": "valuation_rate"},
], ids=["row_type_through_its_parents", "row_label_that_is_a_listed_record"])
def test_m4_a_rigid_row_field_is_refused_from_an_out_of_scope_entry(fm):
    mp = H.mapping()
    _entry(mp, "sales_order")["fields"][0].update(fm)
    assert _hits(_golden_issues(mp)) == [_at(mp, "sales_order") + "fields/0"]


@pytest.mark.parametrize("target", [
    {"engineDocType": "Stock Entry", "engineField": "remarks", "adapterOwned": True},
    {"engineDocType": "Item", "engineField": "valuation_rate", "adapterOwned": True},
], ids=["unknown_record", "rigid_field"])
def test_m4_an_adapter_owned_field_refuses_whoever_sets_it(target):
    bad = _broken(lambda m: next(s for s in m["moduleSettings"] if s["setBy"] == "certified_component")
                  ["engineTargets"].append(target))
    assert _hits(_issues(bad), "CMP-MAP-011")


def test_l1_a_setting_path_must_exist_in_the_blueprint_contract():
    bad = _broken(lambda m: m["moduleSettings"].append(
        {"setting": "crm.noSuch", "engineTargets": [], "setBy": "adapter", "notes": "x"}))
    assert _hits(_issues(bad), "CMP-MAP-011") == [f"/moduleSettings/{len(bad['moduleSettings']) - 1}/setting"]


@pytest.mark.parametrize("setting", [
    "crm", "crm.entities", "crm.entities.opportunity", "crm.roles", "manufacturing.component", "marketing.provenance",
])
def test_l1_a_module_name_binding_component_or_provenance_is_not_a_setting(setting):
    assert not setting_exists(setting)


def test_l1_a_concept_binding_as_a_setting_is_refused_by_the_compile():
    bad = _broken(lambda m: m["moduleSettings"].append(
        {"setting": "crm.entities.opportunity", "engineTargets": [], "setBy": "adapter", "notes": "x"}))
    assert _hits(_issues(bad), "CMP-MAP-011") == [f"/moduleSettings/{len(bad['moduleSettings']) - 1}/setting"]


def test_crm_note_rows_come_from_the_rigid_list():
    rigid = json.loads((H.REPO / "contracts" / "engine-rigid-fields.json").read_text(encoding="utf-8"))
    for record in ("Lead", "Opportunity"):
        assert "CRM Note" in rigid["recordTypes"][record]["rows"], record
    import compiler.rigid as R
    assert not hasattr(R, "EXTRA_ROWS")


def test_l4_one_issue_per_field_and_no_none_record():
    mp = H.mapping()
    mp["status"] = "verified"
    assert len(_hits(_golden_issues(mp, environment="production"))) == 2
    bad = _broken(lambda m: _entry(m, "crm_activity")["fields"][0].update(engineField="subject"))
    msgs = [i.message for i in check_mapping(bad, copy.deepcopy(MOD_BP), RESOLVED, "sandbox") if i.code == "CMP-MAP-009"]
    assert msgs and all("None" not in m and "no single engine record" in m for m in msgs)


def test_security_review_a_row_of_a_child_row_is_looked_up():
    mp = H.mapping()
    line = _entry(mp, "sales_order_line")
    line["fields"][0].update(engineRow="Item Default", engineField="expense_account")
    assert _at(mp, "sales_order_line") + "fields/0" in _hits(_golden_issues(mp))


@pytest.mark.parametrize("flag", [
    {"engineDocType": "Customer", "engineField": "default_price_list"},
    {"engineDocType": "Lead", "engineField": "company"},
    {"engineDocType": "lead", "engineField": "unsubscribed"},
], ids=["rigid_field", "other_field", "other_spelling"])
def test_an_engine_flag_other_than_unsubscribed_on_lead_or_contact_is_refused(flag):
    bad = _broken(lambda m: m["marketingAudience"]["consent"]["engineFlags"].append(flag))
    n = len(bad["marketingAudience"]["consent"]["engineFlags"]) - 1
    assert _hits(_issues(bad), "CMP-MAP-011") == [f"/marketingAudience/consent/engineFlags/{n}"]


# L5 (Eldon, option A): no mapping writes to a ledger record, from any entry, through any target kind. The ledger
# records come from contracts/engine-rigid-fields.json `ledgerRecords`, not from a list in the compiler.

RIGID_LIST = json.loads((H.REPO / "contracts" / "engine-rigid-fields.json").read_text(encoding="utf-8"))
REFUSED_KEYS = ("ledgerRecords", "ledgerRepostRecords", "engineConfigRecords")
REFUSED_RECORDS = [name for key in REFUSED_KEYS for name in RIGID_LIST.get(key, [])]


def test_l5_the_ledger_records_come_from_the_rigid_list():
    assert RIGID_LIST["ledgerRecords"] == ["GL Entry", "Stock Ledger Entry", "Payment Ledger Entry",
                                           "Advance Payment Ledger Entry", "Bin", "Account Closing Balance",
                                           "Loyalty Point Entry", "Leave Ledger Entry"]
    assert RIGID_LIST["ledgerRepostRecords"] == ["Repost Item Valuation", "Repost Accounting Ledger",
                                                 "Repost Payment Ledger", "Ledger Merge", "Transaction Deletion Record",
                                                 "Unreconcile Payment", "Process Payment Reconciliation",
                                                 "Process Deferred Accounting", "POS Invoice Merge Log",
                                                 "Process Period Closing Voucher", "Process Subscription"]
    assert RIGID_LIST["engineConfigRecords"][:35] == [  # the rest: test_cmp_mapping_contract.py
        "Property Setter", "Custom Field", "Client Script", "Server Script", "DocType", "DocPerm", "Custom DocPerm",
        "User", "Has Role", "Role", "Role Profile", "User Permission", "DocField", "Customize Form", "Data Import",
        "Bulk Update", "DocShare", "Auto Repeat", "Workflow", "Workflow Document State", "Workflow Transition",
        "Notification", "Webhook", "Report", "Auto Email Report", "Scheduled Job Type", "OAuth Client",
        "OAuth Bearer Token", "Social Login Key", "LDAP Settings", "Document Share Key", "Custom Role", "User Type",
        "Accounting Dimension", "Bank Statement Import"]
    source = (H.REPO / "services" / "blueprint" / "compiler" / "rigid.py").read_text(encoding="utf-8")
    assert not any(f"'{name}'" in source or f'"{name}"' in source for name in REFUSED_RECORDS)


def _sales_order_field(**fm):
    return lambda mp: _entry(mp, "sales_order")["fields"][0].update(fm)


def _gl_master(fields):
    return lambda mp: mp["entities"].append(_master("gl_row", "GL Entry", fields))


ELSEWHERE = _field("note", None, via={"engineDocType": "Sales Order", "engineField": "remarks", "key": {}})


@pytest.mark.parametrize("change, where", [
    (_gl_master([_field("debit", "debit")]), ["gl_row:", "gl_row:fields/0"]),
    (_gl_master([ELSEWHERE]), ["gl_row:"]),
    (_sales_order_field(engineRow="GL Entry", engineField="debit"), ["sales_order:", "sales_order:fields/0"]),
    (_sales_order_field(engineField=None, via={"engineDocType": "GL Entry", "engineField": "debit", "key": {}}),
     ["sales_order:fields/0"]),
    (_sales_order_field(engineField=None, via={"engineDocType": "Stock Ledger Entry", "engineField": "remarks",
                                               "key": {"voucher_no": "name"}}), ["sales_order:fields/0"]),
    (_sales_order_field(engineField=None, via={"engineDocType": "Payment Ledger Entry", "engineField": "amount",
                                               "key": {}}), ["sales_order:fields/0"]),
    (lambda mp: mp["entities"].append(_child("so_gl", "sales_order", "gl", "GL Entry", [_field("debit", "debit")])),
     ["so_gl:", "so_gl:fields/0"]),
    (lambda mp: mp["entities"].extend([_master("gl_row", "GL Entry", [ELSEWHERE]),
                                       _child("gl_line", "gl_row", "lines", "Sales Order Item", [_field("qty", "qty")])]),
     ["gl_row:", "gl_line:parent/engineField", "gl_line:fields/0"]),
    (lambda mp: _entry(mp, "sales_order").update(engineRows=[{"engineDocType": "GL Entry", "engineField": "gl"}]),
     ["sales_order:"]),
    (_sales_order_field(engineRow="Gl Entry", engineField="debit"), ["sales_order:", "sales_order:fields/0"]),
    (_sales_order_field(engineField=None, via={"engineDocType": "gl_entry", "engineField": "debit", "key": {}}),
     ["sales_order:fields/0"]),
], ids=["master_with_field", "master_with_only_a_via_field", "engine_row", "via_gl", "via_stock_ledger", "via_payment_ledger",
        "child_entry", "child_of_a_ledger_entry", "engine_rows", "row_spelled_in_case", "via_spelled_snake"])
def test_l5_a_ledger_record_is_refused_from_an_entry_out_of_scope(change, where):
    mp = H.mapping()
    change(mp)
    want = sorted((_at(mp, w.split(":")[0]) + w.split(":")[1]).rstrip("/") for w in where)
    assert sorted(_hits(_golden_issues(mp))) == want


def test_l5_the_ledger_effect_does_not_matter():
    for effect in ("none", "gl", "stock_and_gl"):
        mp = H.mapping()
        mp["entities"].append(dict(_master("gl_row", "GL Entry", [_field("debit", "debit")]), ledgerEffect=effect))
        assert _at(mp, "gl_row").rstrip("/") in _hits(_golden_issues(mp)), effect


@pytest.mark.parametrize("change", [
    _activity_record("note", asRowsOf={"engineDocTypes": ["GL Entry"], "engineField": "notes"}),
    _activity_record("follow_up", engineDocType="Payment Ledger Entry"),
], ids=["as_rows_of", "engine_record"])
def test_l5_a_ledger_record_is_refused_in_a_multi_record_entry(change):
    bad = _broken(change)
    assert _at(bad, "crm_activity").rstrip("/") in _hits(_issues(bad))


@pytest.mark.parametrize("set_by", ["adapter", "certified_component"])
@pytest.mark.parametrize("target", [{"engineDocType": "Stock Ledger Entry", "engineField": "remarks"},
                                    {"engineDocType": "Work Order", "engineField": "doctype"}], ids=["ledger", "doctype"])
def test_l5_no_setting_reaches_a_ledger_record_whoever_writes_it(set_by, target):
    bad = _broken(lambda m: next(s for s in m["moduleSettings"] if s["setBy"] == set_by)["engineTargets"].append(
        target))
    assert _hits(_issues(bad), "CMP-MAP-011")


def test_l5_the_golden_exception_does_not_reach_a_ledger_record(monkeypatch):
    import compiler.rigid as R
    monkeypatch.setattr(R, "GOLDEN_EXCEPTION", R.GOLDEN_EXCEPTION | {("item", "cost_price", "Item", "GL Entry", "valuation_rate")})
    mp = H.mapping()
    j = _entry(mp, "item")["fields"].index(_item_field(mp, "cost_price"))
    _entry(mp, "item")["fields"][j].update(engineRow="GL Entry")
    assert _at(mp, "item") + f"fields/{j}" in _hits(_golden_issues(mp))


# L5 security review (Sonnet): an engineRow with no field, a lookalike row type, and the engine's reserved keys.

@pytest.mark.parametrize("change, where", [
    (_sales_order_field(engineRow="GL Entry", engineField=None), "sales_order:"),
    (lambda mp: _entry(mp, "sales_order").update(engineRows=[{"engineDocType": "GL Еntry", "engineField": "gl"}]),
     "sales_order:"),
    (lambda mp: _entry(mp, "sales_order").update(engineRows=[{"engineDocType": "GL＠Entry", "engineField": "gl"}]),
     "sales_order:"),
    (_sales_order_field(engineField=None, via={"engineDocType": "Sales Order", "engineField": "remarks",
                                               "key": {"doctype": "GL Entry"}}), "sales_order:fields/0"),
    (_sales_order_field(engineField="doctype"), "sales_order:fields/0"),
    (_sales_order_field(engineField="parenttype"), "sales_order:fields/0"),
    (_sales_order_field(engineField="parentfield"), "sales_order:fields/0"),
    (_sales_order_field(engineField="docstatus"), "sales_order:fields/0"),
], ids=["engine_row_with_no_field", "cyrillic_row_type", "fullwidth_row_type", "doctype_via_key", "doctype_field",
        "parenttype_field", "parentfield_field", "docstatus_field"])
def test_l5_security_review_cases_are_refused(change, where):
    mp = H.mapping()
    change(mp)
    name, suffix = where.split(":")
    assert (_at(mp, name) + suffix).rstrip("/") in _hits(_golden_issues(mp))


# PR #747 line-by-line items 5 and 14 (Eldon): more ledger records, the repost and engine configuration records on
# the same code path, and a fix hint chosen by the problem.

@pytest.mark.parametrize("record", [r for r in REFUSED_RECORDS
                                    if r not in ("GL Entry", "Stock Ledger Entry", "Payment Ledger Entry")])
def test_item5_a_refused_record_is_refused_from_an_entry_out_of_scope(record):
    mp = H.mapping()
    mp["entities"].append(_master("odd_row", record, [_field("value", "description")]))
    at = _at(mp, "odd_row")
    assert {at.rstrip("/"), at + "fields/0"} <= set(_hits(_golden_issues(mp, environment="production")))


@pytest.mark.parametrize("record", ["Bin", "Repost Item Valuation", "Server Script", "User"])
def test_item5_a_via_or_row_on_a_refused_record_is_refused(record):
    for change in (_sales_order_field(engineField=None, via={"engineDocType": record, "engineField": "remarks", "key": {}}),
                   _sales_order_field(engineRow=record, engineField="remarks")):
        mp = H.mapping()
        change(mp)
        assert _at(mp, "sales_order") + "fields/0" in _hits(_golden_issues(mp)), record


@pytest.mark.parametrize("record", ["Repost Item Valuation", "Unreconcile Payment", "Process Payment Reconciliation",
                                    "Auto Repeat", "Loyalty Point Entry", "OAuth Bearer Token",
                                    "Process Deferred Accounting", "POS Invoice Merge Log",
                                    "Process Period Closing Voucher", "Process Subscription"])
def test_item5_a_repost_entry_with_a_plain_submit_is_refused(record):
    """Fable probe: an out-of-scope entry on Repost Item Valuation (ledgerEffect none) and a submit with no human
    floor passed every check at 9ade9d81. Both the entry and the operation are now refused, for production too."""
    mp = H.mapping()
    mp["status"] = "verified"
    mp["entities"].append(dict(_master("repost", record, [_field("value", "description")]), submittable=True))
    mp["operations"].append({"id": "repost_valuation", "description": "repost", "blueprintAction": "submit",
                             "toEntity": "repost", "engineMethod": f"submit the {record} document",
                             "idempotencyKeyParts": ["tenant"], "humanFloor": False})
    paths = _hits(_golden_issues(mp, environment="production"))
    assert _at(mp, "repost").rstrip("/") in paths
    assert f"/operations/{len(mp['operations']) - 1}/engineMethod" in paths


@pytest.mark.parametrize("set_by", ["adapter", "certified_component"])
@pytest.mark.parametrize("record", ["Bin", "Ledger Merge", "Property Setter"])
def test_item5_no_setting_reaches_a_refused_record_whoever_writes_it(set_by, record):
    bad = _broken(lambda m: next(s for s in m["moduleSettings"] if s["setBy"] == set_by)["engineTargets"].append(
        {"engineDocType": record, "engineField": "remarks"}))
    assert _hits(_issues(bad), "CMP-MAP-011")


def test_item5_a_link_to_a_refused_record_still_passes():
    """A link field writes the linking record, not the linked one (rule 10)."""
    mp = H.mapping()
    _entry(mp, "sales_order")["fields"][0].update(engineType="Link", engineLinkDoctype="User")
    assert _golden_issues(mp) == []


def _messages(mp, environment="sandbox"):
    return {i.path: i.message for i in check_mapping(mp, H.blueprint(), {}, environment) if i.code == "CMP-MAP-009"}


REMOVE = "remove this target"
EXACT = "use the engine's exact field or record name"
SETTING = "reach it through a module setting written by the certified component"


@pytest.mark.parametrize("change, hint, absent", [
    (_sales_order_field(engineField=None, via={"engineDocType": "Bin", "engineField": "actual_qty", "key": {}}),
     REMOVE, SETTING),
    (_sales_order_field(engineField=None, via={"engineDocType": "Server Script", "engineField": "script", "key": {}}),
     REMOVE, SETTING),
    (_sales_order_field(engineField="doctype"), EXACT, SETTING),
    (_sales_order_field(engineField="Customer"), EXACT, SETTING),
    (_sales_order_field(engineField=None, via={"engineDocType": "Sales  Order", "engineField": "remarks", "key": {}}),
     EXACT, SETTING),
    (lambda mp: _item_field(mp, "cost_price").update(engineField="standard_rate"), SETTING, REMOVE),
], ids=["ledger", "engine_config", "reserved_key", "not_snake_case", "irregular_name", "rigid_field"])
def test_item14_the_hint_follows_the_problem(change, hint, absent):
    mp = H.mapping()
    change(mp)
    msgs = [m for p, m in _messages(mp).items() if "/fields/" in p]
    assert msgs and all(hint in m and absent not in m for m in msgs), msgs


def test_item14_a_refused_record_wins_over_other_problems_on_one_field():
    mp = H.mapping()
    _sales_order_field(engineField="doctype", via={"engineDocType": "GL Entry", "engineField": "debit", "key": {}})(mp)
    msg = _messages(mp)[_at(mp, "sales_order") + "fields/0"]
    assert REMOVE in msg and EXACT not in msg and SETTING not in msg


REMOVE_ENTRY = "remove this record from the entry"


@pytest.mark.parametrize("record, hint", [("Bin", REMOVE_ENTRY), ("Repost Item Valuation", REMOVE_ENTRY),
                                          ("User", REMOVE_ENTRY), ("Sales  Order", EXACT)])
def test_item14_the_entry_level_message_carries_a_hint(record, hint):
    mp = H.mapping()
    mp["entities"].append(_master("odd_row", record, [ELSEWHERE]))
    msg = _messages(mp)[_at(mp, "odd_row").rstrip("/")]
    assert hint in msg and (hint == EXACT or "unmapped" not in msg)


# PR #747 line-by-line delta 4 item 9 (Eldon): `docstatus` is a reserved document key. An insert that writes it would
# submit the document, so a mapping could describe a posting submit the human floor check (CMP-MAP-012) never sees.

def test_delta4_item9_an_insert_that_writes_docstatus_is_refused_for_production():
    """Fable probe at e73ee9fd: a docstatus field on the posting Sales Invoice entry and an insert with no human
    floor raised neither CMP-MAP-009 nor CMP-MAP-012 for a verified mapping in production."""
    mp = H.mapping()
    mp["status"] = "verified"
    invoice = _entry(mp, "sales_invoice")
    invoice["fields"].append(_field("posted", "docstatus"))
    mp["operations"].append({"id": "insert_posted", "description": "insert", "blueprintAction": "create",
                             "toEntity": "sales_invoice",
                             "engineMethod": "insert a draft Sales Invoice through the document API",
                             "idempotencyKeyParts": ["tenant"], "humanFloor": False})
    where = _at(mp, "sales_invoice") + f"fields/{len(invoice['fields']) - 1}"
    assert where in _hits(_golden_issues(mp, environment="production"))


@pytest.mark.parametrize("change", [
    _sales_order_field(engineField=None, via={"engineDocType": "Sales Order", "engineField": "remarks",
                                              "key": {"docstatus": "1"}}),
    _sales_order_field(engineField=None, via={"engineDocType": "Sales Order", "engineField": "docstatus", "key": {}}),
], ids=["via_key", "via_field"])
def test_delta4_item9_a_via_named_docstatus_is_refused_for_production(change):
    mp = H.mapping()
    mp["status"] = "verified"
    change(mp)
    assert _at(mp, "sales_order") + "fields/0" in _hits(_golden_issues(mp, environment="production"))


def test_delta4_item9_a_fixed_value_named_docstatus_is_refused_for_production():
    bad = _broken(_activity_record("call", fixedValues={"docstatus": "1"}))
    bad["status"] = "verified"
    record = next(k for k, r in enumerate(_entry(bad, "crm_activity")["engineRecords"]) if "call" in r["activityTypes"])
    assert _at(bad, "crm_activity") + f"engineRecords/{record}" in _hits(_issues(bad, environment="production"))


@pytest.mark.parametrize("set_by", ["adapter", "certified_component"])
def test_delta4_item9_no_setting_writes_docstatus_whoever_writes_it(set_by):
    bad = _broken(lambda m: next(s for s in m["moduleSettings"] if s["setBy"] == set_by)["engineTargets"].append(
        {"engineDocType": "Work Order", "engineField": "docstatus"}))
    bad["status"] = "verified"
    assert _hits(_issues(bad, environment="production"), "CMP-MAP-011")


# PR #747 line-by-line delta 5 (Eldon). Item 6: `workflow_state` is reserved too; a write to it would move the approval
# state outside the workflow action (contracts/tool-api.md: output only). Item 12: `docstatus` is refused on each
# child-table field target, not only on fields, `via` and settings.

def test_delta5_item6_a_field_that_writes_workflow_state_is_refused_for_production():
    mp = H.mapping()
    mp["status"] = "verified"
    order = _entry(mp, "sales_order")
    order["fields"].append(_field("approval", "workflow_state"))
    where = (_at(mp, "sales_order") + f"fields/{len(order['fields']) - 1}").rstrip("/")
    assert where in _hits(_golden_issues(mp, environment="production"))
    assert "reserved document key 'workflow_state'" in _messages(mp, environment="production")[where]


def _docstatus_child(m):
    m["entities"].append(_child("item_default", "item", "docstatus", "Item Default", [ELSEWHERE]))


def _docstatus_rows(m):
    _entry(m, "item")["engineRows"] = [{"engineDocType": "Item Tax", "engineField": "docstatus"}]


def _docstatus_as_rows(m):
    _activity_record("note", asRowsOf={"engineDocTypes": ["Lead"], "engineField": "docstatus"})(m)


@pytest.mark.parametrize("change, entity, where", [
    (_docstatus_child, "item_default", "parent/engineField"),
    (_docstatus_rows, "item", "engineRows/0/engineField"),
    (_docstatus_as_rows, "crm_activity", "engineRecords/{note}/asRowsOf/engineField"),
], ids=["parent", "engine_rows", "as_rows_of"])
def test_delta5_item12_docstatus_on_a_table_field_is_refused_for_production(change, entity, where):
    bad = _broken(change)
    bad["status"] = "verified"
    note = next(k for k, r in enumerate(_entry(bad, "crm_activity")["engineRecords"]) if "note" in r["activityTypes"])
    path = _at(bad, entity) + where.format(note=note)
    assert path in _hits(_issues(bad, environment="production"))
    messages = {i.path: i.message for i in check_mapping(copy.deepcopy(bad), copy.deepcopy(MOD_BP), RESOLVED, "production")
                if i.code == "CMP-MAP-009"}
    assert "reserved document key 'docstatus'" in messages[path]


# PR #747 delta 5 security review Lows (coordinator follow-up): `parent` and `amended_from` are reserved; `name`,
# `status` and `idx` stay open because library mappings use them or they only order rows.

@pytest.mark.parametrize("change, where", [
    (_sales_order_field(engineField="amended_from"), "sales_order:fields/0"),
    (_sales_order_field(engineField=None, via={"engineDocType": "Sales Order", "engineField": "remarks",
                                               "key": {"amended_from": "SO-1"}}), "sales_order:fields/0"),
    (lambda mp: _entry(mp, "sales_order_line")["fields"][0].update(engineField="parent"), "sales_order_line:fields/0"),
], ids=["amended_from_field", "amended_from_via_key", "parent_field_on_a_row"])
def test_delta5_review_parent_and_amended_from_are_refused_for_production(change, where):
    mp = H.mapping()
    mp["status"] = "verified"
    change(mp)
    name, suffix = where.split(":")
    path = (_at(mp, name) + suffix).rstrip("/")
    assert path in _hits(_golden_issues(mp, environment="production"))
    assert "reserved document key" in _messages(mp, environment="production")[path]


@pytest.mark.parametrize("key", ["name", "status", "idx"])
def test_delta5_review_name_status_and_idx_stay_open(key):
    from compiler.rigid import RESERVED_KEYS
    assert key not in RESERVED_KEYS
    assert not [c for c, _ in _issues(environment="production")]  # the modules example maps `name` and Task `status`


# PR #747 line-by-line delta 6 item 5 (Eldon): the engine's ownership, timestamp, numbering and tree keys are reserved.
DELTA6_KEYS = ["owner", "creation", "modified", "modified_by", "naming_series", "lft", "rgt", "old_parent"]


@pytest.mark.parametrize("key", DELTA6_KEYS)
@pytest.mark.parametrize("change, where", [
    (lambda k: _sales_order_field(engineField=k), "sales_order:fields/0"),
    (lambda k: _sales_order_field(engineField=None, via={"engineDocType": "Sales Order", "engineField": "remarks",
                                                         "key": {k: "x"}}), "sales_order:fields/0"),
    (lambda k: lambda mp: _entry(mp, "sales_order_line")["fields"][0].update(engineField=k),
     "sales_order_line:fields/0"),
], ids=["field", "via_key", "row_field"])
def test_delta6_item5_engine_document_keys_are_refused_for_production(change, where, key):
    mp = H.mapping()
    mp["status"] = "verified"
    change(key)(mp)
    name, suffix = where.split(":")
    path = (_at(mp, name) + suffix).rstrip("/")
    assert path in _hits(_golden_issues(mp, environment="production"))
    assert f"reserved document key {key!r}" in _messages(mp, environment="production")[path]


@pytest.mark.parametrize("key", DELTA6_KEYS)
def test_delta6_item5_no_setting_writes_an_engine_document_key(key):
    bad = _broken(lambda m: next(s for s in m["moduleSettings"] if s["setBy"] == "certified_component")
                  ["engineTargets"].append({"engineDocType": "Work Order", "engineField": key}))
    bad["status"] = "verified"
    assert _hits(_issues(bad, environment="production"), "CMP-MAP-011")
