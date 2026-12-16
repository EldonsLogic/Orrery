"""Module concepts in the engine mapping (contracts/engine-mapping.md 0.3.0, ADR-0121, BPL-062)."""
import copy
import json
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[3]
C = ROOT / "contracts"
SCHEMA = json.loads((C / "engine-mapping.schema.json").read_text(encoding="utf-8"))
BP_SCHEMA = json.loads((C / "blueprint.schema.json").read_text(encoding="utf-8"))
RIGID = json.loads((C / "engine-rigid-fields.json").read_text(encoding="utf-8"))
MAPPING = json.loads((C / "examples" / "engine-mapping-modules.json").read_text(encoding="utf-8"))
BLUEPRINT = json.loads((ROOT / MAPPING["blueprintRef"]["fixture"]).read_text(encoding="utf-8"))
ALL = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((C / "examples").glob("engine-mapping-*.json"))]
BY_ENTITY = {e["blueprintEntity"]: e for e in MAPPING["entities"]}
SETTINGS = {s["setting"]: s for s in MAPPING["moduleSettings"]}


def _bound():
    """entity id -> the concepts the Blueprint's modules bind to it."""
    out = {}
    for module, block in BLUEPRINT["modules"].items():
        for concept, entity in block["entities"].items():
            out.setdefault(entity, set()).add(f"{module}.{concept}")
    return out


def _entry(m, name):
    return next(e for e in m["entities"] if e["blueprintEntity"] == name)


def _records(em):
    if em.get("platformRecord"):
        return set()
    if "engineRecords" in em:
        return {r["engineDocType"] for r in em["engineRecords"]}
    return {em["engineDocType"]}


ROW_PARENTS = {}
for _record, _spec in RIGID["recordTypes"].items():
    for _row in _spec.get("rows", {}):
        ROW_PARENTS.setdefault(_row, set()).add(_record)
# Concept engine records: rule 8 is keyed on these, not on the `concepts` marker.
CONCEPT_RECORDS = {r for records in RIGID["concepts"].values() for r in records}
# The one dated exception to rule 8 (engine-mapping.md): the golden-path item cost price on Item valuation_rate,
# and its selling price on Item Price, a record the rigid list does not know. Resolve before the item entity is
# bound to manufacturing.item; this test fails if the exception grows or goes away unnoticed.
KNOWN_CONFLICTS = {
    ("golden-path-trading-sale", "item", "Item", None, "valuation_rate", "rigid"),
    ("golden-path-trading-sale", "item", "Item Price", None, "price_list_rate", "unknown"),
}


# Row types the list keeps as records of their own: CRM Note is the `notes` row of Lead and Opportunity.
EXTRA_ROWS = {"Lead": {"CRM Note"}, "Opportunity": {"CRM Note"}}


def _rigid(record, row=None):
    """Rigid field names of a record, of a row of it, or of a row type through every parent that lists it.

    None when the list does not name the record, or the row under that record, so a caller can fail closed. Under a
    known record every row type of that record counts, whatever the row label says: the engine picks the row type
    from the table field, not from the label.
    """
    types = RIGID["recordTypes"]
    if row is not None:
        rows = types.get(record, {}).get("rows", {})
        if record not in types or (row not in rows and row not in EXTRA_ROWS.get(record, set())):
            return None
        groups = [g for spec in rows.values() for g in spec.values()]
        groups += list(types.get(row, {}).get("fields", {}).values())
    elif record in types:
        groups = list(types[record].get("fields", {}).values())
    elif record in ROW_PARENTS:
        groups = [g for parent in ROW_PARENTS[record] for g in types[parent]["rows"][record].values()]
    else:
        return None
    return {f for fields in groups for f in fields}


