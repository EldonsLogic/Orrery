"""OPR-004: a call that names a file is refused until the check of the file's owner is built. Made-up data."""
import pytest
from authz_world import World, args_for, code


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
    assert (code(r), r["error"]["details"]) == ("invalid_arguments", {"fields": ["/invoice_scan"]})
    assert w.audit.records[-1]["denied_by"] == "file_unproven" and w.data.calls == []
    assert code(w.call("boss", "purchase_invoice.update", update())) == "ok"


def test_also_on_a_new_record_and_for_whoever_asks(w):
    tool = w.tool("purchase_invoice.create")
    args = args_for(tool, ("branch_jeddah",), lambda e: "R-1")
    assert "invoice_scan" not in args
    for role in tool["requires"]["roles"]:
        w.member("boss", role)
        r = w.call("boss", tool["name"], {**args, "invoice_scan": "FILE-1"})
        assert code(r) != "ok" and "file" not in str(r["error"])
    assert w.data.calls == []


def test_a_file_in_a_row_is_refused_too(bp, tmp_path):
    w = World(bp, tmp_path)
    w.member("boss", "accountant")
    w.data.put("purchase_invoice", "R-1", places=("branch_jeddah",))
    scan = {"type": "string", "x-attachment": True}
    for tools in (w.tools, w.plans["t-a"].tools):
        tool = next(t for t in tools if t["name"] == "purchase_invoice.update")
        tool["input_schema"]["properties"]["papers"] = {
            "type": "array", "items": {"type": "object", "additionalProperties": False, "properties": {"scan": scan}}}
    r = w.make_service(w.tools).call(w.req("boss", "purchase_invoice.update", update(papers=[{"scan": "FILE-1"}])))
    assert (code(r), r["error"]["details"]) == ("invalid_arguments", {"fields": ["/papers/0/scan"]}) and w.data.calls == []
