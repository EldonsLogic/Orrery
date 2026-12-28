"""OPR-004 (ADR-0153 items 7 and 14): search and saved reports are ways to a record or a figure beside the tool calls. Each is
held against the real authorizer on the same plan and the same people: neither may tell more than it does. Made-up data."""
import itertools
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pytest
from authz_world import World, code
from test_authorize_fields import HIDE, PRICE, entity, mark, role
from test_authorize_made_of import SUMS, TOTALS, add
from test_authorize_table import PLANS, plan

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "services/blueprint/events"))

from metrics import MetricService, Principal, default_registry  # noqa: E402
from metrics.rights import with_rights  # noqa: E402
from reports import ReportError  # noqa: E402
from reports.run import SavedReports  # noqa: E402
from runtime.metric_tool import MetricToolPort  # noqa: E402
from runtime.models import ToolRequest  # noqa: E402
from search.memory import InMemoryBackend, Meta  # noqa: E402
from search.service import INBOX, Found, SearchService  # noqa: E402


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
    """The minimal plan with one text field on the order. The keeper may not see the selling price, and with one line the
    subtotal is that price. The text on the order that code writes holds the total."""
    add(mini, "sales_order", "reference", "string")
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
        "data": {"posting_date": "2030-01-15", "document_id": "INV", "document_type": "invoice", "total": "777.00", "currency": "SAR"}}


def with_report(bp, figure="sales.revenue"):
    """A saved report over one figure of the month, shared with everybody: only the right to the figure can hold it back."""
    bp["reports"] = [{"id": "sales_month", "kind": "report", "labels": {"ar": "مبيعات", "en": "Sales"}, "metrics": [{"ref": figure}],
                      "visibleToRoles": [r["id"] for r in bp["roles"]],
                      "provenance": {"source": "interview", "ref": "report_builder", "humanEdited": False}}]
    return bp


def figures(bp, held, port=False):
    """The month's sales as this person gets them: from the saved report, or from `metric.query`."""
    service = MetricService(default_registry(), lambda tenant: [SALE])
    if port:
        r = MetricToolPort(service, blueprint=lambda tenant: bp).call(ToolRequest(
            tool="metric.query", arguments={"metric": "sales.revenue", "period": PERIOD, "currency": "SAR"}, idempotency_key="",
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
