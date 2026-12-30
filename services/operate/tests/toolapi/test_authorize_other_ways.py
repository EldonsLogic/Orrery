"""OPR-004 (ADR-0153 items 6, 7 and 14): search, the live feed and saved reports are ways to a record or a figure beside the
tool calls. Each is held against the real authorizer on the same plan and the same people: none may tell more than it does.
Made-up data."""
import copy
import itertools
import json
import random
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from authz_world import World, code
from hidden_reference import Slow, classes, random_plan, with_silent_roles
from test_authorize_fields import HIDE, PRICE, entity, item_rows, mark, role
from test_authorize_graph import everywhere, filled, held_by, narrow, with_visits
from test_authorize_made_of import SUMS, TOTALS, add
from test_authorize_table import PLANS, names, plan

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "services/blueprint/events"))
sys.path.append(str(Path(__file__).resolve().parents[1] / "readroutes"))

from agui.ports import Principal as FeedPerson  # noqa: E402
from agui.rights import FeedRights, Record  # noqa: E402
from change import ChangeRefused  # noqa: E402
from metrics import MetricService, Principal, default_registry  # noqa: E402
from metrics.rights import with_rights  # noqa: E402
from privacy.fields import filter_result  # noqa: E402
from readroutes import Session  # noqa: E402
from reports import ReportBuilder, ReportError  # noqa: E402
from reports.run import SavedReports  # noqa: E402
from reports.save import ReportChecks  # noqa: E402
from rr_support import call as ask_route  # noqa: E402
from rr_support import make_deps, world  # noqa: E402,F401  (fixtures)
from runtime.metric_tool import MetricToolPort  # noqa: E402
from runtime.models import ToolRequest  # noqa: E402
from search.memory import InMemoryBackend, Meta  # noqa: E402
from search.service import INBOX, Found, SearchService  # noqa: E402
from toolapi.generate import generate_tool_api  # noqa: E402
from toolapi.made_of import Hidden  # noqa: E402
from toolapi.schema import FieldError  # noqa: E402


# ---- search -------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Person:
    role_ids: tuple
    subject: str = "u1"
    tenant_id: str = "t-a"


class Leaky(InMemoryBackend):
    """Answers every stored row, whatever was asked: only the service under test keeps anything back."""

    def __init__(self):
        super().__init__()
        self.asked = []

    def find(self, q):
        self.asked.append(q)
        return [Found(q.tenant_id, dict(row), meta.owner if q.source == INBOX else "")
                for row, meta, _, _ in self._rows.get((q.tenant_id, q.source), {}).values()][:q.limit]


def found(tools, backend, held, words):
    return SearchService("t-a", tools, backend).search(Person(tuple(held)), words, limit=50)


@pytest.mark.parametrize("backend", [InMemoryBackend, Leaky])
def test_an_order_found_by_its_text_shows_no_hidden_total(mini, tmp_path, backend):
    """Order lines made of the item, and one text field on the order. The keeper may not see the selling price, and with one line the
    subtotal is that price. The text on the order that code writes holds the total."""
    add(item_rows(mini), "sales_order", "reference", "string")
    add(mini, "sales_order", "printed", "string", made=["total_amount"])
    w, store = World(mini, tmp_path), backend()
    store.put("t-a", "sales_order", {"id": "SO", "version": 1, "order_date": "2030-01-15", "reference": "Harbour job", **SUMS,
                                     "printed": "Total 777", "lines": [{"item_name": "Pen", "selling_price": PRICE}]},
              Meta(owner="u1", locations={"warehouse": "main_warehouse"}))
    keeper, = found(w.tools, store, ["warehouse_keeper"], "harbour")
    assert keeper.fields == {"id": "SO", "version": 1, "order_date": "2030-01-15", "reference": "Harbour job",
                             "lines": [{"item_name": "Pen"}]} and keeper.matched == ("reference",)
    for words in ("777", "total", "12", "harbour 777"):  # nor does it say whether a guessed total is right
        assert found(w.tools, store, ["warehouse_keeper"], words) == [], words
    boss, = found(w.tools, store, ["owner"], "harbour 777")
    assert TOTALS <= set(boss.fields) and boss.fields["lines"] == [{"item_name": "Pen", "selling_price": PRICE}]


