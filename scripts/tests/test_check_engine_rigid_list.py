"""scripts/check_engine_rigid_list.py (BPL-047): the search finds each kind of record in a small made-up source, and the
list, the reasons and the pins agree. With ENGINE_SOURCE_DIR (the pinned frappe, erpnext and hrms) the real source is
compared too; the script itself downloads it."""
import json
import os
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import check_engine_rigid_list as C  # noqa: E402

DATA = json.loads(C.LIST.read_text(encoding="utf-8"))


def _record(root, app, name, code="", fields=(), **extra):
    scrubbed = name.lower().replace(" ", "_")
    at = root / app / app / "mod" / "doctype" / scrubbed
    at.mkdir(parents=True)
    kind = {"doctype": "DocType", "name": name, "fields": list(fields), **extra}
    (at / f"{scrubbed}.json").write_text(json.dumps(kind), encoding="utf-8")
    body = f"import frappe\nfrom frappe.model.document import Document\nclass {name.replace(' ', '')}(Document):\n    pass\n"
    (at / f"{scrubbed}.py").write_text(body + code, encoding="utf-8")


def _method(name, *lines):
    return f"    def {name}(self):\n" + "".join(f"        {line}\n" for line in lines)


def _table(row):
    return {"fieldname": "rows", "fieldtype": "Table", "options": row}


@pytest.fixture
def source(tmp_path):
    for app in C.APPS:
        (tmp_path / app / app).mkdir(parents=True)
    (tmp_path / "frappe/frappe/__init__.py").write_text("def sendmail(**kw):\n    pass\ndef enqueue(method, **kw):\n    pass\n")
    (tmp_path / "erpnext/erpnext/helper.py").write_text(
        "import frappe\nfrom frappe import enqueue\ndef tell(doc):\n    enqueue(method=frappe.sendmail)\n"
        "def hooked(doc, method=None):\n    tell(doc)\n"
        "def job():\n    for d in frappe.get_all('Rota'):\n        frappe.new_doc('Made').insert()\n"
        "def quiet():\n    frappe.get_all('Plain')\n")
    (tmp_path / "erpnext/erpnext/hooks.py").write_text(
        "doc_events = {('Hooked', 'Other Hooked'): {'on_submit': ['erpnext.helper.hooked']}}\n"
        "scheduler_events = {'daily': ['erpnext.helper.job', 'erpnext.helper.quiet']}\n")
    _record(tmp_path, "frappe", "User")
    _record(tmp_path, "frappe", "ToDo")
    _record(tmp_path, "erpnext", "Plain", _method("validate", "self.total = 1"), [_table("Shared Row")])
    _record(tmp_path, "erpnext", "Button", _method("send_now", "frappe.sendmail()"))
    _record(tmp_path, "erpnext", "Mailer", _method("on_submit", "self.go()") + _method("go", "frappe.sendmail()"),
            [_table("Mail Row"), _table("Shared Row")])
    _record(tmp_path, "erpnext", "Far Mailer", _method("validate", "from erpnext.helper import tell", "tell(self)"))
    _record(tmp_path, "erpnext", "Maker", _method("after_insert", "frappe.get_doc({'doctype': 'Mailer'}).submit()"))
    _record(tmp_path, "erpnext", "Granter", _method("on_update", "frappe.get_doc({'doctype': 'User'}).insert()"))
    _record(tmp_path, "erpnext", "Setter", _method("on_update", "frappe.make_property_setter({})"))
    _record(tmp_path, "erpnext", "Caller", _method("validate", "import requests", "requests.get('https://example.com')"))
    _record(tmp_path, "erpnext", "Formula", fields=[{"fieldname": "f", "fieldtype": "Code", "options": "PythonExpression"}])
    _record(tmp_path, "erpnext", "Template", _method("validate", "validate_template(self.text)"))
    for name in ("Hooked", "Other Hooked", "Rota", "Made", "Mail Row", "Shared Row"):
        _record(tmp_path, "erpnext", name)
    _record(tmp_path, "hrms", "Noticed")
    notice = tmp_path / "hrms/hrms/mod/notification/a_notice"
    notice.mkdir(parents=True)
    (notice / "a_notice.json").write_text(json.dumps({"doctype": "Notification", "document_type": "Noticed"}))
    return C.Source(tmp_path)