def _targets(em, entries):
    """Every (record, row, engine field) a Blueprint field of this entry is mapped onto."""
    parent = entries.get(em.get("parent", {}).get("blueprintEntity"))
    for fm in em["fields"]:
        if fm.get("engineField") and "engineDocType" in em:
            if parent is not None and "engineDocType" in parent:
                yield parent["engineDocType"], em["engineDocType"], fm["engineField"]
            else:
                yield em["engineDocType"], fm.get("engineRow"), fm["engineField"]
        if "via" in fm:
            yield fm["via"]["engineDocType"], None, fm["via"]["engineField"]
    for rec in em.get("engineRecords", []):
        fields = [t for t in rec["fieldTargets"].values() if t] + list(rec.get("fixedValues", {}))
        parents = rec.get("asRowsOf", {}).get("engineDocTypes") or [None]
        for target in fields:
            for p in parents:
                yield (p, rec["engineDocType"], target) if p else (rec["engineDocType"], None, target)


def _rigid_hits(mapping):
    """Rule 8: Blueprint fields that land on a rigid engine field, or on a record or row the list does not know.

    In scope: every entry with `concepts`, every entry whose engine record belongs to a module concept, and their
    child entries. A target the rigid list does not know counts as a hit (fail closed).
    """
    entries = {e["blueprintEntity"]: e for e in mapping["entities"]}

    def in_scope(em):
        while em is not None:
            if "concepts" in em or _records(em) & CONCEPT_RECORDS:
                return True
            em = entries.get(em.get("parent", {}).get("blueprintEntity"))
        return False

    hits = []
    for em in mapping["entities"]:
        if not in_scope(em):
            continue
        for record, row, field in _targets(em, entries):
            rigid = _rigid(record, row)
            if rigid is None or field in rigid:
                hits.append((mapping["mappingId"], em["blueprintEntity"], record, row, field,
                             "unknown" if rigid is None else "rigid"))
    return hits


def _setting_violations(mapping):
    """Rule 9: a setting the adapter writes never reaches a rigid field, or a record or row the list does not know."""
    bad = []
    for s in mapping.get("moduleSettings", []):
        for t in s["engineTargets"]:
            rigid = _rigid(t["engineDocType"])
            if rigid is None and s["setBy"] == "adapter":
                bad.append((s["setting"], t["engineDocType"], t["engineField"], "unknown"))
            elif rigid is not None and t["engineField"] in rigid and (s["setBy"] == "adapter" or t.get("adapterOwned")):
                bad.append((s["setting"], t["engineDocType"], t["engineField"], "rigid"))
    return bad


def _structure_errors(mapping):
    """An engineRow is one of the entry's engineRows; an activity type is held by one record only."""
    errors = []
    for em in mapping["entities"]:
        rows = {r["engineDocType"] for r in em.get("engineRows", [])}
        for fm in em["fields"]:
            if "engineRow" in fm and fm["engineRow"] not in rows:
                errors.append((em["blueprintEntity"], fm["blueprintField"], "engineRow"))
        held = [t for rec in em.get("engineRecords", []) for t in rec["activityTypes"]]
        if len(held) != len(set(held)):
            errors.append((em["blueprintEntity"], None, "activityTypes"))
    return errors


def _setting_exists(name):
    """The setting is a property path under modules.<module> in the Blueprint schema."""
    module, *path = name.split(".")
    node = BP_SCHEMA["$defs"][f"{module}Module"]
    for key in path:
        node = node.get("properties", {}).get(key)
        if node is None:
            return False
        if "$ref" in node:
            node = BP_SCHEMA["$defs"][node["$ref"].rsplit("/", 1)[-1]]
    return True


def _manufacturing_switches():
    """Every manufacturing setting leaf in the Blueprint schema (not the concept, role or component blocks)."""
    out = []

    def walk(node, prefix):
        props = node.get("properties")
        if not props:
            out.append(prefix)
            return
        for key, sub in props.items():
            walk(sub, f"{prefix}.{key}")

    for key, sub in BP_SCHEMA["$defs"]["manufacturingModule"]["properties"].items():
        if key not in ("component", "entities", "roles"):
            walk(sub, f"manufacturing.{key}")
    return out


def test_every_bound_concept_has_exactly_the_blueprint_binding():
    assert {name: set(em["concepts"]) for name, em in BY_ENTITY.items() if "concepts" in em} == _bound()
    assert len(BY_ENTITY) == len(MAPPING["entities"]), "an entity is mapped twice"


