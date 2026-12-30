"""OPR-026: field-level permissions and excluded documents on tool results before AI context or search."""
import copy
import json
from pathlib import Path

import pytest

from privacy.fields import WITHHELD, entity_class, field_class, filter_result
from privacy.gate import PrivacyModelPort
from runtime import (AgentLoop, Caller, Limits, MemoryTraceStore, ModelReply, SequentialIds, TickClock, ToolCall,
                     ToolResponse, Usage, resolve_allowlist)
from toolapi import generate_tool_api

FIXTURE = Path(__file__).resolve().parents[3] / "blueprint/fixtures/trading-distribution.blueprint.json"
ROW = {"type": "object", "additionalProperties": False, "properties": {
    "id": {"type": "string"}, "employee_name": {"type": "string"}, "department": {"type": "string"},
    "mobile": {"type": "string"}, "basic_salary": {"type": "number"}, "iqama_number": {"type": "string"},
    "bank_account_no": {"type": "string"}, "private_note": {"type": "string"}}}
for _field in ROW["properties"].values():
    _field["x-made-of"] = []  # typed by a person, as a generated tool says
EMPLOYEE_GET = {"name": "employee.get", "entity": "employee", "output_schema": ROW, "risk_class": "R0",
                "agent_creatable": True, "requires": {"roles": ["hr", "manager"]}, "description": "employee",
                "input_schema": {"type": "object"},
                "field_access": {"hidden_by_role": {"hr": ["private_note"], "manager": ["department", "private_note"]},
                                 "read_only_by_role": {}, "unread_by_role": {}}}
EMPLOYEE_LIST = {**EMPLOYEE_GET, "name": "employee.list", "output_schema": {"type": "object", "properties": {
    "rows": {"type": "array", "items": ROW}, "next_cursor": {"type": "string"}}}}
RECORD = {"id": "EMP-7", "employee_name": "Sara", "department": "Sales", "mobile": "+966551234567",
          "basic_salary": 18500, "iqama_number": "2345678901", "bank_account_no": "SA0380000000608010167519",
          "private_note": "CANARY-NOTE", "undeclared": "CANARY-EXTRA"}


def test_salary_identity_bank_hidden_and_undeclared_fields_dropped():
    assert filter_result(EMPLOYEE_GET, ("hr",), RECORD) == {"id": "EMP-7", "employee_name": "Sara",
                                                           "department": "Sales", "mobile": "+966551234567"}


def test_hidden_by_any_caller_role_is_dropped():
    out = filter_result(EMPLOYEE_GET, ("hr", "manager"), RECORD)
    assert "department" not in out and out["employee_name"] == "Sara"


def test_a_hidden_field_of_a_row_is_dropped_from_the_rows_only():
    typed = {"type": "string", "x-made-of": []}
    row = {"type": "object", "properties": {"note": typed, "city": typed}}
    schema = {"type": "object", "properties": {**ROW["properties"], "note": typed, "trips": {"type": "array", "x-rows-of": "trip", "items": row}}}
    get = {**EMPLOYEE_GET, "output_schema": schema, "field_access": {"hidden_by_role": {"hr": ["trips.note"]}, "unread_by_role": {}}}
    rows = {**get, "output_schema": {"type": "object", "properties": {"rows": {"type": "array", "items": schema}}}}
    record = {"id": "EMP-7", "note": "shown", "trips": [{"note": "CANARY", "city": "Jeddah"}]}
    want = {"id": "EMP-7", "note": "shown", "trips": [{"city": "Jeddah"}]}
    assert filter_result(get, ("hr",), record) == want and filter_result(rows, ("hr",), {"rows": [record]}) == {"rows": [want]}


def test_list_rows_filtered_and_bad_rows_left_out():
    out = filter_result(EMPLOYEE_LIST, ("hr",), {"rows": [RECORD, "junk", RECORD], "next_cursor": "c2"})
    assert out["next_cursor"] == "c2" and len(out["rows"]) == 2
    assert all("basic_salary" not in r and "private_note" not in r for r in out["rows"])


