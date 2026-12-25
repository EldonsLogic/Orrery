"""OPR-047 (ADR-0126 item 17): a figure covers the whole company, so every way to one gives it only to a person who has
a role that covers the whole company and may read every record type the figure counts, and from whom nothing is hidden,
as the live setup says at that moment. The ways: the four routes, `metric.query` and a report run from the chat. All of
them ask the same check (`metrics/rights.py`)."""
import copy
import json
from dataclasses import fields, replace

import pytest
from metric_people import reads_all
from rr_support import AR_REPORT, NOW, READS, REPORT, SETUP, audit_events, call, inv

from metrics import MetricService, Principal, default_registry
from readroutes import Dependencies, Session
from reports import ReportError
from reports.run import SavedReports
from runtime import ToolRequest
from runtime.metric_tool import MetricToolPort

RUN = {"report_id": "monthly_sales", "period": "2026-11", "as_of": "2026-11-21"}
REVENUE = {"metric": "sales.revenue", "period": "2026-11", "currency": "SAR"}
COMPANY = {"type": "company"}
HIDES = [{**READS[0], "hiddenFields": ["total"]}, *READS[1:]]


def reads(*records):
    return [p for p in READS if p["entity"] in records]


def role(rid, scope=COMPANY, permissions=READS, **more):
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

    def home(self, dept):
        """The ids of the figures of a department's home, and the roles it names."""
        body = self.get(f"/v1/departments/{dept}")[1]
        return [f["metric_id"] for f in body["figures"]], body["visibleToRoles"]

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


def rows_in_rows(setup, *names, last):
    """A chain of rows inside rows below the invoice; the last record type holds `last`."""
    chain = [setup["entities"][0], *({"id": n, "fields": []} for n in names)]
    for above, below in zip(chain, chain[1:]):
        above["relations"] = [{"id": "rows", "target": below["id"], "kind": "child_table"}]
    chain[-1]["fields"] = [last]
    setup["entities"] += chain[1:]
    return chain


def hidden_two_levels_down(setup):
    rows_in_rows(setup, "invoice_line", "line_cost", last={"id": "cost", "visibleToRoles": ["owner"]})


def hidden_four_levels_down(setup):
    rows_in_rows(setup, "a", "b", "c", "d", last={"id": "cost", "visibleToRoles": ["owner"]})


def hidden_behind_a_second_group_of_rows(setup):
    chain = rows_in_rows(setup, "invoice_line", "line_cost", last={"id": "cost", "visibleToRoles": ["owner"]})
    setup["entities"].append({"id": "taxes", "fields": []})
    chain[1]["relations"].insert(0, {"id": "taxes", "target": "taxes", "kind": "child_table"})


@pytest.mark.parametrize("hide", [hidden_by_the_role, hidden_by_the_field, hidden_in_the_rows, hidden_two_levels_down,
                                  hidden_four_levels_down, hidden_behind_a_second_group_of_rows])
def test_a_role_with_a_hidden_field(make_deps, world, hide):
    hide(world.setup["t_acme"])
    Ways(make_deps, world, {"accountant"}).no_figure()
    assert Ways(make_deps, world, {"owner"}).tool().result["value"] == "150.55"  # the others go on


@pytest.mark.parametrize("links", [[("invoice_line", "invoice_line")], [("invoice_line", "line_cost"), ("line_cost", "sales_invoice")]])
def test_rows_that_lead_back_to_a_record_already_read_end_there(make_deps, world, links):
    """The setup check refuses such a setup; a check that never comes back would hang the request."""
    setup = world.setup["t_acme"]
    rows_in_rows(setup, "invoice_line", "line_cost", last={"id": "cost"})
    ids = {e["id"]: e for e in setup["entities"]}
    for above, below in links:
        ids[above].setdefault("relations", []).append({"id": "back", "target": below, "kind": "child_table"})
    assert Ways(make_deps, world, {"accountant"}).tool().result["value"] == "150.55"
    ids["line_cost"]["fields"][0]["visibleToRoles"] = ["owner"]
    assert Ways(make_deps, world, {"accountant"}).tool().result is None