@pytest.mark.parametrize("how", HIDE)
def test_a_price_hidden_on_the_lines_hides_the_totals_in_search(bp, tmp_path, how):
    mark(bp, how, "unit_price")
    add(bp, "sales_order", "printed", "string", made=["total_amount"])
    w, store = World(bp, tmp_path), Leaky()
    line = {"quantity": "2", "unit_price": PRICE, "line_total": PRICE}
    store.put("t-a", "sales_order", {"id": "SO", "version": 1, "notes": "Harbour job", "printed": "Total 777", **SUMS, "lines": [line]},
              Meta(owner="u1"))
    rep, = found(w.tools, store, ["sales_rep"], "harbour")
    assert rep.fields == {"id": "SO", "version": 1, "notes": "Harbour job", "lines": [{"quantity": "2"}]}
    assert found(w.tools, store, ["sales_rep"], "777") == [] and "printed" not in store.asked[-1].fields
    boss, = found(w.tools, store, ["owner"], "777")
    assert TOTALS <= set(boss.fields) and boss.fields["lines"] == [line]


def filled(schema):
    """One value for everything a record can hold, so that whatever is shown can be seen."""
    if schema.get("type") == "object" or "properties" in schema:
        return {k: filled(s) for k, s in (schema.get("properties") or {"value": {}}).items()}
    if schema.get("type") == "array":
        return [filled(schema.get("items") or {})]
    return {"integer": 1, "number": 1, "boolean": True}.get(schema.get("type"), "harbour")


def shown(value, at=""):
    if isinstance(value, dict):
        return set().union(*({at + k} | shown(v, f"{at}{k}.") for k, v in value.items()), set())
    return set().union(*(shown(v, at) for v in value), set()) if isinstance(value, list) else set()


@pytest.mark.parametrize("name", PLANS)
def test_search_shows_no_field_that_the_list_tool_keeps_back(name, tmp_path):
    """Every record type, every role and every pair of roles of the sample plans, each record with a text to be found by."""
    bp, registry = plan(name)
    for e in bp["entities"]:
        e["fields"].append({"id": "found_by", "type": "string", "labels": {"ar": "نص", "en": "Text"}})
    w = World(bp, tmp_path, registry)
    lists, hits = [t for t in w.tools if t["entity"] and t["name"].endswith(".list")], 0
    roles = [r["id"] for r in bp["roles"]]
    for held in [*((r,) for r in roles), *itertools.combinations(roles, 2)]:
        who = "_".join(held)
        w.member(who, *held)
        for t in lists:
            row = {**filled(t["output_schema"]["properties"]["rows"]["items"]), "id": "X"}
            store = Leaky()
            try:
                store.put("t-a", t["entity"], row)
            except ValueError:  # a payroll or identity document is in no index
                continue
            got = [h for h in found(w.tools, store, held, "harbour") if h.source == t["entity"]]
            if not got:
                continue
            hits += 1
            # what this person's list answer keeps, asked of the authorizer with an answer that holds everything
            w.data.records.clear()
            w.data.put(t["entity"], "X", owner=who, assignees=(who,), places=places(w, t, held))
            w.data.result = {"rows": [row]}
            answer = w.call(who, t["name"], {})
            assert code(answer) == "ok", (held, t["name"], answer, w.audit.records[-1]["denied_by"])
            more = shown(got[0].fields) - shown(answer["result"]["rows"][0])
            assert not more, (held, t["name"], more)
    assert hits > len(roles)


def places(w, tool, held):
    scopes = [s for r, s in tool["requires"]["scopes_by_role"].items() if r in held]
    return tuple(scopes[0].get("values") or ())[:1]


@pytest.mark.parametrize("why", ["sees all", "a hidden price", "one branch"])
def test_the_text_of_an_approval_is_not_a_way_round_a_hidden_total(bp, tmp_path, why):
    """The summary of an approval is free text and may hold any figure of the record. Whoever the authorizer gives no
    approval list (item 7) finds none in search either."""
    approver = "accountant"
    if why == "a hidden price":
        mark(bp, "hiddenFields", "unit_price", approver)
    if why == "one branch":
        role(bp, approver)["scope"] = {"type": "branch", "values": ["branch_jeddah"]}
    w, store = World(bp, tmp_path), InMemoryBackend()
    w.member("books", approver)
    store.put("t-a", INBOX, {"id": "A-1", "summary": "Order SO, total 777", "status": "pending"}, recipient="u1")
    listed = code(w.call("books", "approval.list_mine", {}))
    got = [h.id for h in found(w.tools, store, [approver], "777")]
    assert (listed, got) == (("ok", ["A-1"]) if why == "sees all" else ("permission_denied", []))


# ---- saved reports, and every other way to a figure ---------------------------------------------------------------------
PERIOD, NOW = "2030-01", datetime(2030, 1, 20, 9, tzinfo=timezone.utc)
SALE = {"event_id": "E1", "type": "document.issued", "tenant_id": "t-a", "sequence": 1, "occurred_at": "2030-01-15T10:00:00Z",
        "data": {"posting_date": "2030-01-15", "document_id": "INV", "document_type": "invoice", "total": "777.00",
                 "tax_total": "101.35", "currency": "SAR"}}


