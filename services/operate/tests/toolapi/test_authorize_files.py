"""OPR-004: a call that names a file is refused until the check of the file's owner is built. Made-up data."""
import pytest
from authz_world import World, args_for, code

from toolapi.errors import _FORBIDDEN, refusal_text


@pytest.fixture
def w(bp, tmp_path):
    world = World(bp, tmp_path)
    world.member("boss", "accountant")
    for entity in ("supplier", "purchase_invoice", "purchase_order"):
        world.data.put(entity, "R-1", places=("branch_jeddah",))
    return world


def update(**more):
    return {"id": "R-1", "expected_version": 1, **more}


def test_a_file_in_an_attachment_field_is_refused_with_its_place(w):
    r = w.call("boss", "purchase_invoice.update", update(invoice_scan="FILE-1"))
    assert (code(r), r["error"]["details"]) == (
        "invalid_arguments", {"fields": ["/invoice_scan"], "reason": "file"})
    assert w.audit.records[-1]["denied_by"] == "file_unproven" and w.data.calls == []
    assert code(w.call("boss", "purchase_invoice.update", update())) == "ok"


def test_also_on_a_new_record_and_for_whoever_asks(w):
    tool = w.tool("purchase_invoice.create")
    args = args_for(tool, ("branch_jeddah",), lambda e: "R-1")
    assert "invoice_scan" not in args
    for role in tool["requires"]["roles"]:
        w.member("boss", role)
        r = w.call("boss", tool["name"], {**args, "invoice_scan": "FILE-1"})
        assert code(r) != "ok" and "FILE-1" not in str(r["error"])
    assert w.data.calls == []


@pytest.fixture
def rows(w):
    """A purchase invoice whose rows can hold a file."""
    for tools in (w.tools, w.plans["t-a"].tools):
        for verb in ("create", "update"):
            tool = next(t for t in tools if t["name"] == f"purchase_invoice.{verb}")
            tool["input_schema"]["properties"]["papers"] = {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "properties": {"scan": {"type": "string", "x-attachment": True}, "page": {"type": "integer"}}}}
    w.service = w.make_service(w.tools)
    return w


def test_a_file_in_a_row_is_refused_too(rows):
    r = rows.call("boss", "purchase_invoice.update", update(papers=[{"scan": "FILE-1"}]))
    assert code(r) == "invalid_arguments" and "/papers/0/scan" in r["error"]["details"]["fields"] and rows.data.calls == []


@pytest.mark.parametrize("papers", [[{"scan": "FILE-1", "page": 2}], [{"page": 2}], [{}], []])
def test_rows_that_can_hold_a_file_stay_out_of_a_change(rows, papers):
    """Rows are sent whole: a file that is sent back cannot be proven, and a row sent without it would lose it."""
    r = rows.call("boss", "purchase_invoice.update", update(papers=papers))
    assert (code(r), r["error"]["details"]["reason"]) == ("invalid_arguments", "file")
    assert "/papers" in r["error"]["details"]["fields"] and rows.data.calls == []
    assert rows.audit.records[-1]["denied_by"] == "file_unproven"


def test_the_rest_of_the_record_and_rows_without_a_file_column_are_changed(rows):
    assert code(rows.call("boss", "purchase_invoice.update", update(notes="made up"))) == "ok"
    line = {"item": "R-1", "quantity": "1", "unit_cost": {"currency": "SAR", "value": "1"}}
    rows.data.put("item", "R-1")
    assert code(rows.call("boss", "purchase_invoice.update", update(lines=[line]))) == "ok"


def test_a_new_record_may_have_such_rows_without_a_file(rows):
    args = args_for(rows.tool("purchase_invoice.create"), ("branch_jeddah",), lambda e: "R-1")
    rows.data.put("item", "R-1")
    assert code(rows.call("boss", "purchase_invoice.create", {**args, "papers": [{"page": 2}]})) == "ok"
    r = rows.call("boss", "purchase_invoice.create", {**args, "papers": [{"scan": "FILE-1"}]})
    assert r["error"]["details"] == {"fields": ["/papers/0/scan"], "reason": "file"}


def test_a_record_out_of_reach_is_told_before_the_file(w):
    r = w.call("boss", "purchase_invoice.update", {"id": "NOPE", "expected_version": 1, "invoice_scan": "FILE-1"})
    assert (code(r), r["error"]["details"]) == ("not_found", {})


def test_the_person_reads_what_to_do_with_the_file(w):
    """One sentence for the file, another for every other value that cannot be used."""
    told = w.call("boss", "purchase_invoice.update", update(invoice_scan="FILE-1"))["error"]
    en, ar = (refusal_text(told["code"], x, told["details"]) for x in ("en", "ar"))
    assert "Leave out the file field" in en and "a whole list" in en and "حقل الملف" in ar and "القائمة كلها" in ar
    other = w.call("boss", "purchase_invoice.update", update(nothing="x"))["error"]
    assert "reason" not in other["details"] and refusal_text(other["code"], "en", other["details"]) != en
    assert not any(_FORBIDDEN.search(t) for t in (en, ar))