@pytest.mark.parametrize("entity", ["salary_slip", "salary_structure", "payroll_entry", "payslip", "employee_document",
                                    "passport", "iqama_record", "wps_file", "SalarySlip"])
def test_payroll_and_identity_documents_withheld(entity):
    assert entity_class(entity) is not None
    assert filter_result({**EMPLOYEE_GET, "entity": entity}, ("hr",), RECORD) == WITHHELD


@pytest.mark.parametrize("tool", [None, "x", {**EMPLOYEE_GET, "field_access": None},
                                  {**EMPLOYEE_GET, "field_access": {"hidden_by_role": {}, "read_only_by_role": {}}},
                                  {**EMPLOYEE_GET, "field_access": {"hidden_by_role": {"hr": "private_note"}, "unread_by_role": {}}},
                                  {**EMPLOYEE_GET, "entity": 7}, {**EMPLOYEE_GET, "output_schema": None}])
def test_fail_closed_on_malformed_definitions(tool):
    assert filter_result(tool, ("hr",), RECORD) == WITHHELD


def test_role_ids_as_a_string_is_refused():
    assert filter_result(EMPLOYEE_GET, "hr", RECORD) == WITHHELD


def test_platform_tool_without_entity_passes_through():
    metric = {"name": "metric.query", "entity": None, "requires": {"roles": ["owner"]}}
    assert filter_result(metric, ("owner",), {"value": "10.00"}) == {"value": "10.00"}


@pytest.mark.parametrize("name, cls", [("basic_salary", "salary"), ("housingAllowance", "salary"),
                                       ("net_pay", "salary"), ("national_id", "identity_document"),
                                       ("passport_no", "identity_document"), ("date_of_birth", "identity_document"),
                                       ("iban", "bank_details"), ("customer_name", None), ("date_of_joining", None)])
def test_field_classes(name, cls):
    assert field_class(name) == cls


def test_generated_tool_api_field_access_is_honoured():
    bp = json.loads(FIXTURE.read_text())
    for r in bp["roles"]:
        for p in r["permissions"]:
            if r["id"] == "sales_rep" and p["entity"] == "customer":
                p["hiddenFields"] = ["payment_terms_days"]
    tool = next(t for t in generate_tool_api(bp).tools if t["name"] == "customer.get")
    rec = {"id": "C-1", "customer_name": "Acme", "payment_terms_days": 30}
    assert "payment_terms_days" not in filter_result(tool, ("sales_rep",), rec)
    assert filter_result(tool, ("owner",), copy.deepcopy(rec))["payment_terms_days"] == 30


class Script:
    model_id, prompt_version = "fake-model", "p1"

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def complete(self, request):
        self.requests.append(request)
        return self.replies.pop(0)


class Tools:
    def __init__(self, record=RECORD):
        self.record = record

    def call(self, req):
        return ToolResponse("ok", dict(self.record), audit_id="aud_1")


def _reply(text="", calls=()):
    return ModelReply(text, tuple(ToolCall(f"c{i}", n, a) for i, (n, a) in enumerate(calls)),
                      Usage(10, 5, 0, 1, "fake-model", "mid"))


def _run(market):
    model = Script(_reply("", [("employee.get", {"id": "EMP-7"})]), _reply("done"))
    loop = AgentLoop(model=PrivacyModelPort(model, market), tools=Tools(),
                     allow=resolve_allowlist([EMPLOYEE_GET], ("hr",)), limits=Limits(), clock=TickClock(),
                     ids=SequentialIds(), traces=MemoryTraceStore())
    res = loop.run(caller=Caller("t_acme", "u_1", ("hr",), "s1"), run_id="run_1",
                   user_text="email me at me@example.com", instructions="SYS")
    return model, res


