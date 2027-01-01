"""contracts/engine-allowed-names.json as the compiler uses it (BPL-047, ADR-0199, engine-mapping.md rule 10): a mapping
names only the record types and row types of the list, in every place where a name can stand (PLACES). This list and the
refused lists are two checks, and each one holds without the other."""
import copy
import json

import pytest

import cmp_helpers as H
import module_samples as M
from compiler import allowed_names, compile_blueprint, rigid, rigid_list
from compiler.components import resolve_components
from compiler.mapping import check_mapping

ENVIRONMENTS = ("sandbox", "production")
CONTRACTS = H.REPO / "contracts"
LIST = json.loads((CONTRACTS / "engine-allowed-names.json").read_text(encoding="utf-8"))
NAMES = LIST["names"]
RIGID = rigid_list.rigid_list()
REFUSED = [n for key in rigid_list.REFUSED_KEYS for n in RIGID[key]]
SHIPPED = {
    "engine-mapping-golden-path": CONTRACTS / "examples" / "engine-mapping-golden-path.json",
    "engine-mapping-purchasing": CONTRACTS / "examples" / "engine-mapping-purchasing.json",
    "engine-mapping-modules": CONTRACTS / "examples" / "engine-mapping-modules.json",
    "interview": H.REPO / "evals" / "tests" / "fixtures" / "engine-mapping-interview-template.json",
    "practice": H.REPO / "services" / "studio" / "practice" / "mapping.json",
}
CODE = "CMP-MAP-014"


def _field(name, engine_field, **extra):
    return {"blueprintField": name, "blueprintType": "text", "engineField": engine_field, "engineType": "Data", **extra}


def _add(mp, name, record, *fields, **extra):
    """A new entry at the end of the mapping; gives its pointer."""
    entry = {"blueprintEntity": name, "kind": "master", "submittable": False, "ledgerEffect": "none", "fields": list(fields), **extra}
    if record:
        entry["engineDocType"] = record
    mp["entities"].append(entry)
    return f"/entities/{len(mp['entities']) - 1}"


def _entry(mp, name):
    return next((i, e) for i, e in enumerate(mp["entities"]) if e["blueprintEntity"] == name)


def _setting(mp, record, field="description"):
    mp.setdefault("moduleSettings", []).append({"setting": "manufacturing.bom.multiLevel", "setBy": "certified_component",
                                                "engineTargets": [{"engineDocType": record, "engineField": field}], "notes": "Test."})
    return f"/moduleSettings/{len(mp['moduleSettings']) - 1}/engineTargets/0/engineDocType"


def _activity(mp, k, **changes):
    i, e = _entry(mp, "crm_activity")
    e["engineRecords"][k].update(changes)
    return f"/entities/{i}/engineRecords/{k}"


def _operation(mp, method):
    mp["operations"][0]["engineMethod"] = method
    return "/operations/0/engineMethod"


def _flag(mp, record):
    mp["marketingAudience"]["consent"]["engineFlags"][0]["engineDocType"] = record
    return "/marketingAudience/consent/engineFlags/0/engineDocType"