@pytest.mark.parametrize("kind", ["reference", "many_to_many"])
def test_a_link_to_another_record_is_not_a_row_of_this_one(make_deps, world, kind):
    """The figure counts the invoice and its rows; the customer an invoice points to is a record of its own."""
    setup = world.setup["t_acme"]
    setup["entities"].append({"id": "customer", "fields": [{"id": "margin", "visibleToRoles": ["owner"]}]})
    setup["entities"][0]["relations"] = [{"id": "customer", "target": "customer", "kind": kind}]
    assert Ways(make_deps, world, {"accountant"}).tool().result["value"] == "150.55"


@pytest.mark.parametrize("more", [{}, {"canUseChatActions": False}, {"scope": {"type": "own_records"}}])
def test_what_one_role_hides_stays_hidden_from_the_person_with_two(make_deps, world, more):
    world.setup["t_acme"]["roles"].append(role("clerk", permissions=HIDES, **more))
    Ways(make_deps, world, {"owner", "clerk"}).no_figure()


def test_a_wide_role_does_not_widen_the_role_that_reads_the_figure(make_deps, world):
    """The manager covers the company and reads no figure; the accountant reads them and covers one branch."""
    world.setup["t_acme"]["roles"] = [role("manager"), role("accountant", {"type": "branch", "values": ["riyadh"]})]
    Ways(make_deps, world, {"manager", "accountant"}).no_figure()


# ---- what a role may read --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("permissions", [
    [], reads("credit_note", "payment"), [{**READS[0], "actions": ["create"]}, *READS[1:]],
    [{**READS[0], "actions": "read"}, *READS[1:]]])
def test_a_role_that_may_not_read_invoices(make_deps, world, permissions):
    """Every figure of today counts invoices. The metric names this role, and it covers the whole company."""
    world.setup["t_acme"]["roles"][1] = role("accountant", permissions=permissions)
    Ways(make_deps, world, {"accountant"}).no_figure()
    assert Ways(make_deps, world, {"owner"}).tool().result["value"] == "150.55"  # the others go on


@pytest.mark.parametrize("rest", ["manager", "owner"])
def test_two_roles_do_not_make_one_right(make_deps, world, rest):
    """The accountant may read no invoice; the other role may, and is not named by the metric or covers one branch."""
    other = role(rest) if rest == "manager" else role(rest, {"type": "branch", "values": ["riyadh"]})
    world.setup["t_acme"]["roles"] = [other, role("accountant", permissions=reads("credit_note", "payment"))]
    Ways(make_deps, world, {rest, "accountant"}).no_figure()


UNKNOWN = {"metric": "no.such"}


@pytest.mark.parametrize("roles", [
    [role("accountant", permissions=reads("sales_invoice"))],
    [role("owner", permissions=reads("sales_invoice")),
     role("accountant", permissions=reads("credit_note", "payment"))]])
def test_only_the_figures_whose_records_one_role_may_read(make_deps, world, roles):
    """With invoices alone: how many there are, and no total, which credit notes lower. A second role that reads the
    rest adds nothing. What is closed answers like what does not exist."""
    world.setup["t_acme"]["roles"] = roles
    ways = Ways(make_deps, world, {r["id"] for r in roles})
    assert ways.get("/v1/reports") == (200, {"reports": []}) and ways.run() == (403, {"code": "RPT-005"})
    assert ways.get("/v1/departments") == (200, {"departments": ["sales"]})
    assert ways.get("/v1/departments/accounting") == (403, {"code": "DEP-001"})
    asks = (UNKNOWN, REVENUE, {**REVENUE, "metric": "sales.revenue_net"},
            {"metric": "finance.receivables_outstanding", "as_of": "2026-11-21", "currency": "SAR"})
    first, *others = [dict(ways.tool(a).error, correlation_id=None) for a in asks]
    assert first["domain"]["code"] == "metric_unknown" and others == [first] * 3
    assert ways.chat_run() == "RPT-016" and world.loads == 0
    assert ways.home("sales") == (["sales.order_count"], [roles[0]["id"]])
    assert ways.tool({"metric": "sales.order_count", "period": "2026-11"}).result["value"] == 2