def test_canary_values_never_reach_the_model():
    model, res = _run("SA")
    assert res.status == "completed" and len(model.requests) == 2
    blob = repr(model.requests)
    for planted in ("18500", "2345678901", "SA0380000000608010167519", "CANARY-NOTE", "CANARY-EXTRA",
                    "966551234567", "me@example.com"):
        assert planted not in blob
    assert "Sara" in blob and "pd" in model.requests[1].data[0].flags


def test_the_chat_knows_what_the_other_records_of_the_plan_hide():
    """A perk made of a link to a grade, whose step this role may not see: both definitions are the tenant's."""
    schema = copy.deepcopy(ROW)
    schema["properties"].update(grade={"type": "string", "x-entity-ref": "grade", "x-made-of": []},
                                perk={"type": "string", "x-made-of": ["grade"]})
    get = {**EMPLOYEE_GET, "output_schema": schema, "field_access": {"hidden_by_role": {}, "read_only_by_role": {}, "unread_by_role": {}}}
    grade = {**EMPLOYEE_GET, "name": "grade.get", "entity": "grade", "output_schema": {"type": "object", "properties": {
        "id": {"type": "string", "x-made-of": []}, "step": {"type": "string", "x-made-of": []}}}}
    for hides, sent in (({}, True), ({"hr": ["step"]}, False)):
        both = [get, {**grade, "field_access": {"hidden_by_role": hides, "read_only_by_role": {}, "unread_by_role": {}}}]
        model = Script(_reply("", [("employee.get", {"id": "EMP-7"})]), _reply("done"))
        tools = Tools({**RECORD, "perk": "CANARY-PERK"})
        AgentLoop(model=PrivacyModelPort(model, "SA"), tools=tools, allow=resolve_allowlist(both, ("hr",)), limits=Limits(),
                  clock=TickClock(), ids=SequentialIds(), traces=MemoryTraceStore()).run(
            caller=Caller("t_acme", "u_1", ("hr",), "s1"), run_id="run_1", user_text="hello", instructions="SYS")
        assert ("CANARY-PERK" in repr(model.requests)) is sent and "Sara" in repr(model.requests)


def test_canary_egypt_run_makes_no_model_call():
    model, res = _run("EG")
    assert model.requests == []
    assert (res.status, res.stop_reason, res.error_code) == ("stopped", "market", "ai_unavailable_market")


def test_report_rows_drop_salary_identity_and_bank_keys_and_columns():
    out = filter_result({"name": "report.run", "entity": None, "requires": {"roles": ["owner"]}}, ("owner",), {
        "columns": ["employee_name", "basic_salary", {"id": "iqama_number"}, "department"],
        "rows": [{"employee_name": "Sara", "basic_salary": 18500, "iqama_number": "2345678901",
                  "bank_account_no": "x", "department": "Sales"}]})
    assert out == {"columns": ["employee_name", "department"], "rows": [{"employee_name": "Sara",
                                                                        "department": "Sales"}]}


def test_approval_rows_drop_nested_salary_fields():
    out = filter_result({"name": "approval.list_mine", "entity": None, "requires": {"roles": ["hr"]}}, ("hr",),
                        {"rows": [{"id": "ap_1", "record": {"employee": "Sara", "gross_pay": 20000, "passport": "P1"}}]})
    assert out == {"rows": [{"id": "ap_1", "record": {"employee": "Sara"}}]}


@pytest.mark.parametrize("bad", [{"a": object()}, {"a": {1: "x"}}])
def test_entityless_non_json_or_odd_keys(bad):
    out = filter_result({"name": "report.run"}, ("owner",), bad)
    assert out == WITHHELD or out == {"a": {}}


REPORT = {"name": "report.run", "entity": None, "requires": {"roles": ["owner"]}}


def test_entityless_array_rows_under_any_key_are_withheld():
    """Independent review of round 3: array rows outside `rows` kept a salary value in place, unlabelled."""
    assert filter_result(REPORT, ("owner",), {"rows": [], "result": [["Sara", 9000]],
                                              "columns": ["employee", "salary"]}) == WITHHELD