EXPECTED = {"User", "Mailer", "Far Mailer", "Maker", "Granter", "Setter", "Caller", "Formula", "Template", "Hooked",
            "Other Hooked", "Rota", "Made", "Noticed"}


def _list(names, **switches):
    return {"ledgerRecords": [], "ledgerRepostRecords": [], "engineConfigRecords": sorted(names), "switchFields": switches}


def test_the_search_finds_each_kind_of_record(source):
    assert set(C.found(source, {"User"})) == EXPECTED
    assert C.rows_of(source, EXPECTED) == {"Mail Row"}  # Shared Row also stands on a record that is not listed
    assert C.problems(source, _list(EXPECTED | {"Mail Row"}), {}, {}) == []


@pytest.mark.parametrize("name", sorted(EXPECTED | {"Mail Row"}))
def test_a_name_that_leaves_the_list_is_reported(source, name):
    bad = C.problems(source, _list((EXPECTED | {"Mail Row"}) - {name}), {}, {})
    assert any(line.startswith(f"{name} is missing from the list") for line in bad)


def test_what_does_not_fit_the_source_is_reported(source):
    full = EXPECTED | {"Mail Row"}

    def bad(names=full, left_out=None, by_hand=None, **switches):
        return C.problems(source, _list(names, **switches), left_out or {}, by_hand or {})
    assert "no reason" in bad(full | {"Button"})[0] and bad(full | {"Button"}, by_hand={"Button": "why"}) == []
    assert any("not in the source" in line for line in bad(full | {"Gone"}, by_hand={"Gone": "why"}))
    assert bad(full - {"Rota"}, {"Rota": "why"}) == []
    assert "LEFT_OUT" in bad(left_out={"Plain": "why"})[0] and "LEFT_OUT" in bad(left_out={"Rota": "why"})[0]
    assert "BY_HAND" in bad(by_hand={"Rota": "why"})[0] and "BY_HAND" in bad(by_hand={"Plain": "why"})[0]
    assert "switch fields" in bad(full - {"Rota"}, {"Rota": C.SWITCH})[0]
    assert bad(Plain=["rows"]) == [] and "switchFields" in bad(Plain=["gone"])[0]


def test_a_job_or_an_app_that_is_not_there_stops_the_search(source, tmp_path):
    source.funcs.pop("erpnext.helper.job")
    with pytest.raises(ValueError):
        C.found(source, set())
    with pytest.raises(ValueError):
        C.Source(tmp_path / "erpnext")


def test_the_list_was_searched_at_the_pinned_commits():
    """A pin that moves turns this red: run scripts/check_engine_rigid_list.py, then set searchedAt."""
    assert DATA["searchedAt"] == C.pinned()


def test_the_reasons_and_the_list_agree():
    listed = {*DATA["engineConfigRecords"], *DATA["ledgerRecords"], *DATA["ledgerRepostRecords"]}
    assert not listed & (C.LEFT_OUT.keys() | C.PLAIN) and C.BY_HAND.keys() <= listed
    assert all(why.strip() for why in (*C.LEFT_OUT.values(), *C.BY_HAND.values()))
    assert {n for n, why in C.LEFT_OUT.items() if why == C.SWITCH} == DATA["switchFields"].keys()


@pytest.mark.skipif(not os.environ.get("ENGINE_SOURCE_DIR"), reason="ENGINE_SOURCE_DIR is not set")
def test_the_list_fits_the_pinned_source():
    assert C.problems(C.Source(Path(os.environ["ENGINE_SOURCE_DIR"])), DATA) == []
