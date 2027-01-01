"""scripts/engine_allowed_names.py (BPL-047, ADR-0199): each way in which the list of allowed names can differ from the source is
reported, in a small made-up source, and the real list agrees with the refused lists and the pins. With ENGINE_SOURCE_DIR (the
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
import check_engine_rigid_list as C  # noqa: E402
import engine_allowed_names as A  # noqa: E402

REAL = json.loads(A.LIST.read_text(encoding="utf-8"))
RIGID = json.loads(C.LIST.read_text(encoding="utf-8"))
PINS = {"frappe": "a", "erpnext": "b", "hrms": "c"}
SOURCE = SimpleNamespace(types={
    "Order": {"is_submittable": 1, "fields": [
        {"fieldname": "lines", "fieldtype": "Table", "options": "Order Line"},
        {"fieldname": "tags", "fieldtype": "Table MultiSelect", "options": "Tag Row"},
        {"fieldname": "about_type", "fieldtype": "Link", "options": "DocType"},
        {"fieldname": "party_kind", "fieldtype": "Select", "options": "Buyer"},
        {"fieldname": "party", "fieldtype": "Dynamic Link", "options": "party_kind"},
        {"fieldname": "unit", "fieldtype": "Link", "options": "Unit"}]},
    "Order Line": {"istable": 1, "fields": []},
    "Order Settings": {"issingle": 1, "fields": []},
    "Unit": {"fields": [{"fieldname": "rows", "fieldtype": "Table", "options": "Unit Row"}]},
})


def _spec(use, **extra):
    return {"use": use, "reason": "r", "neededBy": ["m"], "onSave": "s", "read": "full", **extra}


def _list():
    return {"readAt": dict(PINS), "names": {
        "Order": _spec("record", onSubmit="s", tables={"lines": "Order Line", "tags": "Tag Row"}, namesRecords=["about_type", "party_kind"]),
        "Order Line": _spec("row", tables={}, namesRecords=[]),
        "Order Settings": _spec("setting", tables={}, namesRecords=[]),
        "Unit": _spec("link")}}


def _problems(data, refused=()):
    return A.problems(SOURCE, data, {**{part: [] for part in A.REFUSED}, "engineConfigRecords": list(refused)}, PINS)


def test_a_list_that_fits_has_no_problem():
    assert _problems(_list()) == []


@pytest.mark.parametrize("change, says", [
    (lambda n: n.update({"Ordr": n["Order"]}), "no such record type"),
    (lambda n: n["Order"].update(use="row"), "no row type"),
    (lambda n: n["Order Line"].update(use="record"), "a row type"),
    (lambda n: n["Order"].update(use="setting"), "no settings record"),
    (lambda n: n["Order Settings"].update(use="record"), "a settings record"),
    (lambda n: n["Order"].pop("onSubmit"), "onSubmit"),
    (lambda n: n["Order Line"].update(onSubmit="s"), "onSubmit"),
    (lambda n: n["Order"]["tables"].pop("tags"), "its tables are"),
    (lambda n: n["Order"]["tables"].update(lines="Other Line"), "its tables are"),
    (lambda n: n["Order"]["tables"].update(more="Order Line"), "its tables are"),
    (lambda n: n["Order"]["namesRecords"].remove("about_type"), "namesRecords"),
    (lambda n: n["Order"]["namesRecords"].remove("party_kind"), "namesRecords"),
    (lambda n: n["Order"].update(reason=""), "needs a reason"),
    (lambda n: n["Unit"].update(read="traced"), "needs a reason"),
    (lambda n: n["Unit"].update(neededBy=[]), "needs a reason"),
])
def test_each_difference_is_reported(change, says):
    data = _list()
    change(data["names"])
    found = _problems(data)
    assert found and any(says in p for p in found), found


@pytest.mark.parametrize("name", ["Order", "order", "Order  "])
def test_a_name_on_a_refused_list_too_is_reported(name):
    assert any("is in engineConfigRecords" in p for p in _problems(_list(), refused=[name]))


def test_a_pin_that_moved_is_reported():
    data = _list()
    data["readAt"]["erpnext"] = "x"
    assert any("read every entry again" in p for p in _problems(data))


def test_the_real_list_agrees_with_the_refused_lists_and_the_pins():
    """A pin that moves turns this red: read every entry of the list again, then set readAt."""
    refused = {A.key(n) for part in A.REFUSED for n in RIGID[part]}
    assert REAL["readAt"] == C.pinned() and [n for n in REAL["names"] if A.key(n) in refused] == []


@pytest.mark.skipif(not os.environ.get("ENGINE_SOURCE_DIR"), reason="needs the pinned source")
def test_the_real_list_fits_the_pinned_source():
    src = C.Source(Path(os.environ["ENGINE_SOURCE_DIR"]), C.SHIPPED)
    assert A.problems(src, REAL, RIGID, C.pinned()) == []
    wrong = copy.deepcopy(REAL)
    wrong["names"]["Sales Order"]["tables"].pop("taxes")
    assert len(A.problems(src, wrong, RIGID, C.pinned())) == 1