def with_report(bp, figure="sales.revenue"):
    """A saved report over one figure of the month, shared with everybody: only the right to the figure can hold it back."""
    bp["reports"] = [{"id": "sales_month", "kind": "report", "labels": {"ar": "مبيعات", "en": "Sales"}, "metrics": [{"ref": figure}],
                      "visibleToRoles": [r["id"] for r in bp["roles"]],
                      "provenance": {"source": "interview", "ref": "report_builder", "humanEdited": False}}]
    return bp


def figures(bp, held, port=False, metric="sales.revenue"):
    """The month's sales as this person gets them: from the saved report, or `metric` from `metric.query`."""
    service = MetricService(default_registry(), lambda tenant: [SALE])
    if port:
        r = MetricToolPort(service, blueprint=lambda tenant: bp).call(ToolRequest(
            tool="metric.query", idempotency_key="",
            arguments={"metric": metric, "period": PERIOD, **({"currency": "SAR"} if metric != COUNT else {})},
            tenant_id="t-a", user_id="u1", role_ids=tuple(held), session_id="s", run_id="r"))
        return [r.result["value"]] if r.status == "ok" else []
    saved = SavedReports(service, blueprint=lambda tenant: bp, now=lambda: NOW,
                         tenant_profile=lambda tenant: {"currency": "SAR", "timezone": "Asia/Riyadh"})
    try:
        return [r["value"] for r in saved.run(Principal("t-a", "u1", frozenset(held)), "sales_month", period=PERIOD)["rows"]]
    except ReportError:
        return []


def made_through_a_link(bp, to="customer"):
    """The total of an invoice follows the customer's terms, whose limit the plan hides from the sales rep, or the order,
    whose line price it hides there. The accountant has no rule of their own and may not read that record."""
    next(f for f in entity(bp, "sales_invoice")["fields"] if f["id"] == "total_amount")["computed"]["inputs"].append(to)
    books = role(bp, "accountant")
    books["permissions"] = [p for p in books["permissions"] if p["entity"] != to]
    if to == "sales_order":
        for r in bp["roles"]:  # no other rule in the plan than the one on the lines
            for p in r["permissions"]:
                p.pop("hiddenFields", None)
        mark(bp, "hiddenFields", "unit_price")
    return bp


@pytest.mark.parametrize("to", ["customer", "sales_order"])
def test_a_figure_does_not_tell_a_total_made_through_a_link_to_a_hidden_record(bp, tmp_path, to):
    """One invoice in the month: the figure is its total, which the tool calls keep from the accountant."""
    w = World(made_through_a_link(with_report(bp), to), tmp_path)
    w.member("books", "accountant")
    w.member("boss", "owner")
    w.data.put("sales_invoice", "INV", total_amount=PRICE, notes="n")
    ask = {"report_id": "sales_month", "period": PERIOD}
    assert "total_amount" not in w.call("books", "sales_invoice.get", {"id": "INV"})["result"]
    assert code(w.call("books", "report.run", ask)) == "permission_denied"
    assert figures(bp, ["accountant"]) == [] and figures(bp, ["accountant"], port=True) == []
    assert with_rights(Principal("t-a", "u1", frozenset({"accountant"})), bp)[0].role_ids == frozenset()  # the report routes
    assert "total_amount" in w.call("boss", "sales_invoice.get", {"id": "INV"})["result"]
    assert code(w.call("boss", "report.run", ask)) == "ok"
    assert figures(bp, ["owner"]) == ["777.00"] == figures(bp, ["owner"], port=True)


def test_rows_are_no_link_to_another_record(bp, tmp_path):
    """The plan names the lines as what the order is made of and hides their price from the sales rep. The accountant sees
    the whole order, lines included, and keeps the figures."""
    mark(with_report(bp), "hiddenFields", "unit_price")
    next(f for f in entity(bp, "sales_order")["fields"] if f["id"] == "subtotal")["computed"]["inputs"].append("lines")
    w = World(bp, tmp_path)
    w.member("books", "accountant")
    assert code(w.call("books", "report.run", {"report_id": "sales_month", "period": PERIOD})) == "ok"
    assert figures(bp, ["accountant"]) == ["777.00"] and figures(bp, ["sales_rep"]) == []


def test_a_link_that_nothing_is_made_of_holds_no_figure_back(bp):
    """The accountant may not read customers, and the plan hides a field of them: an id on an invoice tells nothing of it."""
    books = role(with_report(bp), "accountant")
    books["permissions"] = [p for p in books["permissions"] if p["entity"] != "customer"]
    assert figures(bp, ["accountant"]) == ["777.00"]