# Every place where a name can stand: a change that puts `name` there and gives the pointer that is refused.
PLACES = {
    "entry": lambda mp, n: _add(mp, "x", n, _field("v", "description")) + "/engineDocType",
    "child_entry": lambda mp, n: _add(mp, "x", n, _field("v", "description"), kind="child", parent={
        "blueprintEntity": "opportunity", "relation": "lines", "engineField": "items"}) + "/engineDocType",
    "rows": lambda mp, n: _add(mp, "x", "Timesheet", _field("v", "note"), engineRows=[{"engineDocType": n, "engineField": "time_logs"}])
    + "/engineRows/0/engineDocType",
    "field_row": lambda mp, n: _add(mp, "x", "Timesheet", _field("v", "hours", engineRow=n), engineRows=[
        {"engineDocType": n, "engineField": "time_logs"}]) + "/fields/0/engineRow",
    "link": lambda mp, n: _add(mp, "x", "Task", _field("v", "project", engineType="Link", engineLinkDoctype=n))
    + "/fields/0/engineLinkDoctype",
    "via": lambda mp, n: _add(mp, "x", "Task", _field("v", None, via={"engineDocType": n, "engineField": "description", "key": {}}))
    + "/fields/0/via/engineDocType",
    "activity_record": lambda mp, n: _activity(mp, 1, engineDocType=n) + "/engineDocType",
    "activity_row": lambda mp, n: _activity(mp, 0, engineDocType=n) + "/engineDocType",
    "activity_row_parent": lambda mp, n: _activity(mp, 0, asRowsOf={"engineDocTypes": ["Lead", n], "engineField": "notes"})
    + "/asRowsOf/engineDocTypes/1",
    "fixed_value": lambda mp, n: _activity(mp, 4, fixedValues={"reference_type": n}) + "/fixedValues/reference_type",
    "setting": _setting,
    "consent_flag": _flag,
    "operation_submit": lambda mp, n: _operation(mp, f"submit the {n} document"),
    "operation_insert": lambda mp, n: _operation(mp, f"insert a draft {n} through the document API"),
    "operation_from": lambda mp, n: _operation(mp, f"mapped document: make a Task from the {n}"),
    "operation_to": lambda mp, n: _operation(mp, f"mapped document: make a {n} from the Task"),
}
# A record the engine has and the list has not, one that no engine has, and names that differ from a listed one.
OTHER_NAMES = ["Quotation", "Stock Entry", "Payment Entry", "Tax Rule", "Sales Ordr", "sales order", "SALES ORDER", "Sales  Order",
               "SalesOrder", "Sales Order ", "Sales\u00a0Order", "S\u0430les Order", "Made Up Record"]


def _found(mp):
    """The list alone: no other check of the compiler runs here."""
    return {(i.code, i.path) for i in allowed_names.check(mp)}


def _gate(change, environment):
    """Every issue of the gate for the modules example with one change."""
    bp, mp = M._example(), M.mapping()
    reg = H.registry([H.certify(m) if environment == "production" else m for m in M.manifests()])
    if environment == "production":
        mp["status"], mp["engine"]["versionSet"] = "verified", bp["meta"]["engineTarget"]["versionSet"]
    where = change(mp)
    return where, [(i.code, i.path) for i in check_mapping(mp, bp, resolve_components(bp, reg, environment)[0], environment)]


# --- what is on the list --------------------------------------------------------------------------------------------

def _used(mp):
    """Every record and row type that a mapping names, read from its JSON and not through the compiler."""
    out = set()

    def walk(node):
        if isinstance(node, dict):
            out.update(v for k, v in node.items() if k in ("engineDocType", "engineRow", "engineLinkDoctype") and v)
            out.update(node.get("engineDocTypes", []))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(mp)
    return out


def test_the_list_is_what_the_mappings_and_the_concepts_need_and_no_more():
    needs = {}
    for name, path in SHIPPED.items():
        for record in _used(H.load(path)):
            needs.setdefault(record, set()).add(name)
    for concept, records in RIGID["concepts"].items():
        for record in records:
            needs.setdefault(record, set()).add(concept)
    assert NAMES.keys() == needs.keys()
    for name, spec in NAMES.items():  # the two other mappings name what the sale example names
        assert set(spec["neededBy"]) == needs[name] - {"interview", "practice"}, name
        assert len(set(spec["neededBy"])) == len(spec["neededBy"])


def test_one_bound_record_is_refused_and_not_on_the_list():
    """Email Campaign has rigid fields in engine-rigid-fields.json and is on its refused list, which wins. No mapping
    names it. A second such record, or a list that does not need this exception any more, turns this red."""
    bound = {*RIGID["recordTypes"], *(r for records in RIGID["concepts"].values() for r in records)}
    assert bound - NAMES.keys() == {"Email Campaign"} == bound & set(REFUSED)


def test_every_entry_says_why_and_how_it_was_read():
    for name, spec in NAMES.items():
        assert spec["reason"].strip() and spec["onSave"].strip() and spec["neededBy"], name
        assert spec["read"] in ("full", "writing lines"), name
    assert "NOT read in full" in LIST["readNote"]
    assert LIST["readAt"] == RIGID["searchedAt"]


def test_no_name_is_on_this_list_and_on_a_refused_one():
    assert [n for n in NAMES if rigid.refused_record(n)] == []


@pytest.mark.parametrize("path", SHIPPED.values(), ids=SHIPPED)
def test_the_shipped_mappings_pass(path):
    assert allowed_names.check(H.load(path)) == []