def test_entityless_array_rows_nested_in_a_row_are_withheld():
    assert filter_result(REPORT, ("owner",), {"rows": [{"data": [["salary", 9000]]}]}) == WITHHELD


def test_entityless_identifier_shaped_keys_are_dropped():
    """Keys are not masked later (`mask_value` keeps keys), so a key that is itself an identifier is left out."""
    out = filter_result(REPORT, ("owner",), {"rows": [{"sara@example.com": 5, "0501234567": 2, "department": "Sales"}],
                                             "columns": ["department"]})
    assert out == {"rows": [{"department": "Sales"}], "columns": ["department"]}


@pytest.mark.parametrize("result", [
    {"columns": ["employee", "salary"], "values": ["Sara", 9000]},
    {"columns": ["employee", "salary"], "rows": [{"cells": ["Sara", 9000]}]},
    {"columns": [{"fieldname": "salary"}, "employee"], "data": {"values": [9000, "Sara"]}},
    {"meta": {"columns": ["employee", "salary"]}, "values": ["Sara", 9000]},
])
def test_entityless_flat_positional_list_beside_a_dropped_column_is_withheld(result):
    """Independent re-check of round 4: a flat list kept a salary value in place after its column name was removed."""
    assert filter_result(REPORT, ("owner",), result) == WITHHELD


def test_entityless_flat_list_is_kept_when_no_column_is_dropped():
    result = {"columns": ["employee", "department"], "values": ["Sara", "Sales"], "rows": [{"tags": ["a", "b"]}]}
    assert filter_result(REPORT, ("owner",), result) == result


def test_entityless_object_rows_beside_a_dropped_column_are_kept():
    out = filter_result(REPORT, ("owner",), {"columns": ["employee", "salary"],
                                             "rows": [{"employee": "Sara", "salary": 9000}]})
    assert out == {"columns": ["employee"], "rows": [{"employee": "Sara"}]}


def test_entityless_too_deep_is_withheld():
    deep = v = {}
    for _ in range(12):
        v["n"] = {}
        v = v["n"]
    assert filter_result({"name": "report.run"}, ("owner",), deep) == WITHHELD


def test_identifier_at_truncation_boundary_is_masked_before_truncation():
    from runtime import Limits as L
    model = Script(_reply("", [("employee.get", {"id": "EMP-7"})]), _reply("done"))

    class Long:
        def call(self, req):
            return ToolResponse("ok", {"id": "EMP-7", "employee_name": "x" * 40 + " 2345678901"}, audit_id="a")
    loop = AgentLoop(model=PrivacyModelPort(model, "SA"), tools=Long(),
                     allow=resolve_allowlist([EMPLOYEE_GET], ("hr",)), limits=L(max_result_chars=60),
                     clock=TickClock(), ids=SequentialIds(), traces=MemoryTraceStore())
    loop.run(caller=Caller("t_acme", "u_1", ("hr",), "s1"), run_id="r", user_text="hi", instructions="SYS")
    assert "23456" not in repr(model.requests)


COLS = ["employee", "salary"]


