"""OPR-047 (ADR-0126 item 17): a figure covers the whole company, so every way to one gives it only to a person whose
roles cover the whole company and hide nothing, as the live setup says at that moment. The ways: the four routes,
`metric.query` and a report run from the chat. All of them ask the same check (`metrics/rights.py`)."""
import copy
import json
from dataclasses import fields

import pytest
from rr_support import AR_REPORT, NOW, READ_INVOICES, REPORT, SETUP, audit_events, call

from metrics import Principal
from readroutes import Dependencies, Session
from reports import ReportError
from reports.run import SavedReports
from runtime import ToolRequest
from runtime.metric_tool import MetricToolPort

RUN = {"report_id": "monthly_sales", "period": "2026-11", "as_of": "2026-11-21"}
REVENUE = {"metric": "sales.revenue", "period": "2026-11", "currency": "SAR"}
COMPANY = {"type": "company"}
HIDES = [{**READ_INVOICES[0], "hiddenFields": ["total"]}]


def role(rid, scope=COMPANY, permissions=READ_INVOICES, **more):
    return {"id": rid, "scope": scope, "permissions": permissions, **more}


class Ways:
    """One person, asked for the same figures in every way."""

    def __init__(self, make_deps, world, roles, **over):
        self.deps, self.world, self.roles = make_deps(**over), world, frozenset(roles)
        self.deps.verifier.sessions["tok"] = Session("t_acme", "u_1", self.roles, "s9")

    def get(self, path):
        res = call(self.deps, path=path, who="tok")
        return res.status, json.loads(res.body)

    def run(self, **over):
        res = call(self.deps, "POST", "/v1/reports/run", who="tok", body=json.dumps({**RUN, **over}).encode())
        return res.status, json.loads(res.body)

    def tool(self, args=REVENUE):
        return MetricToolPort(self.deps.metrics, blueprint=self.deps.blueprint).call(
            ToolRequest("metric.query", args, "", "t_acme", "u_1", tuple(self.roles), "s9", "r1"))

    def chat_run(self, report_id="monthly_sales"):
        """The rows, or the refusal's code."""
        saved = SavedReports(self.deps.metrics, tenant_profile=self.deps.tenant_profile, now=lambda: NOW,
                             blueprint=lambda t: {**self.deps.blueprint(t), "reports": self.world.reports[t]})
        person = Principal("t_acme", "u_1", self.roles)
        try:
            return saved.run(person, report_id, period="2026-11")["rows"]
        except ReportError as e:
            return e.code

    def no_figure(self, in_chat="RPT-011"):
        assert self.get("/v1/reports") == (200, {"reports": []})
        assert self.run() == (403, {"code": "RPT-005"})
        assert self.get("/v1/departments") == (200, {"departments": []})
        assert self.get("/v1/departments/sales") == (403, {"code": "DEP-001"})
        assert self.get("/v1/departments/accounting") == (403, {"code": "DEP-001"})
        answer = self.tool()
        assert answer.result is None and answer.error["domain"]["code"] == "metric_permission_denied"
        assert self.chat_run() == in_chat
        assert self.world.loads == 0  # no record was read for any of them


NARROW = [{"type": "own_records"}, {"type": "assigned_records"}, {"type": "branch", "values": ["riyadh"]},
          {"type": "warehouse", "values": ["main"]}, {"type": "department", "values": ["sales"]},
          {"type": "company", "values": ["first"]}, {}, None, "company"]


# ---- who gets no figure --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("scope", NARROW)
def test_a_role_that_covers_a_part_of_the_company(make_deps, world, scope):
    world.setup["t_acme"]["roles"] = [role("owner"), role("accountant", scope)]
    Ways(make_deps, world, {"accountant"}).no_figure()


def hidden_by_the_role(setup):
    setup["roles"][1] = role("accountant", permissions=HIDES)


def hidden_by_the_field(setup):
    setup["entities"][0]["fields"][1]["visibleToRoles"] = ["owner"]