def test_what_is_owed_counts_payments_too(make_deps, world):
    world.setup["t_acme"]["roles"][1] = role("accountant", permissions=reads("sales_invoice", "credit_note"))
    ways = Ways(make_deps, world, {"accountant"})
    assert ways.run()[0] == 200 and ways.get("/v1/departments") == (200, {"departments": ["sales"]})
    assert ways.run(report_id="receivables") == (403, {"code": "RPT-005"}) and ways.chat_run("receivables") == "RPT-016"


@pytest.mark.parametrize("gone", ["sales_invoice", "credit_note"])
def test_a_setup_without_a_record_type_gives_no_figure_that_counts_it(make_deps, world, gone):
    setup = world.setup["t_acme"]
    setup["entities"] = [e for e in setup["entities"] if e["id"] != gone]
    setup["roles"] = [role("owner", permissions=[p for p in READS if p["entity"] != gone])]
    owner = Ways(make_deps, world, {"owner"})
    if gone == "sales_invoice":
        owner.no_figure()
    assert owner.run() == (403, {"code": "RPT-005"}) and owner.tool().result is None and world.loads == 0


def test_a_role_that_gives_no_right_is_not_named_on_the_home(make_deps, world):
    world.setup["t_acme"]["roles"][1] = role("accountant", permissions=[])
    both = Ways(make_deps, world, {"owner", "accountant"})
    assert both.home("sales")[1] == both.home("accounting")[1] == ["owner"] and both.run()[0] == 200


def note(seq):
    e = inv(seq, total="20.00")
    return {**e, "data": {**e["data"], "document_type": "credit_note"}}


ONE_MORE = {"sales_invoice": inv(9), "credit_note": note(9),
            "payment": {**inv(9), "type": "payment.created", "data": {"currency": "SAR", "amount": "5.00", "posting_date": "2026-11-05"}}}


@pytest.mark.parametrize("metric", default_registry().values(), ids=lambda m: m.id)
def test_every_metric_names_exactly_the_records_that_change_its_figure(metric):
    """A new metric that names none, or counts records it does not name, turns this red."""
    params = {"period": "2026-11"} if metric.grain == "month" else {"as_of": "2026-11-21"}
    params.update({"currency": "SAR"} if metric.unit == "money" else {})

    def value(*more):
        service = MetricService(default_registry(), lambda t: [inv(1), *more])
        return service.get(reads_all("t_acme", "u_1", *metric.roles), metric.id, params)["value"]
    assert metric.records and set(metric.records) == {r for r, e in ONE_MORE.items() if value(e) != value()}


def test_a_metric_that_names_no_records_gives_no_figure(make_deps, world):
    registry = {k: replace(m, records=()) for k, m in default_registry().items()}
    Ways(make_deps, world, {"owner"}, metrics=MetricService(registry, world.load)).no_figure()


@pytest.mark.parametrize("roles,in_chat", [((), "RPT-016"), (("ghost",), "RPT-016"), (("owner", "ghost"), "RPT-011")])
def test_a_role_the_setup_does_not_have(make_deps, world, roles, in_chat):
    Ways(make_deps, world, roles).no_figure(in_chat)


def test_a_role_that_left_the_setup_or_is_in_it_twice(make_deps, world):
    owner, setup = Ways(make_deps, world, {"owner"}), world.setup["t_acme"]
    for first in (role("owner", permissions=HIDES), role("owner", {"type": "own_records"}), role("owner")):
        setup["roles"] = [first, role("owner")]
        owner.no_figure()
    setup["roles"] = [role("accountant")]
    owner.no_figure("RPT-016")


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
    assert ways.chat_run() == "RPT-016" and world.loads == 0


PORTS = {"enabled", "verifier", "resolve_tenant", "reports", "blueprint", "tenant_profile", "metrics", "limiter",
         "audit", "counter", "slots", "watermark_secret", "now", "time_limit_s", "origin_scheme"}