@pytest.mark.parametrize("mapping", ALL, ids=[m["mappingId"] for m in ALL])
def test_a_concept_entry_maps_exactly_the_records_the_rigid_list_names(mapping):
    for em in mapping["entities"]:
        for concept in em.get("concepts", []):
            assert _records(em) == set(RIGID["concepts"][concept]), concept


def test_the_example_binds_every_concept_but_the_activity_type():
    seen = {c for em in MAPPING["entities"] for c in em["concepts"]}
    # The fixture binds no activity type (an optional concept); the contract table names its record.
    assert set(RIGID["concepts"]) - seen == {"projects.activity_type"}
    assert seen <= set(RIGID["concepts"])


def test_activity_covers_every_activity_type_exactly_once():
    vocabulary = BP_SCHEMA["$defs"]["crmModule"]["properties"]["activityTypes"]["items"]["enum"]
    em = BY_ENTITY["crm_activity"]
    routed = [t for rec in em["engineRecords"] for t in rec["activityTypes"]]
    assert sorted(routed) == sorted(vocabulary)
    assert sorted(SCHEMA["$defs"]["engineRecord"]["properties"]["activityTypes"]["items"]["enum"]) == sorted(vocabulary)
    ids = {f["blueprintField"] for f in em["fields"]}
    for rec in em["engineRecords"]:
        assert set(rec["fieldTargets"]) == ids, "every record says where each field goes, or null"


def test_timesheet_hours_live_on_the_detail_rows():
    em = BY_ENTITY["timesheet"]
    rows = {r["engineDocType"] for r in em["engineRows"]}
    assert rows == {"Timesheet Detail"}
    assert all(fm.get("engineRow") in rows for fm in em["fields"])


@pytest.mark.parametrize("mapping", ALL, ids=[m["mappingId"] for m in ALL])
def test_no_blueprint_field_maps_onto_a_rigid_engine_field(mapping):
    """Rule 8 over every example; the golden-path item is the one dated exception (KNOWN_CONFLICTS)."""
    known = {h for h in KNOWN_CONFLICTS if h[0] == mapping["mappingId"]}
    assert set(_rigid_hits(mapping)) == known


def _field(name, engine_field, **extra):
    return {"blueprintField": name, "blueprintType": "text", "engineField": engine_field, "engineType": "Data", **extra}


def _set_field(entity, engine_field, row=None):
    def change(m):
        fm = _entry(m, entity)["fields"][0]
        fm["engineField"] = engine_field
        assert fm.get("engineRow") == row
    return change


def _activity_record(kind, **changes):
    def change(m):
        rec = next(r for r in _entry(m, "crm_activity")["engineRecords"] if kind in r["activityTypes"])
        rec.update(changes)
    return change


def _bom_without_concepts(m):
    bom = _entry(m, "bom")
    bom["fields"] = [_field("costing", "rm_cost_as_per")]
    bom.pop("concepts")


