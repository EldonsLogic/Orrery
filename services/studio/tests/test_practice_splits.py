"""WEB-062: the splits of the practice company's reports. Every expected amount is worked out here from the month's own lines."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

import pytest

from test_practice import plan, sample_month
from test_practice_figures import COMPANIES, by_metric, figures, made, totals
from test_practice_stock import VAT, cut, held
from interview.apply_answers import _drop_field
from services.studio.practice import PracticeError

ZERO = Decimal(0)


def rows(out, report, ident) -> list:
    [table] = [t for t in out["reports"]["tables"][report] if t["id"] == ident]
    columns = [c["id"] for c in table["columns"]]
    assert all(len(r) == len(columns) for r in table["rows"]) and table["rows"]
    assert all(any(r[n] is not None for r in table["rows"]) for n in range(len(columns)))   # no empty column
    names = {r[n] for r in table["rows"] for n, c in enumerate(table["columns"]) if c["unit"] == "name"}
    assert names <= set(out["names"])
    return [dict(zip(columns, r)) for r in table["rows"]]


def sums(pairs) -> dict:
    out = defaultdict(Decimal)
    for key, value in pairs:
        out[key] += value
    return {k: v for k, v in out.items() if v}


def shown(table, key, column) -> dict:
    assert len({r[key] for r in table}) == len(table) and not any(r.get(column) == "0.00" for r in table)
    return {r[key]: Decimal(r[column]) for r in table if r.get(column) is not None}


def check(bp, month, ids):
    out, waiting = figures(bp, month, ids), set(held(bp, month, ids))
    docs, results = month["documents"], {i: by_metric(r["rows"]) for i, r in out["reports"]["results"].items()}
    sales, whole = totals(month, "sales_invoice"), results["sales_overview"]
    for ident, column, key in (("by_customer", "customer", "party"), ("by_branch", "branch", "branch")):
        table = rows(out, "sales_overview", ident)
        entered = sums((d[key], sales[d["id"]][0]) for d in docs["sales_invoice"] if d["id"] not in waiting)
        waits = sums((d[key], sales[d["id"]][0]) for d in docs["sales_invoice"] if d["id"] in waiting)
        assert (shown(table, column, "sales"), shown(table, column, "waiting")) == (entered, waits)
        assert sum(entered.values()) == Decimal(whole.get("sales.revenue_net", whole.get("sales.revenue")))
        assert sum(waits.values()) == Decimal(whole.get("sales.waiting", "0"))
        if column == "customer":
            size = [entered.get(r[column], ZERO) + waits.get(r[column], ZERO) for r in table]
            assert size == sorted(size, reverse=True)

    orders = rows(out, "my_orders", "orders")
    assert [(r["day"], r["document"], r["customer"]) for r in orders] == sorted((d["date"], d["id"], d["party"]) for d in docs["sales_order"])
    moved = {m["order"] for m in month["stock"]["moves"]}   # an order whose goods moved shows that; every other one shows its approval
    assert {r["document"]: r["state"] for r in orders if r["document"] not in moved} == {
        d["id"]: "waiting" if d["id"] in waiting else "approved" if d["id"] in ids else "no_approval" for d in docs["sales_order"] if d["id"] not in moved}
    billed = {d["against"] for d in docs["sales_invoice"] if d["id"] not in waiting}
    assert all(r["state"] in ("delivered", "part_delivered", *(["invoiced"] if r["document"] in billed else [])) for r in orders if r["document"] in moved)
    assert sum(r["state"] != "waiting" for r in orders) == results["my_orders"]["sales.order_count"] == whole["sales.order_count"]
    waits_here = {h["ref"]: h["amount"]["amount"] for h in out["home"]["approvals"]}
    assert all(r["amount"] == waits_here[r["document"]] for r in orders if r["state"] == "waiting")

    last = date.fromisoformat(month["period"][1])
    for report, kind, party in (("receivables_aging", "sales_invoice", "customer"), ("payables_aging", "purchase_invoice", "supplier")):
        paid = sums((p["against"], Decimal(p["amount"])) for p in docs["payment"] if p["id"] not in waiting)
        owed = {i: n + v - paid.get(i, ZERO) for i, (n, v) in totals(month, kind).items() if i not in waiting}
        owed = {i: left for i, left in owed.items() if left}
        assert Decimal(next(iter(results[report].values()))) == sum(owed.values())
        if not owed:
            assert report not in out["reports"]["tables"]
            continue
        due = {d["id"]: (date.fromisoformat(d["due_date"]) - last).days for d in docs[kind]}
        whose = {d["id"]: d["party"] for d in docs[kind]}
        invoices = rows(out, report, "by_invoice")
        assert {r["document"]: (r[party], Decimal(r["owed"])) for r in invoices} == {i: (whose[i], left) for i, left in owed.items()}
        for r in invoices:
            days = due[r["document"]]
            assert (r.get("days_left"), r.get("days_late")) == ((days, None) if days >= 0 else (None, -days))
        assert [r["due"] for r in invoices] == sorted(r["due"] for r in invoices)
        people = rows(out, report, "by_" + party)
        assert shown(people, party, "owed") == sums((whose[i], left) for i, left in owed.items())
        assert shown(people, party, "late") == sums((whose[i], left) for i, left in owed.items() if due[i] < 0)
    return out


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_every_split_adds_up_to_the_figure_of_its_report(country, currency, vat):
    bp, month = made(country, currency, vat)
    waiting = held(bp, month)
    for ids in ([], ["INV-0003", "INV-0004", "PAY-0001", "BILL-0002", "SO-0012"], waiting):
        out = check(bp, month, ids)
        reports = out["reports"]
        assert len(bp["reports"]) == 6 == len(reports["reports"]) + len(reports["without"])
        assert [w["en"] for w in reports["without"]] == ([] if vat else ["VAT summary"])


def test_prices_with_vat_inside_and_other_plans_add_up():
    for answers in ((("q_prices_include_vat", True),), (("q_customer_terms", 0), ("q_supplier_terms", 0))):
        bp, month = made("ae", "AED", True, answers)
        for ids in ([], held(bp, month)):
            out = check(bp, month, ids)
    assert all(r["days_late"] > 0 for r in rows(out, "receivables_aging", "by_invoice"))   # to be paid on the day itself


def test_the_sample_company_of_the_emirates():
    bp = plan(branches=2, **VAT)
    month = sample_month(bp)
    first, last = figures(bp, month), figures(bp, month, held(bp, month))
    assert {k: [t["id"] for t in v] for k, v in first["reports"]["tables"].items()} == {
        "sales_overview": ["by_customer", "by_branch"], "stock_on_hand": ["low_stock", "by_warehouse"], "my_orders": ["orders"]}
    assert [t["id"] for t in last["reports"]["tables"]["receivables_aging"]] == ["by_customer", "by_invoice"]
    assert [t["id"] for t in last["reports"]["tables"]["payables_aging"]] == ["by_supplier", "by_invoice"]
    [branches] = [t for t in last["reports"]["tables"]["sales_overview"] if t["id"] == "by_branch"]
    assert [c["id"] for c in branches["columns"]] == ["branch", "sales"] and [r[0] for r in branches["rows"]] == ["hq", "branch_2"]
    assert last["names"]["branch_2"] == {"en": "Branch 2", "ar": "الفرع 2"}


def test_an_invoice_is_late_from_the_day_after_its_due_day():
    bp = plan(branches=2, **VAT)
    month = sample_month(bp)
    last = date.fromisoformat(month["period"][1])
    for invoice, day in zip(month["documents"]["sales_invoice"], (last, last - timedelta(days=1), last + timedelta(days=1))):
        invoice["due_date"] = day.isoformat()
    out = check(bp, month, ["INV-0001", "INV-0002", "INV-0003"])
    assert [(r["document"], r["days_left"], r["days_late"]) for r in rows(out, "receivables_aging", "by_invoice")] \
        == [("INV-0002", None, 1), ("INV-0001", 0, None), ("INV-0003", 1, None)]
    [late] = [r for r in rows(out, "receivables_aging", "by_customer") if r["late"]]
    assert Decimal(late["late"]) == sum(totals(month, "sales_invoice")["INV-0002"])


def test_home_counts_the_late_invoices_as_the_report_does():
    bp = plan(branches=2, **VAT)
    month = sample_month(bp)
    last = date.fromisoformat(month["period"][1])
    for invoice, days in zip(month["documents"]["sales_invoice"], (0, 1, 9, 1)):
        invoice["due_date"] = (last - timedelta(days=days)).isoformat()

    def overdue(*ids):
        [kpi] = [k for k in figures(bp, month, list(ids))["home"]["kpis"] if k["id"] == "receivables"]
        return kpi.get("overdue")

    assert overdue() is None                          # nothing is entered yet
    assert overdue("INV-0001") is None                # due on the last day itself
    assert overdue("INV-0001", "INV-0002") == 1
    assert overdue("INV-0001", "INV-0002", "INV-0003") == 2
    assert overdue("INV-0004") == 1
    assert overdue("INV-0004", "PAY-0002") is None    # late, but paid in full


def test_a_plan_without_due_dates_or_payments_leaves_them_out():
    bp = plan(branches=2, **VAT)
    _drop_field("sales_invoice", "due_date")(bp)
    out = figures(bp, sample_month(bp), ["INV-0001"])
    assert set(rows(out, "receivables_aging", "by_invoice")[0]) == {"customer", "document", "owed"}
    bp = cut(plan(branches=2, **VAT), "payment")
    month = sample_month(bp)
    out = figures(bp, month, held(bp, month))
    assert len(rows(out, "receivables_aging", "by_invoice")) == 7


@pytest.mark.parametrize("change,where", [
    (lambda d: d["sales_invoice"][0].update(branch="branch_9"), "sales_invoice INV-0001 branch"),
    (lambda d: d["sales_invoice"][0].update(due_date="detail"), "sales_invoice INV-0001 due_date")])
def test_a_split_that_cannot_be_is_refused(change, where):
    bp = plan(branches=2, **VAT)
    month = sample_month(bp)
    change(month["documents"])
    with pytest.raises(PracticeError) as stopped:
        figures(bp, month, ["INV-0001"])
    assert (stopped.value.code, stopped.value.where) == ("PRACTICE-MONTH", "month: " + where)


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_the_tables_keep_no_word_of_their_own(country, currency, vat):
    out = figures(*made(country, currency, vat))
    assert not any(isinstance(cell, (dict, float)) for tables in out["reports"]["tables"].values() for t in tables for r in t["rows"] for cell in r)
    assert {c["unit"] for tables in out["reports"]["tables"].values() for t in tables for c in t["columns"]} \
        <= {"name", "text", "day", "count", "number", "money", "state"}
    assert "sales_rep" not in json.dumps(out["reports"]["tables"])