def test_a_report_limited_to_a_branch_asks_for_the_same_right(make_deps, world):
    """The owner sees the reports of both branches; a role limited to a branch sees none, also not of its own branch, and
    the branches are not even looked at: here they cannot be read, and the answer is the same (ADR-0168 item 11). A new
    port of the routes turns the first check red: say here who may reach it."""
    assert {f.name for f in fields(Dependencies)} == PORTS
    setup, asked = world.setup["t_acme"], []
    setup["locations"] = [{"id": b, "kind": "branch"} for b in ("riyadh", "jeddah")]
    setup["roles"][1] = role("accountant", {"type": "branch", "values": ["riyadh"]})
    world.reports["t_acme"] = [REPORT] + [
        {**REPORT, "id": f"{b}_sales", "filters": [{"field": "branch_id", "type": "select", "default": b}]}
        for b in ("riyadh", "jeddah")]
    limited, both = (Ways(make_deps, world, r) for r in ({"accountant"}, {"owner", "accountant"}))
    limited.no_figure()
    assert both.get("/v1/reports") == (200, {"reports": []})
    for rid in ("riyadh_sales", "jeddah_sales"):
        assert limited.run(report_id=rid) == both.run(report_id=rid) == (403, {"code": "RPT-005"})
        assert limited.chat_run(rid) == "RPT-011" and both.chat_run(rid) == "RPT-016"
    assert world.loads == 0
    owner = Ways(make_deps, world, {"owner"}, blueprint=lambda t: asked.append(t) or setup)
    assert owner.get("/v1/reports") == owner.run(report_id="riyadh_sales") == (500, {"code": "other"})
    for place in setup["locations"]:
        place["labels"] = {"ar": "فرع", "en": "Branch"}
    asked.clear()
    listed = owner.get("/v1/reports")[1]["reports"]
    assert [r["id"] for r in listed] == ["monthly_sales", "riyadh_sales", "jeddah_sales"]
    assert asked == ["t_acme"] * 2  # once for the rights and once for all the branches


# ---- what a refusal tells ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("permissions", [HIDES, []])
def test_a_refusal_is_the_same_for_what_exists_and_what_does_not(make_deps, world, permissions):
    asked = []
    ways = Ways(make_deps, world, {"accountant"}, reports=lambda t: asked.append(t) or [REPORT, AR_REPORT])
    world.setup["t_acme"]["roles"][1] = role("accountant", permissions=permissions)
    assert ways.run() == ways.run(report_id="receivables") == ways.run(report_id="no_such_report")
    assert ways.get("/v1/departments/sales") == ways.get("/v1/departments/inventory")
    asks = (REVENUE, {**REVENUE, "branch_id": "riyadh"}, {"metric": "no.such"}, {"metric": 7}, {})
    first, *others = [dict(ways.tool(a).error, correlation_id=None) for a in asks]
    assert others == [first] * 4
    assert asked == []  # the reports were not looked at


@pytest.mark.parametrize("permissions", [HIDES, []])
def test_a_refusal_is_audited_like_every_other_one(make_deps, world, permissions):
    world.setup["t_acme"]["roles"][1] = role("accountant", permissions=permissions)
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
    assert both.run() == (403, {"code": "RPT-005"}) and both.chat_run() == "RPT-016"
    assert both.run(report_id="owners_only")[1]["rows"][0]["value"] == both.tool().result["value"] == "150.55"
    assert both.get("/v1/departments/sales")[1]["visibleToRoles"] == ["owner"]


def test_a_role_the_chat_may_not_act_for_opens_the_screens_and_not_the_chat(make_deps, world):
    world.setup["t_acme"]["roles"][0] = role("owner", canUseChatActions=False)
    owner = Ways(make_deps, world, {"owner"})
    assert owner.run()[0] == 200 and owner.get("/v1/departments/sales")[0] == 200
    assert owner.tool().error["domain"]["code"] == "metric_permission_denied" and owner.chat_run() == "RPT-016"


def test_the_live_setup_of_the_own_company_decides_at_every_call(make_deps, world):
    asked = []
    ways = Ways(make_deps, world, {"accountant"}, blueprint=lambda t: asked.append(t) or copy.deepcopy(world.setup[t]))
    assert ways.run()[0] == 200 and ways.tool().status == "ok"
    loads, world.setup["t_acme"]["roles"][1] = world.loads, role("accountant", permissions=HIDES)
    assert ways.run()[0] == 403 and ways.tool().status == "error" and world.loads == loads
    assert asked == ["t_acme"] * 4