def hidden_in_the_rows(setup):
    setup["entities"][0]["relations"] = [{"id": "lines", "target": "invoice_line", "kind": "child_table"}]
    setup["entities"].append({"id": "invoice_line", "fields": [{"id": "cost", "visibleToRoles": ["owner"]}]})


@pytest.mark.parametrize("hide", [hidden_by_the_role, hidden_by_the_field, hidden_in_the_rows])
def test_a_role_with_a_hidden_field(make_deps, world, hide):
    hide(world.setup["t_acme"])
    Ways(make_deps, world, {"accountant"}).no_figure()
    assert Ways(make_deps, world, {"owner"}).tool().result["value"] == "150.55"  # the others go on


@pytest.mark.parametrize("more", [{}, {"canUseChatActions": False}, {"scope": {"type": "own_records"}}])
def test_what_one_role_hides_stays_hidden_from_the_person_with_two(make_deps, world, more):
    world.setup["t_acme"]["roles"].append(role("clerk", permissions=HIDES, **more))
    Ways(make_deps, world, {"owner", "clerk"}).no_figure()


def test_a_wide_role_does_not_widen_the_role_that_reads_the_figure(make_deps, world):
    """The manager covers the company and reads no figure; the accountant reads them and covers one branch."""
    world.setup["t_acme"]["roles"] = [role("manager"), role("accountant", {"type": "branch", "values": ["riyadh"]})]
    both = Ways(make_deps, world, {"manager", "accountant"})
    assert both.get("/v1/reports") == (200, {"reports": []}) and both.run() == (403, {"code": "RPT-005"})
    assert both.get("/v1/departments") == (200, {"departments": []})
    assert both.get("/v1/departments/sales") == (403, {"code": "DEP-001"})
    assert both.tool().error["domain"]["code"] == "metric_unknown" and both.chat_run() == "RPT-005"
    assert world.loads == 0


@pytest.mark.parametrize("roles,in_chat", [((), "RPT-005"), (("ghost",), "RPT-005"), (("owner", "ghost"), "RPT-011")])
def test_a_role_the_setup_does_not_have(make_deps, world, roles, in_chat):
    Ways(make_deps, world, roles).no_figure(in_chat)


def test_a_role_that_left_the_setup_or_is_in_it_twice(make_deps, world):
    owner, setup = Ways(make_deps, world, {"owner"}), world.setup["t_acme"]
    for first in (role("owner", permissions=HIDES), role("owner", {"type": "own_records"}), role("owner")):
        setup["roles"] = [first, role("owner")]
        owner.no_figure()
    setup["roles"] = [role("accountant")]
    owner.no_figure("RPT-005")


@pytest.mark.parametrize("setup", [None, {}, [], {"roles": SETUP["roles"]}, {**SETUP, "roles": [{"id": "owner"}]},
                                   {**SETUP, "roles": [role("owner", permissions=[{"entity": "gone"}])]}])
def test_a_setup_that_cannot_be_read(make_deps, world, setup):
    world.setup["t_acme"] = setup
    ways = Ways(make_deps, world, {"owner"})
    for path in ("/v1/reports", "/v1/departments", "/v1/departments/sales"):
        assert ways.get(path) == (500, {"code": "other"})
    assert ways.run() == (500, {"code": "other"}) and ways.chat_run() == "RPT-007"
    answer = ways.tool()
    assert answer.result is None and answer.error["code"] == "internal_error" and world.loads == 0