@pytest.mark.parametrize("name", [*PLANS, "linked"])
def test_no_saved_report_shows_a_figure_that_the_authorizer_refuses(name, tmp_path):
    """Every role, pair and three roles of the sample plans, with a report that is shared with everybody."""
    bp, registry = plan("trading" if name == "linked" else name)
    with_report(bp, "sales.order_count")  # counted from invoices alone, so most people of the plans may see it
    if name == "linked":
        made_through_a_link(bp)
    w = World(bp, tmp_path, registry)
    roles, given = [r["id"] for r in bp["roles"]], 0
    for held in (h for n in (1, 2, 3) for h in itertools.combinations(roles, n)):
        if figures(bp, held):
            given += 1
            w.member("p", *held)
            assert code(w.call("p", "report.run", {"report_id": "sales_month", "period": PERIOD})) == "ok", held
    assert given or name == "modules"  # that plan has no invoices


# ---- one rule in every way at once --------------------------------------------------------------------------------------
def search_and_feed(w, tools, held, eid, kept):
    """What search and the title in the live feed show of the record that `everywhere` has just asked the tool calls and the
    chat filter for (`kept`: what those keep back)."""
    row = {**filled(tools[f"{eid}.get"]["output_schema"]), "id": "R", "version": 1, "found_by": "harbour"}
    store = Leaky()
    store.put("t-a", eid, row)
    hit, = [h for h in found(w.tools, store, held, "harbour") if h.source == eid]
    chat = filter_result(tools[f"{eid}.list"], held, {"rows": [row]}, w.tools)["rows"][0]
    assert names(hit.fields) == names(chat) and not names(hit.fields) & kept, (held, eid)
    texts = {f for f, s in tools[f"{eid}.get"]["output_schema"]["properties"].items() if s.get("type") == "string"}
    user = "-".join(held)
    for f in texts:
        record = Record("t-a", eid, "R", owner=user, places=("main_warehouse",), title_field=f, title="Harbour")
        rights = FeedRights(lambda tenant: w.plans["t-a"], lambda *asked: record,
                            agent=lambda *asked: None, admins_of=lambda tenant: ())
        note = SimpleNamespace(surface="orders", entity=eid, kind="item_updated", ref_id="R", params={"name": "Harbour"})
        shown_name = rights.authorize(FeedPerson("t-a", user, tuple(held), "s1"), note)
        assert shown_name == (frozenset() if f in kept else {"name"}), (held, eid, f)


COUNT = "sales.order_count"  # counted from invoices alone, which the minimal plan has


def no_figure(w, held):
    """Nobody from whom something is hidden gets a figure, nor finds the text of an approval."""
    w.member("p", *held)
    assert code(w.call("p", "report.run", {"report_id": "sales_month", "period": PERIOD})) == "permission_denied", held
    assert figures(w.bp, held) == [] == figures(w.bp, held, port=True, metric=COUNT), held
    person = Principal("t-a", "p", frozenset(held))
    assert {with_rights(person, w.bp, chat=chat)[0].role_ids for chat in (True, False)} == {frozenset()}, held
    store = InMemoryBackend()
    store.put("t-a", INBOX, {"id": "A-1", "summary": "Order SO, total 777", "status": "pending"}, recipient="u1")
    assert found(w.tools, store, held, "777") == [] and code(w.call("p", "approval.list_mine", {})) == "permission_denied", held


@pytest.mark.parametrize("chat", [True, False])
def test_the_rule_of_a_role_the_chat_may_not_act_for_holds_in_every_way(mini, tmp_path, chat):
    """The owner sees the whole order and gets every figure. A second role reads orders without the totals. Whether the chat
    may act for that role changes nothing: it gives no tool then, and its rule stays."""
    mini["roles"].append({**copy.deepcopy(role(mini, "accountant")), "id": "auditor_ui", "canUseChatActions": chat,
                          "permissions": [{"entity": "sales_order", "actions": ["read"], "hiddenFields": sorted(TOTALS)}]})
    add(mini, "sales_order", "found_by", "string")
    add(mini, "sales_order", "printed", "string", made=["total_amount"])
    w = World(with_report(mini, COUNT), tmp_path)
    tools, kept = {t["name"]: t for t in w.tools}, {*TOTALS, "printed"}
    assert ("auditor_ui" in tools["sales_order.get"]["requires"]["roles"]) is chat
    for held, less in ((("owner",), set()), (("owner", "auditor_ui"), kept)):
        assert everywhere(w, tools, held, "sales_order", less)
        search_and_feed(w, tools, held, "sales_order", less)
    no_figure(w, ("owner", "auditor_ui"))
    w.member("boss", "owner")
    assert code(w.call("boss", "report.run", {"report_id": "sales_month", "period": PERIOD})) == "ok"
    assert figures(mini, ["owner"]) == [1] == figures(mini, ["owner"], port=True, metric=COUNT)