@pytest.mark.parametrize("break_it, hit", [
    (_set_field("work_order", "skip_transfer"), ("Work Order", None, "skip_transfer", "rigid")),
    (_set_field("timesheet", "billing_rate", "Timesheet Detail"),
     ("Timesheet", "Timesheet Detail", "billing_rate", "rigid")),
    (lambda m: m["entities"].append({
        "blueprintEntity": "bom_line", "engineDocType": "BOM Item", "kind": "child", "submittable": False,
        "ledgerEffect": "none", "parent": {"blueprintEntity": "bom", "relation": "lines", "engineField": "items"},
        "fields": [_field("price", "rate")]}), ("BOM", "BOM Item", "rate", "rigid")),
    (lambda m: _entry(m, "timesheet")["fields"].append(_field(
        "rate", None, via={"engineDocType": "Timesheet Detail", "engineField": "billing_rate", "key": {}})),
     ("Timesheet Detail", None, "billing_rate", "rigid")),
    (lambda m: _entry(m, "item")["fields"].append(_field(
        "account", None, via={"engineDocType": "Item Default", "engineField": "expense_account", "key": {}})),
     ("Item Default", None, "expense_account", "rigid")),
    (lambda m: _entry(m, "work_order")["fields"].append(_field(
        "entry", None, via={"engineDocType": "Stock Entry", "engineField": "remarks", "key": {}})),
     ("Stock Entry", None, "remarks", "unknown")),
    (lambda m: _entry(m, "customer").update(engineDocType="Journal Entry"),
     ("Journal Entry", None, _entry(MAPPING, "customer")["fields"][0]["engineField"], "unknown")),
    (_activity_record("follow_up", engineDocType="Opportunity", fieldTargets={"subject": "currency", "due_at": None}),
     ("Opportunity", None, "currency", "rigid")),
    (_activity_record("note", engineDocType="Timesheet Detail",
                      asRowsOf={"engineDocTypes": ["Timesheet"], "engineField": "time_logs"},
                      fieldTargets={"subject": "billing_rate", "due_at": None}),
     ("Timesheet", "Timesheet Detail", "billing_rate", "rigid")),
    (_activity_record("call", engineDocType="Project", fixedValues={"company": "x"}),
     ("Project", None, "company", "rigid")),
    (_bom_without_concepts, ("BOM", None, "rm_cost_as_per", "rigid")),
    (lambda m: _entry(m, "timesheet")["fields"][0].update(engineRow="CRM Note", engineField="billing_rate"),
     ("Timesheet", "CRM Note", "billing_rate", "unknown")),
    (_activity_record("note", asRowsOf={"engineDocTypes": ["Item"], "engineField": "notes"},
                      fieldTargets={"subject": "expense_account", "due_at": None}),
     ("Item", "CRM Note", "expense_account", "unknown")),
    (lambda m: _entry(m, "item")["fields"].append(_field("account", "expense_account", engineRow="Item Tax")),
     ("Item", "Item Tax", "expense_account", "rigid")),
], ids=["engineField", "engineRow", "child_entry", "via_row", "via_item_row", "via_unknown_record",
        "unknown_record", "fieldTargets", "fieldTargets_as_rows", "fixedValues", "no_concepts_marker",
        "row_labelled_as_a_record", "note_rows_of_another_record", "row_labelled_as_another_row"])
def test_the_rigid_check_catches_a_bad_field_mapping(break_it, hit):
    bad = copy.deepcopy(MAPPING)
    break_it(bad)
    assert hit in [h[2:] for h in _rigid_hits(bad)]


@pytest.mark.parametrize("mapping", ALL, ids=[m["mappingId"] for m in ALL])
def test_a_setting_the_adapter_writes_never_reaches_a_rigid_field(mapping):
    """Rule 9: only the certified component writes a rigid field through a setting."""
    assert _setting_violations(mapping) == []


def test_the_example_reaches_rigid_fields_only_through_the_certified_component():
    reached = [s["setting"] for s in MAPPING["moduleSettings"] for t in s["engineTargets"]
               if t["engineField"] in (_rigid(t["engineDocType"]) or set())]
    assert "manufacturing.bom.multiLevel" in reached
    assert all(SETTINGS[name]["setBy"] == "certified_component" for name in reached)


@pytest.mark.parametrize("target, owned, hit", [
    ({"engineDocType": "Work Order", "engineField": "skip_transfer"}, False, "rigid"),
    ({"engineDocType": "Item", "engineField": "valuation_rate"}, False, "rigid"),
    ({"engineDocType": "Timesheet Detail", "engineField": "is_billable"}, False, "rigid"),
    ({"engineDocType": "Stock Entry", "engineField": "remarks"}, False, "unknown"),
    ({"engineDocType": "Task", "engineField": "company"}, True, "rigid"),
], ids=["record", "item", "row", "unknown_record", "adapter_owned_rigid"])
def test_the_setting_check_catches_an_adapter_write(target, owned, hit):
    bad = copy.deepcopy(MAPPING)
    s = next(s for s in bad["moduleSettings"] if s["setting"] == "projects.taskStatuses")
    s["engineTargets"].append({**target, **({"adapterOwned": True} if owned else {})})
    assert jsonschema.Draft202012Validator(SCHEMA).is_valid(bad), "the schema alone lets this through"
    assert [v[3] for v in _setting_violations(bad)] == [hit]


@pytest.mark.parametrize("mapping", ALL, ids=[m["mappingId"] for m in ALL])
def test_every_setting_names_a_blueprint_module_setting(mapping):
    for s in mapping.get("moduleSettings", []):
        assert _setting_exists(s["setting"]), s["setting"]