def test_without_the_live_setup_or_a_person_nothing_is_asked(make_deps, world):
    """A host that forgot the port is refused before the session is looked at; a tool call without a company or a user
    before any setup is."""
    assert call(make_deps(), path="/v1/reports", who="nobody").status == 401
    assert call(make_deps(blueprint=None), path="/v1/reports", who="nobody").status == 500
    asked = []
    port = MetricToolPort(make_deps().metrics, blueprint=lambda t: asked.append(t) or SETUP)
    for tenant, user in (("", "u_1"), (None, "u_1"), ("t_acme", ""), ("t_acme", None)):
        answer = port.call(ToolRequest("metric.query", REVENUE, "", tenant, user, ("owner",), "s9", "r1"))
        assert answer.result is None and answer.error["domain"]["code"] == "metric_no_principal"
    assert asked == [] and world.loads == 0


@pytest.mark.parametrize("readers", ["owner", None, {"owner": True}, []])
def test_a_report_whose_readers_are_not_a_list_opens_for_nobody(make_deps, world, readers):
    world.reports["t_acme"] = [{**REPORT, "visibleToRoles": readers}]
    ways = Ways(make_deps, world, {"owner"})
    assert ways.get("/v1/reports") == (200, {"reports": []}) and ways.run() == (403, {"code": "RPT-005"})
    assert ways.chat_run() == "RPT-005" and world.loads == 0


PORTS = {"enabled", "verifier", "resolve_tenant", "reports", "blueprint", "tenant_profile", "metrics", "limiter",
         "audit", "counter", "slots", "watermark_secret", "now", "time_limit_s", "origin_scheme", "branches"}


def test_a_report_limited_to_a_branch_asks_for_the_same_right(make_deps, world):
    """The owner sees the reports of both branches; a role limited to a branch sees none, also not of its own branch, and
    the names of the branches are not even asked for (ADR-0168 item 11). A new port of the routes turns the first check
    red: say here who may reach it."""
    asked = []
    new = {"branches": lambda t: asked.append(t) or {b: names for b in ("riyadh", "jeddah")}}
    assert {f.name for f in fields(Dependencies)} == PORTS
    setup, names = world.setup["t_acme"], {"ar": "فرع", "en": "Branch"}
    setup["locations"] = [{"id": b, "kind": "branch", "labels": names} for b in ("riyadh", "jeddah")]
    setup["roles"][1] = role("accountant", {"type": "branch", "values": ["riyadh"]})
    world.reports["t_acme"] = [REPORT] + [
        {**REPORT, "id": f"{b}_sales", "filters": [{"field": "branch_id", "type": "select", "default": b}]}
        for b in ("riyadh", "jeddah")]
    limited, both = (Ways(make_deps, world, r, **new) for r in ({"accountant"}, {"owner", "accountant"}))
    limited.no_figure()
    assert both.get("/v1/reports") == (200, {"reports": []})
    for rid in ("riyadh_sales", "jeddah_sales"):
        assert limited.run(report_id=rid) == both.run(report_id=rid) == (403, {"code": "RPT-005"})
        assert limited.chat_run(rid) == "RPT-011" and both.chat_run(rid) == "RPT-005"
    assert world.loads == 0 and asked == []
    listed = Ways(make_deps, world, {"owner"}, **new).get("/v1/reports")[1]["reports"]
    assert [r["id"] for r in listed] == ["monthly_sales", "riyadh_sales", "jeddah_sales"] and asked == ["t_acme"]


# ---- what a refusal tells ------------------------------------------------------------------------------------------
def test_a_refusal_is_the_same_for_what_exists_and_what_does_not(make_deps, world):
    asked = []
    ways = Ways(make_deps, world, {"accountant"}, reports=lambda t: asked.append(t) or [REPORT, AR_REPORT])
    world.setup["t_acme"]["roles"][1] = role("accountant", permissions=HIDES)
    assert ways.run() == ways.run(report_id="receivables") == ways.run(report_id="no_such_report")
    assert ways.get("/v1/departments/sales") == ways.get("/v1/departments/inventory")
    asks = (REVENUE, {**REVENUE, "branch_id": "riyadh"}, {"metric": "no.such"}, {"metric": 7}, {})
    first, *others = [dict(ways.tool(a).error, correlation_id=None) for a in asks]
    assert others == [first] * 4
    assert asked == []  # the reports were not looked at