def test_a_rule_that_only_an_unread_record_has_holds_back_every_figure(mini, tmp_path):
    """Everything else in this plan is typed by a person and hidden from nobody, so no other field tells of the rule."""
    with_visits(with_report(mini, COUNT), chat=False)
    for f in (f for e in mini["entities"] for f in e["fields"]):
        f.pop("computed", None), f.pop("readOnly", None)
    for p in (p for r in mini["roles"] if r["id"] != "auditor_ui" for p in r["permissions"]):
        p.pop("hiddenFields", None)
    w = World(mini, tmp_path, classes(mini))
    no_figure(w, ("owner", "auditor_ui"))
    w.member("boss", "owner")
    assert code(w.call("boss", "report.run", {"report_id": "sales_month", "period": PERIOD})) == "ok"
    assert figures(mini, ["owner"]) == [1]


def reads_visits(bp, *who):
    """These roles read the reports of visits too, without a rule of their own."""
    for r in who:
        role(bp, r)["permissions"].append({"entity": "visit_report", "actions": ["read"]})
    return bp


def silent_reader(bp):
    """A second role that the chat may not act for: it reads the reports of visits and the plan hides nothing from it."""
    bp["roles"].append({**copy.deepcopy(role(bp, "auditor_ui")), "id": "clerk_ui", "permissions": []})
    return reads_visits(bp, "clerk_ui")


@pytest.mark.parametrize("case", ["the owner reads rows", "only a silent role of the owner reads it", "a tool that the owner may not call"])
def test_a_figure_is_kept_back_when_no_tool_reads_the_linked_record_for_this_person(mini, tmp_path, case):
    """The plan hides the amount of a visit from the auditor alone. The worth of a customer is read from the last visit, so
    the tool calls keep it from everybody for whom no tool reads visits, also when a role of theirs may read them."""
    with_visits(with_report(mini, COUNT), chat=False, link=True, kind="child" if case == "the owner reads rows" else "master")
    held = ("owner",) if case == "the owner reads rows" else ("owner", "clerk_ui")
    if case == "the owner reads rows":
        reads_visits(mini, "owner")
    else:
        silent_reader(mini)
    if case == "a tool that the owner may not call":
        reads_visits(mini, "accountant")
    w = World(mini, tmp_path, classes(mini))
    tools = {t["name"]: t for t in w.tools}
    assert ("visit_report.get" in tools) is (case == "a tool that the owner may not call")
    assert everywhere(w, tools, held, "customer", {"worth", "balance"})
    no_figure(w, held)


def test_a_person_for_whom_a_tool_reads_the_linked_record_keeps_the_figures(mini, tmp_path):
    reads_visits(with_visits(with_report(mini, COUNT), chat=False, link=True), "owner")
    w = World(mini, tmp_path, classes(mini))
    assert everywhere(w, {t["name"]: t for t in w.tools}, ("owner",), "customer", set())
    w.member("boss", "owner")
    assert code(w.call("boss", "report.run", {"report_id": "sales_month", "period": PERIOD})) == "ok"
    assert figures(mini, ["owner"]) == [1] == figures(mini, ["owner"], port=True, metric=COUNT)


def made_through(bp, eid, to="item", total="total_amount"):
    """A value of this record or row is made through a link."""
    if to not in {f["id"] for f in entity(bp, eid)["fields"]}:
        add(bp, eid, to, "link", target=to)
    next(f for f in entity(bp, eid)["fields"] if f["id"] == total)["computed"]["inputs"].append(to)


def through_the_customer(bp, eid):
    if not any(f["id"] == "terms" for f in entity(bp, "customer")["fields"]):
        add(bp, "customer", "best_item", "link", target="item")
        add(bp, "customer", "terms", made=["best_item"])
    made_through(bp, eid, "customer")


def rows_without_amounts(bp, eid):
    """Rows as in the minimal plan: the item and how many. The amount can only come from the item."""
    rows = entity(bp, f"{eid}_line")
    rows["fields"] = [f for f in rows["fields"] if f["id"] in ("item", "quantity")]