# --- every place ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", OTHER_NAMES)
@pytest.mark.parametrize("place", PLACES)
def test_a_name_that_is_not_on_the_list_is_refused_in_every_place(place, name):
    mp = M.mapping()
    where = PLACES[place](mp, name)
    assert (CODE, where) in _found(mp)


@pytest.mark.parametrize("place", PLACES)
def test_every_refused_record_is_refused_by_this_list_alone(place):
    for name in REFUSED:
        mp = M.mapping()
        where = PLACES[place](mp, name)
        assert (CODE, where) in _found(mp), name


def test_the_places_are_all_the_names_that_the_schema_has():
    """A new key of the schema that holds a name has to come into PLACES and into allowed_names.py."""
    keys = set()

    def walk(node):
        if isinstance(node, dict):
            keys.update(k for k in node.get("properties", {}) if isinstance(node["properties"], dict))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(H.load(CONTRACTS / "engine-mapping.schema.json"))
    assert {k for k in keys if k.startswith("engine") or k in ("asRowsOf", "via", "fixedValues", "fieldTargets")} == {
        "engine", "engineDocType", "engineDocTypes", "engineRow", "engineRows", "engineRecords", "engineLinkDoctype", "engineMethod",
        "engineTargets", "engineFlags", "asRowsOf", "via", "fixedValues", "fieldTargets",  # these hold a name
        "engineField", "engineType", "engineRole", "engineToPlatform", "engineAudience", "engineScheduler"}  # these do not


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("place", PLACES)
def test_the_gate_refuses_it_in_every_environment(place, environment):
    where, found = _gate(lambda mp: PLACES[place](mp, "Quotation"), environment)
    assert (CODE, where) in found


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_a_compile_refuses_it(environment):
    bp, reg, mp = H.production_inputs()
    assert compile_blueprint(bp, reg, mp, environment=environment).ok
    i, e = _entry(mp, "sales_order")
    field = next(f for f in e["fields"] if f.get("engineLinkDoctype"))
    field["engineLinkDoctype"] = "Quotation"
    made = compile_blueprint(bp, reg, mp, environment=environment)
    assert [(x.code, x.path) for x in made.errors] == [(CODE, f"/entities/{i}/fields/{e['fields'].index(field)}/engineLinkDoctype")]


# --- a name is allowed for its own use only -------------------------------------------------------------------------

USES = {"record": {"entry", "link", "via", "activity_record", "activity_row_parent", "fixed_value", "setting",
                   "consent_flag", "operation_submit", "operation_insert", "operation_from", "operation_to"},
        "row": {"child_entry", "rows", "field_row", "activity_row", "setting"}, "setting": {"setting"}, "link": {"link", "fixed_value"}}


@pytest.mark.parametrize("name", NAMES)
def test_a_listed_name_stands_only_where_its_use_allows(name):
    for place, change in PLACES.items():
        mp = M.mapping()
        where = change(mp, name)
        assert ((CODE, where) not in _found(mp)) == (place in USES[NAMES[name]["use"]]), place


# --- a table field decides the row type -----------------------------------------------------------------------------

def _row_entry(table, row="Sales Order Item"):
    def change(mp):
        _add(mp, "order", "Sales Order")
        return _add(mp, "x", row, kind="child", parent={"blueprintEntity": "order", "relation": "r", "engineField": table}) + "/parent/engineField"
    return change