def test_a_refusal_is_audited_like_every_other_one(make_deps, world):
    world.setup["t_acme"]["roles"][1] = role("accountant", permissions=HIDES)
    limited = Ways(make_deps, world, {"accountant"})
    limited.run()
    limited.get("/v1/departments/sales")
    got = [{k: v for k, v in e["data"].items() if k != "correlation_id"} for e in audit_events(limited.deps)]
    refused = {"outcome": "refused", "row_count": 0}
    assert got == [{"route": "report_run", "target_id": "monthly_sales", "period": "2026-11", "as_of": "2026-11-21",
                    "code": "RPT-005", **refused},
                   {"route": "department_home", "target_id": "sales", "period": None, "as_of": None, "code": "DEP-001",
                    **refused}]


# ---- who sees the same as before -------------------------------------------------------------------------------------
@pytest.mark.parametrize("roles", [{"owner"}, {"accountant"}, {"owner", "accountant"}, {"owner", "seller"}])
def test_a_person_whose_role_covers_everything_sees_every_figure(make_deps, world, roles):
    world.setup["t_acme"]["roles"].append(role("seller", {"type": "own_records"}))
    ways = Ways(make_deps, world, roles)
    listed = [r["id"] for r in ways.get("/v1/reports")[1]["reports"]]
    assert listed == ["monthly_sales"] + ["receivables"] * ("accountant" in roles)
    status, body = ways.run()
    assert status == 200 and [r["value"] for r in body["rows"]] == ["150.55", 2]
    assert ways.get("/v1/departments") == (200, {"departments": ["sales", "accounting"]})
    figures = {f["metric_id"]: f["value"] for f in ways.get("/v1/departments/sales")[1]["figures"]}
    assert figures["sales.revenue"] == ways.tool().result["value"] == ways.chat_run()[0]["value"] == "150.55"


def test_a_limited_role_among_the_readers_closes_the_report(make_deps, world):
    """Both roles open the report and one covers a branch: no scopes are added up. The owner's own right stays."""
    world.setup["t_acme"]["roles"][1] = role("accountant", {"type": "branch", "values": ["riyadh"]})
    world.reports["t_acme"] = [REPORT, {**REPORT, "id": "owners_only", "visibleToRoles": ["owner"]}]
    both = Ways(make_deps, world, {"owner", "accountant"})
    listed = both.get("/v1/reports")[1]["reports"]
    assert [(r["id"], r["visibleToRoles"]) for r in listed] == [("owners_only", ["owner"])]
    assert both.run() == (403, {"code": "RPT-005"}) and both.chat_run() == "RPT-005"
    assert both.run(report_id="owners_only")[1]["rows"][0]["value"] == both.tool().result["value"] == "150.55"
    assert both.get("/v1/departments/sales")[1]["visibleToRoles"] == ["owner"]


def test_a_role_the_chat_may_not_act_for_opens_the_screens_and_not_the_chat(make_deps, world):
    world.setup["t_acme"]["roles"][0] = role("owner", canUseChatActions=False)
    owner = Ways(make_deps, world, {"owner"})
    assert owner.run()[0] == 200 and owner.get("/v1/departments/sales")[0] == 200
    assert owner.tool().error["domain"]["code"] == "metric_permission_denied" and owner.chat_run() == "RPT-005"


def test_the_live_setup_of_the_own_company_decides_at_every_call(make_deps, world):
    asked = []
    ways = Ways(make_deps, world, {"accountant"}, blueprint=lambda t: asked.append(t) or copy.deepcopy(world.setup[t]))
    assert ways.run()[0] == 200 and ways.tool().status == "ok"
    loads, world.setup["t_acme"]["roles"][1] = world.loads, role("accountant", permissions=HIDES)
    assert ways.run()[0] == 403 and ways.tool().status == "error" and world.loads == loads
    assert asked == ["t_acme"] * 4