LINKS = {"a link on the document": made_through, "two links": through_the_customer,
         "a link in the rows": lambda bp, eid: made_through(bp, f"{eid}_line", total="line_total"),
         "rows made of the item": lambda bp, eid: entity(bp, eid)["relations"][0].update(target="item"),
         "rows without amounts": rows_without_amounts,
         "the cost in the rows": lambda bp, eid: entity(bp, f"{eid}_line")["fields"].append(
             {"id": "cost_price", "type": "money", "labels": {"ar": "تكلفة", "en": "Cost"}})}
BY_THE_PLAN = ("rows made of the item", "rows without amounts", "the cost in the rows")  # no input names the item there


def priced_by_the_item(bp, link="a link on the document", documents=("sales_invoice", "credit_note"), hides=False, scope="own_records"):
    """The totals follow an item, whose cost item 11 keeps from a person with a narrow scope. The accountant covers the company
    and may not read items; the clerk reads nothing else. `hides`: the plan itself keeps the cost from the sales rep."""
    for p in (p for r in bp["roles"] for p in r["permissions"]):
        p.pop("hiddenFields", None)
    next(f for f in entity(bp, "item")["fields"] if f["id"] == "cost_price").pop("visibleToRoles", None)
    if hides:
        mark(bp, "hiddenFields", "cost_price", eid="item")
    books = role(bp, "accountant")
    books["permissions"] = [p for p in books["permissions"] if p["entity"] != "item"]
    bp["roles"].append({**copy.deepcopy(books), "id": "clerk", "scope": {"type": scope},
                        "permissions": [{"entity": "item", "actions": ["read"]}]})
    for eid in documents:
        LINKS[link](bp, eid)
    return bp


SALES = {"sales.revenue", "sales.revenue_net", "sales.order_count"}


def every_way(bp, held, make_deps, world):  # noqa: F811
    """{way: the sales figures this person gets there}, for the four ways to a figure."""
    builder = ReportBuilder(MetricService(default_registry(), lambda tenant: [SALE]), None, blueprint=lambda tenant: bp)
    checks = ReportChecks(builder, SimpleNamespace(current=lambda tenant: bp))

    def saves(metric):
        try:
            checks.check(Person(tuple(held)), {**with_report({"roles": []}, metric)["reports"][0], "visibleToRoles": ["accountant"]})
            return True
        except ChangeRefused as e:  # not for this person, or a setup that cannot be read
            assert e.code in ("RPT-004", "change_unavailable"), e.code
            return False
    world.setup["t_acme"], deps = bp, make_deps()
    deps.verifier.sessions["tok"] = Session("t_acme", "u1", frozenset(held), "s9")

    def runs(metric):
        shared = with_report(copy.deepcopy(bp), metric)
        shared["reports"][0]["visibleToRoles"] = ["accountant"]
        return bool(figures(shared, held))
    home = json.loads(ask_route(deps, path="/v1/departments/sales", who="tok").body)
    return {"reports/run.py": {m for m in SALES if runs(m)},
            "reports/save.py": {m for m in SALES if saves(m)},
            "readroutes/core.py": {f["metric_id"] for f in home.get("figures", ())},
            "runtime/metric_tool.py": {m for m in SALES if figures(bp, held, port=True, metric=m)}}


def all_give(want):
    return dict.fromkeys(("reports/run.py", "reports/save.py", "readroutes/core.py", "runtime/metric_tool.py"), want)


@pytest.mark.parametrize("hides", [False, True])
@pytest.mark.parametrize("link", LINKS)
def test_no_figure_adds_totals_that_a_narrower_role_keeps_from_this_person(bp, tmp_path, make_deps, world, link, hides):  # noqa: F811
    """The clerk's role is why the tool calls leave the cost out of an item and the totals with it. A figure adds those totals,
    so it opens exactly for whom the tool calls show them. Either role alone is asked too."""
    w = World(priced_by_the_item(bp, link, hides=hides), tmp_path)
    seen = {}
    for held in (("accountant", "clerk"), ("accountant",), ("clerk",)):
        who = "-".join(held)
        w.member(who, *held)
        shown = []
        for eid in ("sales_invoice", "credit_note"):
            w.data.put(eid, "D", total_amount=PRICE)
            shown.append("total_amount" in (w.call(who, f"{eid}.get", {"id": "D"}).get("result") or {}))
        assert shown[0] == shown[1]
        seen[who] = shown[0]
        assert every_way(bp, held, make_deps, world) == all_give(SALES if shown[0] else set()), held
    # what the plan hides of an item that the accountant may not read is told by a link to it, and not by rows
    assert seen == {"accountant-clerk": False, "accountant": not hides or link in BY_THE_PLAN, "clerk": False}


@pytest.mark.parametrize("case,want", [
    ({"documents": ("credit_note",)}, {"sales.order_count"}),  # this one counts invoices, and those are shown whole
    ({"documents": ()}, SALES), ({"scope": "company"}, SALES), ({"documents": (), "says": False}, set())])
