"""OPR-008 (ADR-0168 item 3): the model of a chat sees only the reports and metrics that one of the caller's roles may ask
for, as `requires_by_value` of the tool definition says. What it is not shown it cannot tell the person."""
import copy
import json

import pytest
from conftest import OPERATE, Script, reply

from metrics import default_registry
from runtime import AgentLoop, Caller, Limits, MemoryTraceStore, SequentialIds, TickClock, resolve_allowlist
from toolapi.generate import generate_tool_api

BLUEPRINT = json.loads((OPERATE.parent / "blueprint/fixtures/trading-distribution.blueprint.json").read_text(encoding="utf-8"))
TOOLS = list(generate_tool_api(BLUEPRINT, metrics=default_registry()).tools)
REPORTS = {r["id"]: set(r["visibleToRoles"]) for r in BLUEPRINT["reports"]}


def shown(tool, arg, roles, tools=TOOLS):
    spec = resolve_allowlist(tools, roles).menu.get(tool)
    return spec and spec.input_schema["properties"][arg]["enum"]


def test_an_accountant_is_shown_only_the_reports_shared_with_accountants():
    assert shown("report.run", "report_id", ("accountant",)) == ["payables_aging", "receivables_aging", "vat_summary"]
    assert len(REPORTS) == 6


@pytest.mark.parametrize("roles", [("owner",), ("general_manager",), ("sales_rep",), ("accountant", "sales_rep"), ("purchasing_officer", "accountant")])
def test_every_role_is_shown_the_reports_it_reads_and_several_roles_those_of_each(roles):
    assert shown("report.run", "report_id", roles) == sorted(r for r, readers in REPORTS.items() if readers & set(roles))


def test_metrics_are_shown_by_role_too():
    tools = copy.deepcopy(TOOLS)
    metric = next(t for t in tools if t["name"] == "metric.query")
    assert shown("metric.query", "metric", ("accountant",), tools) == sorted(default_registry())
    metric["requires_by_value"]["roles"]["sales.revenue"] = ["owner"]
    assert "sales.revenue" not in shown("metric.query", "metric", ("accountant",), tools)
    assert "sales.revenue" in shown("metric.query", "metric", ("owner",), tools)


def test_the_request_to_the_model_names_no_other_report():
    model = Script(reply("done"))
    loop = AgentLoop(model=model, tools=None, allow=resolve_allowlist(TOOLS, ("accountant",)), limits=Limits(), clock=TickClock(),
                     ids=SequentialIds(), traces=MemoryTraceStore())
    list(loop.stream(caller=Caller("t_acme", "u_1", ("accountant",), "s1"), run_id="r1", user_text="which reports are there?"))
    seen = json.dumps([[t.name, t.description, t.input_schema] for t in model.requests[0].tools])
    assert "vat_summary" in seen and not any(r in seen for r, readers in REPORTS.items() if "accountant" not in readers)


def test_the_definitions_of_the_company_stay_as_they_are():
    before = copy.deepcopy(TOOLS)
    allow = resolve_allowlist(TOOLS, ("accountant",))
    assert TOOLS == before and set(allow.defs["report.run"]["input_schema"]["properties"]["report_id"]["enum"]) == set(REPORTS)


@pytest.mark.parametrize("wants_a_person", [True, False])
def test_what_the_roles_may_ask_for_and_who_confirms_it_hold_together(wants_a_person):
    """OPR-004: nothing left to ask for means no tool, whoever would confirm the call; and a tool that wants a person is
    proposed, with only the values of these roles."""
    tools = copy.deepcopy(TOOLS)
    for name in ("report.run", "metric.query"):
        t = next(t for t in tools if t["name"] == name)
        t["approval"]["agent_required"] = wants_a_person
        t["requires"]["roles"] = sorted({*t["requires"]["roles"], "clerk"})  # may use the tool, but no value of it
    allow = resolve_allowlist(tools, ("accountant",))
    assert {allow.menu[n].mode for n in ("report.run", "metric.query")} == {"propose" if wants_a_person else "run"}
    assert shown("report.run", "report_id", ("accountant",), tools) == ["payables_aging", "receivables_aging", "vat_summary"]
    assert not {"report.run", "metric.query"} & set(resolve_allowlist(tools, ("clerk",)).menu)


def broken(change):
    tools = copy.deepcopy(TOOLS)
    change(next(t for t in tools if t["name"] == "report.run"))
    return tools


@pytest.mark.parametrize("change", [
    lambda t: t.pop("requires_by_value"), lambda t: t.update(requires_by_value=None), lambda t: t["requires_by_value"].pop("roles"),
    lambda t: t["requires_by_value"].update(argument="period"), lambda t: t["requires_by_value"].update(argument=["report_id"]),
    lambda t: t["requires_by_value"]["roles"].pop("vat_summary"), lambda t: t["requires_by_value"]["roles"].update(vat_summary=None),
    lambda t: t["input_schema"]["properties"]["report_id"].pop("enum"), lambda t: t.update(input_schema=None),
    lambda t: t["requires_by_value"].update(roles={r: ["owner"] for r in REPORTS})])
def test_a_tool_that_leaves_open_who_may_ask_for_what_is_not_shown(change):
    allow = resolve_allowlist(broken(change), ("accountant",))
    assert "report.run" not in allow.menu and allow.classify("report.run", {"report_id": "vat_summary"}, False).kind == "refused"
    assert "metric.query" in allow.menu  # the other tools go on