TABLES = {
    "child_entry_in_another_table": _row_entry("taxes"),
    "child_entry_in_no_table": _row_entry("customer"),
    "child_entry_of_another_record": _row_entry("items", "Sales Invoice Item"),
    "child_entry_without_a_parent_entry": lambda mp: _add(mp, "x", "Sales Order Item", kind="child", parent={
        "blueprintEntity": "missing", "relation": "r", "engineField": "items"}) + "/parent/engineField",
    "child_entry_of_several_records": lambda mp: _add(mp, "x", "Sales Order Item", kind="child", parent={
        "blueprintEntity": "crm_activity", "relation": "r", "engineField": "items"}) + "/parent/engineField",
    "rows_in_another_table": lambda mp: _add(mp, "x", "Sales Order", engineRows=[
        {"engineDocType": "Sales Order Item", "engineField": "taxes"}]) + "/engineRows/0/engineField",
    "activity_rows_in_another_table": lambda mp: _activity(mp, 0, asRowsOf={
        "engineDocTypes": ["Opportunity"], "engineField": "items"}) + "/asRowsOf/engineField",
    "field": lambda mp: _add(mp, "x", "Sales Order", _field("v", "taxes")) + "/fields/0/engineField",
    "field_on_an_open_table": lambda mp: _add(mp, "x", "Sales Order", _field("v", "items")) + "/fields/0/engineField",
    "via": lambda mp: _add(mp, "x", "Task", _field("v", None, via={"engineDocType": "Customer", "engineField": "accounts", "key": {}}))
    + "/fields/0/via",
    "via_key": lambda mp: _add(mp, "x", "Task", _field("v", None, via={
        "engineDocType": "Customer", "engineField": "territory", "key": {"accounts": "v"}})) + "/fields/0/via",
    "activity_field": lambda mp: _activity(mp, 1, fieldTargets={"subject": "links", "due_at": None}) + "/fieldTargets/subject",
    "activity_fixed_value": lambda mp: _activity(mp, 1, fixedValues={"links": "x"}) + "/fixedValues/links",
    "setting": lambda mp: _setting(mp, "BOM", "operations").replace("engineDocType", "engineField"),
    "field_row_that_the_entry_has_not": lambda mp: _add(mp, "x", "Timesheet", _field("v", "hours", engineRow="Timesheet Detail"))
    + "/fields/0/engineRow",
}


@pytest.mark.parametrize("change", TABLES.values(), ids=TABLES)
def test_rows_stand_only_in_the_table_field_that_holds_them(change):
    mp = M.mapping()
    where = change(mp)
    assert (CODE, where) in _found(mp)


# --- a field whose value names a record -----------------------------------------------------------------------------

VALUES = {
    "field": lambda mp: _add(mp, "x", "Opportunity", _field("v", "opportunity_from")) + "/fields/0/engineField",
    "via": lambda mp: _add(mp, "x", "Task", _field("v", None, via={"engineDocType": "ToDo", "engineField": "reference_type", "key": {}}))
    + "/fields/0/via",
    "via_key": lambda mp: _add(mp, "x", "Task", _field("v", None, via={
        "engineDocType": "ToDo", "engineField": "description", "key": {"reference_type": "Task"}})) + "/fields/0/via",
    "activity_field": lambda mp: _activity(mp, 4, fieldTargets={"subject": "reference_type", "due_at": None}) + "/fieldTargets/subject",
    "setting": lambda mp: _setting(mp, "Opportunity", "opportunity_from").replace("engineDocType", "engineField"),
}


@pytest.mark.parametrize("change", VALUES.values(), ids=VALUES)
def test_only_a_fixed_value_writes_a_field_that_names_a_record(change):
    mp = M.mapping()
    where = change(mp)
    assert (CODE, where) in _found(mp)


@pytest.mark.parametrize("kind", ["Link", "Dynamic Link"])
def test_a_link_says_what_it_links_to(kind):
    mp = M.mapping()
    where = _add(mp, "x", "Task", _field("v", "project", engineType=kind))
    assert (CODE, f"{where}/fields/0/engineLinkDoctype") in _found(mp)


@pytest.mark.parametrize("method", ["delete", "run the method x", "submit the sales order document", "", "submit the Sales Order document "])
def test_an_operation_that_cannot_be_read_is_refused(method):
    mp = M.mapping()
    assert (CODE, _operation(mp, method)) in _found(mp)


# --- each check holds without the other -----------------------------------------------------------------------------

def _clear():
    for cache in (allowed_names.allowed, rigid_list.rigid_list, rigid_list._switches, rigid._row_parents, rigid._concept_records,
                  rigid._refused_keys, rigid._listed_names):
        cache.cache_clear()