def test_a_narrower_role_closes_only_the_figures_that_count_such_a_record(bp, make_deps, world, case, want):  # noqa: F811
    """What is paid on an invoice is typed here. `says` False: as in the sample, the plan does not say what it is made of, so
    it may tell the cost and is kept from the clerk, and every figure that counts invoices with it."""
    if case.get("says", True):
        del next(f for f in entity(bp, "sales_invoice")["fields"] if f["id"] == "paid_amount")["readOnly"]
    priced_by_the_item(bp, **{k: v for k, v in case.items() if k != "says"})
    assert every_way(bp, ("accountant", "clerk"), make_deps, world) == all_give(want)


@pytest.mark.parametrize("hides", [False, True])
def test_a_figure_over_rows_that_no_tool_reads_opens_only_when_the_plan_hides_nothing(bp, hides):
    """The accountant may read the lines of an invoice as a record. No tool gives them, so nothing says what they are made of."""
    priced_by_the_item(bp, documents=(), hides=hides)
    role(bp, "accountant")["permissions"].append({"entity": "sales_invoice_line", "actions": ["read"]})
    got = {e for _, e in with_rights(Principal("t-a", "u1", frozenset({"accountant"})), bp)[0].reads}
    assert "sales_invoice" in got and ("sales_invoice_line" in got) is not hides


@pytest.mark.parametrize("read_by", ["another role too", "that role alone"])
@pytest.mark.parametrize("keeps", [True, False])
def test_a_role_without_the_chat_opens_no_figure_over_what_is_kept_back(bp, read_by, keeps):
    """The accountant works on the screens only, so no tool reads an invoice for this person. The clerk's role still keeps the
    cost of an item from them, and the invoices are made of it. The chat side by side with the screens."""
    priced_by_the_item(bp, scope="own_records" if keeps else "company")
    role(bp, "accountant")["canUseChatActions"] = False
    for r in bp["roles"] if read_by == "that role alone" else ():
        r["permissions"] = [p for p in r["permissions"] if r["id"] == "accountant" or p["entity"] != "sales_invoice"]
    both = Principal("t-a", "u1", frozenset({"accountant", "clerk"}))
    got = {e for _, e in with_rights(both, bp, chat=False)[0].reads}
    assert ("sales_invoice" in got) is not keeps and "customer" in got


@pytest.mark.parametrize("supplier,want", [(False, SALES), (True, set())])
def test_what_an_item_tells_decides(bp, make_deps, world, supplier, want):  # noqa: F811
    """Without a cost an item tells no price. A link to the supplier says whom the company pays."""
    priced_by_the_item(bp)
    item = entity(bp, "item")
    item["fields"] = [f for f in item["fields"] if f["id"] != "cost_price"]
    item["relations"] = [{"id": "made_by", "target": "supplier", "kind": "reference", "cardinality": "one"}] if supplier else []
    assert every_way(bp, ("accountant", "clerk"), make_deps, world) == all_give(want)


def test_an_item_that_is_only_rows_is_judged_by_the_document(bp, tmp_path, make_deps, world):  # noqa: F811
    """No tool reads such an item, so the clerk's role takes nothing out of the accountant's invoices."""
    entity(priced_by_the_item(bp, "rows made of the item"), "item")["kind"] = "child"
    bp["workflows"] = [x for x in bp.get("workflows") or [] if x["entity"] != "item"]
    w, held = World(bp, tmp_path), ("accountant", "clerk")
    w.member("both", *held)
    w.data.put("sales_invoice", "INV", total_amount=PRICE)
    assert "total_amount" in w.call("both", "sales_invoice.get", {"id": "INV"})["result"]
    assert every_way(bp, held, make_deps, world) == all_give(SALES)


def test_an_item_that_cannot_be_read_refuses_every_way(bp, make_deps, world):  # noqa: F811
    entity(priced_by_the_item(bp), "item")["fields"][0]["type"] = "riddle"
    both = Principal("t-a", "u1", frozenset({"accountant", "clerk"}))
    for chat in (True, False):
        with pytest.raises(FieldError):
            with_rights(both, bp, chat=chat)
    assert every_way(bp, both.role_ids, make_deps, world) == all_give(set())