def test_a_misspelt_setting_is_caught():
    assert not _setting_exists("manufacturing.bom.multilevel")
    assert not _setting_exists("projects.taskStatus")


def test_every_manufacturing_switch_and_the_task_status_are_mapped():
    switches = [s for s in _manufacturing_switches() if s != "manufacturing.provenance"]
    assert len(switches) >= 10
    assert {s for s in SETTINGS if s.startswith("manufacturing.")} == set(switches)
    owned = [t for t in SETTINGS["projects.taskStatuses"]["engineTargets"] if t.get("adapterOwned")]
    assert [t["engineDocType"] for t in owned] == ["Task"]


@pytest.mark.parametrize("mapping", ALL, ids=[m["mappingId"] for m in ALL])
def test_rows_and_activity_types_are_consistent(mapping):
    assert _structure_errors(mapping) == []


@pytest.mark.parametrize("break_it", [
    lambda m: _entry(m, "timesheet")["fields"][0].update(engineRow="Timesheet Item"),
    lambda m: _entry(m, "crm_activity")["engineRecords"][1]["activityTypes"].append("note"),
], ids=["engineRow_not_in_engineRows", "activity_type_twice"])
def test_the_structure_check_catches(break_it):
    bad = copy.deepcopy(MAPPING)
    break_it(bad)
    assert _structure_errors(bad)


def test_platform_records_have_no_engine_record_and_the_audience_rules_are_present():
    for name in ("messaging_campaign", "email_campaign"):
        assert BY_ENTITY[name]["platformRecord"] is True and "engineDocType" not in BY_ENTITY[name]
    assert MAPPING["marketingAudience"]["engineAudience"] == "none"
    assert MAPPING["marketingAudience"]["consent"]["platformToEngine"] == "revoke_or_contact_opt_in"
    assert MAPPING["marketingAudience"]["consent"]["flagClearedBy"] == "contact_opt_in"


@pytest.mark.parametrize("break_it", [
    lambda m: _entry(m, "messaging_campaign").update(engineDocType="Email Campaign"),
    lambda m: _entry(m, "customer").pop("engineDocType"),
    lambda m: _entry(m, "customer").update(concepts=["crm.Customer"]),
    lambda m: _entry(m, "crm_activity").pop("concepts"),
    lambda m: _entry(m, "email_campaign").update(ledgerEffect="gl"),
    lambda m: next(s for s in m["moduleSettings"] if s["setting"] == "manufacturing.materialTransfer").update(setBy="adapter"),
    lambda m: m["marketingAudience"].update(engineScheduler="sends"),
    lambda m: m["marketingAudience"]["consent"].update(platformToEngine="both"),
    lambda m: m["marketingAudience"]["consent"].update(platformToEngine="revoke_only"),
    lambda m: m["marketingAudience"]["consent"].update(flagClearedBy="tenant_user"),
    lambda m: m["marketingAudience"]["consent"].pop("flagClearedBy"),
    lambda m: _entry(m, "crm_activity").update(engineDocType="Event") or _entry(m, "crm_activity").pop("concepts"),
    lambda m: _entry(m, "email_campaign").update(
        engineRows=[{"engineDocType": "Campaign Email Schedule", "engineField": "campaign_schedules"}]),
], ids=["two_record_forms", "no_record_form", "bad_concept", "records_without_concept", "platform_posts",
        "adapter_sets_manufacturing", "engine_scheduler", "consent_grant_written",
        "flag_never_cleared", "flag_cleared_by_staff", "flag_clearing_unstated",
        "two_forms_without_concepts", "platform_rows"])
def test_the_schema_refuses(break_it):
    bad = copy.deepcopy(MAPPING)
    break_it(bad)
    assert not jsonschema.Draft202012Validator(SCHEMA).is_valid(bad)


def test_an_entry_without_concepts_still_needs_a_field():
    golden = json.loads((C / "examples" / "engine-mapping-golden-path.json").read_text(encoding="utf-8"))
    golden["entities"][0]["fields"] = []
    assert not jsonschema.Draft202012Validator(SCHEMA).is_valid(golden)