@pytest.fixture
def contracts(monkeypatch, tmp_path):
    """Writes changed copies of the two lists for the compiler to read."""
    def write(allowed=None, refused=None):
        for name, data in (("engine-allowed-names.json", LIST), ("engine-rigid-fields.json", RIGID)):
            data = copy.deepcopy(data)
            for change in (allowed,) if data.get("names") else (refused,):
                if change:
                    change(data)
            (tmp_path / name).write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(allowed_names, "CONTRACTS", tmp_path)
        monkeypatch.setattr(rigid_list, "CONTRACTS", tmp_path)
        _clear()
    yield write
    monkeypatch.undo()
    _clear()


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_this_list_refuses_when_the_refused_lists_hold_nothing_of_it(contracts, environment):
    contracts(refused=lambda d: d.update({key: ["Made Up Record"] for key in rigid_list.REFUSED_KEYS}))
    assert rigid.refused_record("GL Entry") is None
    for name in ("GL Entry", "User", "Email Campaign"):
        where, found = _gate(lambda mp: PLACES["via"](mp, name), environment)
        assert (CODE, where) in found


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_the_refused_lists_refuse_when_this_list_is_off(monkeypatch, environment):
    monkeypatch.setattr(allowed_names, "check", lambda mapping: [])
    for place, code in (("entry", "CMP-MAP-009"), ("via", "CMP-MAP-009"), ("rows", "CMP-MAP-009"), ("activity_record", "CMP-MAP-009"),
                        ("setting", "CMP-MAP-011"), ("operation_submit", "CMP-MAP-009")):
        for name in ("GL Entry", "Repost Payment Ledger", "User", "Email Campaign"):
            where, found = _gate(lambda mp: PLACES[place](mp, name), environment)
            assert any(c == code and where.startswith(p) for c, p in found), (place, name)
            assert CODE not in {c for c, _ in found}


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("name", ["GL Entry", "Repost Payment Ledger", "User", "user"])
def test_a_name_on_both_lists_stops_the_compile(contracts, environment, name):
    bp, reg, mp = H.production_inputs()
    assert compile_blueprint(bp, reg, mp, environment=environment).ok
    contracts(allowed=lambda d: d["names"].update({name: copy.deepcopy(NAMES["Customer"])}))
    made = compile_blueprint(bp, reg, mp, environment=environment)
    assert not made.ok and made.artifact is None and {i.code for i in made.errors} == {"CMP-INTERNAL-001"}


# --- a list that cannot be trusted stops the compile ----------------------------------------------------------------

def _spec(**changes):
    return lambda d: d["names"]["Customer"].update(changes)


BROKEN = {
    "names_missing": lambda d: d.pop("names"), "names_empty": lambda d: d.update(names={}), "names_list": lambda d: d.update(names=["Customer"]),
    "version_missing": lambda d: d.pop("version"), "version_old": lambda d: d.update(version="0.0.9"),
    "version_other_major": lambda d: d.update(version="1.0.0"), "entry_text": lambda d: d["names"].update(Customer="record"),
    "use_missing": lambda d: d["names"]["Customer"].pop("use"), "use_unknown": _spec(use="any"), "use_list": _spec(use=["record"]),
    "tables_missing": lambda d: d["names"]["Customer"].pop("tables"), "tables_list": _spec(tables=["accounts"]),
    "tables_bad_field": _spec(tables={"Accounts ": "Party Account"}), "tables_bad_row": _spec(tables={"accounts": ""}),
    "values_missing": lambda d: d["names"]["Customer"].pop("namesRecords"), "values_text": _spec(namesRecords="reference_type"),
    "name_with_spaces": lambda d: d["names"].update({" Customer": d["names"]["Customer"]}),
    "name_twice_in_other_spelling": lambda d: d["names"].update({"customer": d["names"]["Customer"]}),
}


@pytest.mark.parametrize("change", BROKEN.values(), ids=BROKEN)
def test_a_broken_list_is_refused(change):
    data = copy.deepcopy(LIST)
    assert allowed_names.checked(data) is data
    change(data)
    with pytest.raises(ValueError):
        allowed_names.checked(data)


@pytest.mark.parametrize("data", [None, [], {}, "x"])
def test_a_file_that_is_no_list_is_refused(data):
    with pytest.raises(ValueError):
        allowed_names.checked(data)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_the_compile_stops_without_the_list(contracts, tmp_path, environment):
    bp, reg, mp = H.production_inputs()
    contracts()
    assert compile_blueprint(bp, reg, mp, environment=environment).ok
    (tmp_path / "engine-allowed-names.json").unlink()
    _clear()
    made = compile_blueprint(bp, reg, mp, environment=environment)
    assert not made.ok and {i.code for i in made.errors} == {"CMP-INTERNAL-001"}