@pytest.mark.parametrize("result", [
    {"columns": COLS, "rows": [{"0": "Sara", "1": 9000}]},  # (a) rows keyed by column index
    {"columns": COLS, "rows": [{"c0": "Sara", "c1": 9000}]},
    {"columns": [{"fieldname": "employee", "index": 0}, {"fieldname": "salary", "index": 1}],
     "rows": [{"0": "Sara", "1": 9000}]},
    {"columns": COLS, "rows": [{"columns": ["Sara", 9000]}]},  # (b) a list under a key named `columns`
    {"columns": COLS, "data": {"columns": ["Sara", 9000]}},
    {"header": {"columns": COLS}, "columns": ["Sara", 9000]},
    {"columns": [{"fieldname": "employee", "label": "Employee"}, {"fieldname": "amt", "label": "Salary"}],
     "rows": [{"employee": "Sara", "amt": 9000}]},  # (c) a column dropped by its label only
    {"columns": [{"id": "col_1", "label": "Employee"}, {"id": "col_2", "label": "Salary"}],
     "rows": [{"col_1": "Sara", "col_2": 9000}]},
    {"columns": COLS, "row": "Sara,9000"},  # (d) a delimited string
    {"columns": COLS, "v0": "Sara", "v1": 9000},
    {"columns": COLS, "series": [{"data": [{"x": "Sara", "y": 9000}]}]},
    {"columns": ["employee", "salary", "Sara", 9000]},
    {"columns": [{"fieldname": "salary"}, {"fieldname": "employee", "v": 9000}]},
])
def test_entityless_dropped_column_with_no_dropped_key_is_withheld(result):
    """Re-check of round 5: a dropped column whose value stays under another key, an index or a string. A dropped
    `columns` entry must match a key dropped somewhere in the result (the rows are keyed by that name), else the
    whole result is withheld."""
    assert filter_result(REPORT, ("owner",), result) == WITHHELD


@pytest.mark.parametrize("result", [
    {"a": {"b": {"columns": COLS}}, "x": {"values": ["Sara", 9000]}},
    {"columns": COLS, "names": ["Sara"], "amounts": [9000]},
    {"columns": COLS, "values": ("Sara", 9000)},
    {"columns": COLS, "data": ["Sara", 9000]},
    {"columns": COLS, "result": {"items": ["Sara", 9000]}},
    {"columns": [{"label": "Employee"}, {"label": "Salary"}], "values": ["Sara", 9000]},
    {"columns": [{"id": "employee"}, {"id": "basic_salary"}], "values": ["Sara", 9000]},
    {"columns": COLS, "items": [{"employee": "Sara"}, 9000]},
    {"columns": COLS, "values": [None, 9000]},
    {"values": ["Sara", 9000], "columns": COLS},
    {"sheets": [{"columns": COLS, "values": ["Sara", 9000]}]},
    {"sheets": [{"columns": COLS}, {"values": ["Sara", 9000]}]},
    {"columns": COLS, "data": {"employee": ["Sara"], "amount": [9000]}},
    {"columns": ["Employee", "Salary"], "values": ["Sara", 9000]},
    {"columns": ["employee"], "meta": {"columns": COLS}, "values": ["Sara", 9000]},
    {"columns": [{"name": "employee", "values": ["Sara"]}, {"name": "salary", "values": [9000]}]},
    {"columns": ["employee", "salary", ["Sara", 9000]]},
    {"columns": ["employee", "iban"], "values": ["Sara", "SA0380000000608010167519"]},
    {"columns": COLS, "total": [9000]},
])
def test_entityless_earlier_position_shapes_stay_withheld(result):
    """The shapes the round-5 re-check found withheld stay withheld under the round-6 rule."""
    assert filter_result(REPORT, ("owner",), result) == WITHHELD


@pytest.mark.parametrize("result, expected", [
    ({"rows": [{"employee": "Sara", "department": "Sales"}]}, None),
    ({"series": [{"period": "2026-01", "value": 5}]}, None),
    ({"dimensions": ["department"], "series": [{"department": "Sales", "value": 5}]}, None),
    ({"rows": [{"id": "ap_1", "doctype": "Expense Claim", "status": "Pending"}]}, None),
    ({"columns": [{"fieldname": "employee", "label": "Employee"}, {"fieldname": "basic_salary", "label": "Basic"}],
      "rows": [{"employee": "Sara", "basic_salary": 9000}]},
     {"columns": [{"fieldname": "employee", "label": "Employee"}], "rows": [{"employee": "Sara"}]}),
    ({"columns": COLS, "rows": [], "values": []}, {"columns": ["employee"], "rows": [], "values": []}),
    ({}, None),
    ([{"employee": "Sara"}], None),
])
def test_entityless_legitimate_outputs_pass(result, expected):
    assert filter_result(REPORT, ("owner",), result) == (result if expected is None else expected)