def test_a_field_of_a_type_that_cannot_be_read_may_be_anything(bp):
    """On another record than the item: it closes the figures over that record for whom something is kept back, and no other."""
    priced_by_the_item(bp, documents=())
    del next(f for f in entity(bp, "sales_invoice")["fields"] if f["id"] == "paid_amount")["readOnly"]
    for riddle, want in ((False, True), (True, False)):
        if riddle:
            next(f for f in entity(bp, "sales_invoice")["fields"] if f["id"] == "notes")["type"] = "riddle"
        for held, opened in (({"accountant"}, True), ({"accountant", "clerk"}, want)):
            got = {e for _, e in with_rights(Principal("t-a", "u1", frozenset(held)), bp)[0].reads}
            assert ("sales_invoice" in got) is opened and "credit_note" in got, (riddle, held)


def test_nobody_has_a_right_to_a_figure_while_the_tool_calls_keep_a_value_back(mini):
    """The two ways side by side for every role and every two roles of made-up plans, with rows that no tool reads and with
    roles that the chat may not act for. In two of three plans the plan hides fields only from `auditor_ui`, so that links decide.
    What item 11 leaves out of an item for a second, narrower role is asked per record: whoever does not get all of a record
    has no right to a figure that counts it."""
    kept_back = given = narrower = 0
    for seed in range(240):
        rng = random.Random(5000 + seed)
        bp = with_silent_roles(random_plan(mini, rng, rings=seed % 2 == 0), rng)
        for e in bp["entities"]:
            if e["id"] in ("l1", "l2") and rng.random() < .5:
                e["kind"] = "child"
            for f in e["fields"] if seed % 3 else ():
                f.pop("visibleToRoles", None)
        for p in (p for r in bp["roles"] if seed % 3 and r["id"] != "auditor_ui" for p in r["permissions"]):
            p.pop("hiddenFields", None)
        made = generate_tool_api(bp, classes(bp))
        assert made.ok, (seed, made.errors)
        plan_ = Hidden(made.tools)
        for held in held_by(bp):
            person = Principal("t-a", "u1", frozenset(held))
            right = {chat: with_rights(person, bp, chat=chat)[0].role_ids for chat in (True, False)}
            if any(plan_.of(held).values()):
                assert not any(right.values()), (seed, held)
                kept_back += any(role(bp, r)["scope"]["type"] == "company" for r in held)
            given += bool(right[True])
            for tool in (t for t in made.tools if t["entity"] and t["name"].endswith(".get")):
                gives = [r for r in held if r in tool["requires"]["roles"]]
                if gives and plan_.of(held, plan_.narrow(held, tool, gives))[tool["entity"]]:
                    for chat in (True, False):
                        got = {e for _, e in with_rights(person, bp, chat=chat)[0].reads}
                        assert tool["entity"] not in got, (seed, held, tool["entity"], chat)
                    narrower += bool(right[True])
    assert kept_back >= 500 and given >= 500 and narrower >= 50, (kept_back, given, narrower)


@pytest.mark.parametrize("seed", range(10))
def test_every_way_gives_one_answer_on_random_plans(mini, tmp_path, seed):
    """Small plans with links, rows, computed values and rules at random, and with roles that the chat may not act for. What
    each person may see is read from the plan a second time (`hidden_reference.py`). In half of the plans only a role that the
    chat may not act for hides anything, so everybody else can get a figure."""
    rng = random.Random(3000 + seed)
    bp = with_report(with_silent_roles(random_plan(mini, rng, rings=seed % 2 == 0), rng), COUNT)
    for e in bp["entities"]:
        e["fields"].append({"id": "found_by", "type": "string", "labels": {"ar": "نص", "en": "Text"}})
        for f in e["fields"] if seed >= 5 else ():
            f.pop("visibleToRoles", None)
    for p in (p for r in bp["roles"] if seed >= 5 and r["id"] != "auditor_ui" for p in r["permissions"]):
        p.pop("hiddenFields", None)
    w = World(bp, tmp_path, classes(bp))
    tools, slow, asked, held_back, given = {t["name"]: t for t in w.tools}, Slow(bp), 0, 0, 0
    for held in held_by(bp):
        opened = [r for r in held if r in slow.chat]
        for eid in (e for e in slow.records if any(slow.opens(r, e) for r in held)):
            kept = slow.hidden(held, narrow(bp, held, eid))[0][eid]
            if everywhere(w, tools, held, eid, kept):
                search_and_feed(w, tools, held, eid, kept)
                asked += 1
        if any(slow.hidden(held, False)[0].values()) or any(slow.unread(r) for r in held):
            no_figure(w, held)
            held_back += bool(opened)
        elif len({role(bp, r)["scope"]["type"] for r in opened}) == 1 and figures(bp, held):
            w.member("p", *held)
            assert code(w.call("p", "report.run", {"report_id": "sales_month", "period": PERIOD})) == "ok", held
            given += 1
    assert asked >= 40 and held_back >= 3 and (given or seed not in (5, 7))
