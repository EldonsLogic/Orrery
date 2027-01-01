"""scripts/check_engine_field_list.py (BPL-047, ADR-0199): a switch-like field with no answer, with two answers or without a reason
is reported, in a small made-up source, and the real stored list has an answer for every field. With ENGINE_SOURCE_DIR (the
pinned frappe, erpnext and hrms) the real source is compared too."""
import copy
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import check_engine_field_list as F  # noqa: E402
import check_engine_rigid_list as C  # noqa: E402

REAL = json.loads(F.LIST.read_text(encoding="utf-8"))
ALLOWED = json.loads(F.ALLOWED.read_text(encoding="utf-8"))


def _fields(*fields):
    return {"fields": [dict(zip(("fieldname", "fieldtype", "options"), f)) for f in fields]}


SOURCE = SimpleNamespace(types={
    "Order": _fields(("on", "Check"), ("kind", "Select", "A"), ("share", "Percent"), ("day", "Date"), ("rule", "Code"), ("title", "Data"),
                     ("books", "Link", "Account"), ("till", "Link", "Till"), ("buyer", "Link", "Buyer"), ("reader", "Link", "Member"),
                     ("unit", "Link", "Unit"), ("about", "Link", "DocType"), ("lines", "Table", "Line"), ("owner", "Check"), ("fixed", "Float")),
    "Till": _fields(("book", "Link", "Account")), "Buyer": _fields(("rows", "Table", "Till Row")),
    "Till Row": _fields(("book", "Link", "Account")), "Member": _fields(), "Unit": _fields(), "Account": _fields(), "Line": _fields()})
NAMES = {"names": {"Order": {"use": "record"}, "Buyer": {"use": "link"}, "Unit": {"use": "link"}}}
FOUND = ["about", "books", "buyer", "day", "fixed", "kind", "on", "owner", "reader", "rule", "share", "till"]
REASON = "a part of the order itself"


def _list():
    return {"engineConfigRecords": ["Member"], "recordTypes": {"Order": {"fields": {"ledger": ["fixed"]}}},
            "switchFields": {"Order": ["on", "books", "till", "reader"]}, "searchedFields": {"Order": list(FOUND)},
            "openFields": {REASON: {"Order": ["about", "buyer", "day", "kind", "rule", "share"]}}}


def _problems(data, src=SOURCE):
    return F.stored_problems(data, NAMES) + F.source_problems(src, data, NAMES)


def test_a_list_with_an_answer_for_every_field_has_no_problem():
    assert sorted(F.searched(SOURCE, NAMES, _list())["Order"]) == FOUND
    assert _problems(_list()) == []


@pytest.mark.parametrize("change, says", [
    (lambda d: d["switchFields"]["Order"].remove("on"), "Order.on is in no list"),
    (lambda d: d["openFields"][REASON]["Order"].remove("kind"), "Order.kind is in no list"),
    (lambda d: d["recordTypes"]["Order"]["fields"].clear(), "Order.fixed is in no list"),
    (lambda d: d["switchFields"]["Order"].append("kind"), "open and also closed"),
    (lambda d: d["openFields"][REASON]["Order"].append("fixed"), "open and also closed"),
    (lambda d: d["openFields"][REASON]["Order"].append("owner"), "open and also closed"),
    (lambda d: d["openFields"][REASON]["Order"].append("kind"), "twice"),
    (lambda d: d["openFields"][REASON]["Order"].append("title"), "does not find it"),
    (lambda d: d["openFields"].update(fine=d["openFields"].pop(REASON)), "is no reason"),
    (lambda d: d["searchedFields"].pop("Order"), "other records"),
    (lambda d: d["searchedFields"].update(Line=[]), "other records"),
    (lambda d: d["searchedFields"]["Order"].remove("on"), "not in searchedFields"),
    (lambda d: d["searchedFields"]["Order"].append("gone"), "does not find it"),
    (lambda d: (d["switchFields"]["Order"].remove("till"), d["openFields"][REASON]["Order"].append("till")), "which no mapping may name"),
])
def test_each_gap_is_reported(change, says):
    data = _list()
    change(data)
    found = _problems(data)
    assert any(says in p for p in found), found


@pytest.mark.parametrize("field", [("more", "Check"), ("more", "Select", "A"), ("more", "Float"), ("more", "Datetime"), ("more", "Code"),
                                   ("more", "Link", "Till"), ("more", "Link", "Member"), ("more", "Link", "Cost Center")])
def test_a_field_that_a_new_pin_brings_is_reported(field):
    src = copy.deepcopy(SOURCE)
    src.types["Order"]["fields"] += _fields(field)["fields"]
    assert _problems(_list(), src) == ["Order.more is in the source and not in searchedFields"]


def test_the_fields_of_the_source_are_stored_one_record_to_a_line():
    text = json.dumps({"a": 1, "searchedFields": {"Order": ["old"]}, "b": [2]}, indent=2)
    new = F.written(text, {"Order": {"on": None, "kind": None}, "Line": {}})
    assert json.loads(new) == {"a": 1, "searchedFields": {"Line": [], "Order": ["kind", "on"]}, "b": [2]}
    assert '\n    "Order": ["kind", "on"]\n' in new


# --- the real list --------------------------------------------------------------------------------------------------

def test_the_stored_list_has_an_answer_for_every_field(capsys):
    assert F.main([]) == 0, capsys.readouterr().out
    assert "the source was not read" in capsys.readouterr().out


def test_a_field_that_leaves_either_list_turns_the_check_red():
    for part in ("switchFields", "openFields"):
        data = copy.deepcopy(REAL)
        records = data[part] if part == "switchFields" else next(iter(data[part].values()))
        record = next(r for r in records if set(records[r]) & set(data["searchedFields"].get(r, ())))
        field = next(f for f in records[record] if f in data["searchedFields"][record])
        records[record].remove(field)
        assert F.stored_problems(data, ALLOWED) == [f"{record}.{field} is in no list: close it in switchFields, or give the reason in openFields"]


def test_the_texts_give_the_numbers_of_the_list():
    n = F.counts(REAL)
    says = (f"{n['searched']} switch-like fields on {n['records']} records", f"{n['closed']} fields on {n['closedRecords']} records",
            f"{n['open']} are open")
    adr = next((REPO / "docs" / "decisions").glob("ADR-0199-*.md"))
    for path in (REPO / "contracts" / "engine-mapping.md", adr):
        assert [s for s in says if s not in path.read_text(encoding="utf-8")] == [], path.name


@pytest.mark.skipif(not os.environ.get("ENGINE_SOURCE_DIR"), reason="needs the pinned source")
def test_the_stored_list_fits_the_pinned_source():
    src = C.Source(Path(os.environ["ENGINE_SOURCE_DIR"]), C.SHIPPED)
    assert F.source_problems(src, REAL, ALLOWED) == []
    data = copy.deepcopy(REAL)
    data["searchedFields"]["Sales Invoice"].remove("is_pos")
    assert F.source_problems(src, data, ALLOWED) == ["Sales Invoice.is_pos is in the source and not in searchedFields"]
