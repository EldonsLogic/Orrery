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


def _records(em):
    if em.get("platformRecord"):
        return set()
    if "engineRecords" in em:
        return {r["engineDocType"] for r in em["engineRecords"]}
    return {em["engineDocType"]}


def _rigid(record, row=None):
    """Rigid field names of a record, or of one of its rows. A row type with no entry has none."""
    spec = RIGID["recordTypes"].get(record, {})
    groups = spec.get("rows", {}).get(row, {}) if row else spec.get("fields", {})
    return {f for fields in groups.values() for f in fields}


def _targets(em):
    """Every (record, row, engine field) a Blueprint field of this entry is mapped onto."""
    for fm in em["fields"]:
        if fm.get("engineField") and "engineDocType" in em:
            yield em["engineDocType"], fm.get("engineRow"), fm["engineField"]
        if "via" in fm:
            yield fm["via"]["engineDocType"], None, fm["via"]["engineField"]
    for rec in em.get("engineRecords", []):
        for target in rec["fieldTargets"].values():
            if target:
                parents = rec.get("asRowsOf", {}).get("engineDocTypes")
                for parent in parents or [None]:
                    yield (parent, rec["engineDocType"], target) if parent else (rec["engineDocType"], None, target)
        for field in rec.get("fixedValues", {}):
            yield rec["engineDocType"], None, field


def _rigid_hits(mapping):
    """Mapped Blueprint fields that land on a rigid engine field, over module entries and their child entries."""
    entries = {e["blueprintEntity"]: e for e in mapping["entities"]}

    def in_module(em):
        while em is not None:
            if "concepts" in em:
                return True
            em = entries.get(em.get("parent", {}).get("blueprintEntity"))
        return False

    hits = []
    for em in mapping["entities"]:
        if not in_module(em):
            continue
        for record, row, field in _targets(em):
            rigid = _rigid(record, row) | (_rigid(row) if row else set())
            if field in rigid:
                hits.append((em["blueprintEntity"], record, row, field))
    return hits


def test_every_bound_concept_has_exactly_the_blueprint_binding():
    assert {name: set(em["concepts"]) for name, em in BY_ENTITY.items() if "concepts" in em} == _bound()
    assert len(BY_ENTITY) == len(MAPPING["entities"]), "an entity is mapped twice"


def test_the_engine_records_of_each_concept_match_the_rigid_field_list():
    seen = set()
    for em in MAPPING["entities"]:
        for concept in em["concepts"]:
            assert _records(em) == set(RIGID["concepts"][concept]), concept
            seen.add(concept)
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
    assert _rigid_hits(mapping) == []


@pytest.mark.parametrize("entity, field, row", [
    ("work_order", "skip_transfer", None),
    ("timesheet", "billing_rate", "Timesheet Detail"),
])
def test_the_rigid_check_catches_a_bad_field_mapping(entity, field, row):
    bad = copy.deepcopy(MAPPING)
    fm = next(e for e in bad["entities"] if e["blueprintEntity"] == entity)["fields"][0]
    fm["engineField"] = field
    assert fm.get("engineRow") == row
    assert [h[3] for h in _rigid_hits(bad)] == [field]


def test_a_setting_that_reaches_a_rigid_field_is_set_by_the_certified_component():
    reached = []
    for s in MAPPING["moduleSettings"]:
        for t in s["engineTargets"]:
            if t["engineField"] in _rigid(t["engineDocType"]):
                reached.append(s["setting"])
                assert s["setBy"] == "certified_component", s["setting"]
            if t.get("adapterOwned"):
                assert t["engineField"] not in _rigid(t["engineDocType"])
    assert "manufacturing.bom.multiLevel" in reached


def test_every_manufacturing_switch_and_the_task_status_are_mapped():
    for switch in ("bom.multiLevel", "bom.withOperations", "materialTransfer", "operations.enabled",
                   "operations.jobCards", "batchFromWorkOrder", "subcontracting.enabled",
                   "warehouses.workInProgress", "warehouses.finishedGoods", "warehouses.scrap"):
        assert f"manufacturing.{switch}" in SETTINGS
    owned = [t for t in SETTINGS["projects.taskStatuses"]["engineTargets"] if t.get("adapterOwned")]
    assert [t["engineDocType"] for t in owned] == ["Task"]


def test_platform_records_have_no_engine_record_and_the_audience_rules_are_present():
    for name in ("messaging_campaign", "email_campaign"):
        assert BY_ENTITY[name]["platformRecord"] is True and "engineDocType" not in BY_ENTITY[name]
    assert MAPPING["marketingAudience"]["engineAudience"] == "none"
    assert MAPPING["marketingAudience"]["consent"]["platformToEngine"] == "revoke_only"


def _entry(m, name):
    return next(e for e in m["entities"] if e["blueprintEntity"] == name)


@pytest.mark.parametrize("break_it", [
    lambda m: _entry(m, "messaging_campaign").update(engineDocType="Email Campaign"),
    lambda m: _entry(m, "customer").pop("engineDocType"),
    lambda m: _entry(m, "customer").update(concepts=["crm.Customer"]),
    lambda m: _entry(m, "crm_activity").pop("concepts"),
    lambda m: _entry(m, "email_campaign").update(ledgerEffect="gl"),
    lambda m: next(s for s in m["moduleSettings"] if s["setting"] == "manufacturing.materialTransfer").update(setBy="adapter"),
    lambda m: m["marketingAudience"].update(engineScheduler="sends"),
    lambda m: m["marketingAudience"]["consent"].update(platformToEngine="both"),
], ids=["two_record_forms", "no_record_form", "bad_concept", "records_without_concept", "platform_posts",
        "adapter_sets_manufacturing", "engine_scheduler", "consent_grant_written"])
def test_the_schema_refuses(break_it):
    bad = copy.deepcopy(MAPPING)
    break_it(bad)
    assert not jsonschema.Draft202012Validator(SCHEMA).is_valid(bad)


def test_an_entry_without_concepts_still_needs_a_field():
    golden = json.loads((C / "examples" / "engine-mapping-golden-path.json").read_text(encoding="utf-8"))
    golden["entities"][0]["fields"] = []
    assert not jsonschema.Draft202012Validator(SCHEMA).is_valid(golden)
