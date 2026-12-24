"""WEB-062: the record types beside the month's books: purchase orders behind the supplier invoices, goods received, quotes, price lists,
a credit note and a stock transfer. They change no figure but the number of purchase orders."""
from __future__ import annotations

import copy
import json
from decimal import Decimal

import pytest

from test_practice import plan, release, sample_month
from test_practice_figures import COMPANIES, by_metric, figures, made
from test_practice_records import changed, company_records
from test_practice_stock import VAT, cut, held
from services.studio.practice import PracticeError

NEW = {"price_list", "sales_quote", "credit_note", "stock_transfer", "purchase_receipt"}


def rows(bp, month, kind, ids=()):
    return {r["id"]: r for r in company_records(bp, month, ids)["rows"].get(kind, [])}


def lines(record):
    return [(n["item"], n["quantity"]) for n in record["lines"]]


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_goods_received_stand_between_the_order_and_the_supplier_invoice(country, currency, vat):
    bp, month = made(country, currency, vat)
    orders, received, bills = (rows(bp, month, k) for k in ("purchase_order", "purchase_receipt", "purchase_invoice"))
    assert len(bills) == len(received) == 3
    for got, bill in zip(received.values(), bills.values()):
        order = orders[got["purchase_order"]]
        assert bill["purchase_order"] == order["id"] and got["supplier"] == bill["supplier"] == order["supplier"]
        assert got["warehouse"] == order["warehouse"] and lines(got) == lines(bill) == lines(order)
        assert "history" not in got and order["order_date"] <= got["receipt_date"] <= bill["invoice_date"]
        assert order["total_amount"] == bill["total_amount"] and got["state"] == "recorded"


@pytest.mark.parametrize("inside", [False, True])
def test_goods_of_an_order_that_waits_are_not_received_yet(inside):
    bp = changed({"q_po_threshold": "900"}, branches=2, vat_registered=True, inside=inside)
    month = sample_month(bp)
    waiting = [i for i in held(bp, month) if i.startswith("PO-")]
    ids = {"GR-0001", "GR-0002", "GR-0003"}
    before, after = rows(bp, month, "purchase_receipt"), rows(bp, month, "purchase_receipt", waiting)
    assert {r["state"] for r in before.values()} == {"draft"} and {r["state"] for r in after.values()} == {"recorded"} and set(before) == ids
    stock = [Decimal(by_metric(figures(bp, month, i)["departments"]["homes"]["inventory"]["figures"])["inventory.stock_value"]) for i in ([], waiting)]
    goods = sum(Decimal(r["subtotal"]["value"]) for r in rows(bp, month, "purchase_invoice").values())
    # Prices with VAT inside: each row of stock and each invoice is rounded once, so the seven rows and three invoices may differ by cents.
    assert goods > 4000 and abs(stock[1] - stock[0] - goods) <= (Decimal("0.05") if inside else 0)


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_a_quote_became_its_order(country, currency, vat):
    bp, month = made(country, currency, vat)
    quotes, orders, lists = (rows(bp, month, k) for k in ("sales_quote", "sales_order", "price_list"))
    linked = {o["sales_quote"]: o for o in orders.values() if "sales_quote" in o}
    assert set(linked) == set(quotes) == {"QT-0001", "QT-0002"}
    for quote in quotes.values():
        order = linked[quote["id"]]
        assert quote["lines"] == order["lines"] and quote["quote_date"] <= order["order_date"] <= quote["valid_until"]
        assert all(quote[k] == order[k] for k in ("customer", "branch", "price_list", "subtotal", "vat_amount", "total_amount")) and "state" not in quote
    [usual] = [p for p in lists.values() if p["is_default"]]
    rates = {n["item"]: n["rate"] for n in usual["lines"]}
    assert len(lists) == 2 and len(rates) == len(month["items"])
    for order in orders.values():   # every order of the month has the prices of its list
        assert order["price_list"] == usual["id"] and all(n["unit_price"] == rates[n["item"]] for n in order["lines"])


def test_an_order_at_another_price_names_no_list():
    bp = plan(branches=2, **VAT)
    month = sample_month(bp)
    month["documents"]["sales_order"][0]["lines"][0]["unit_price"] = "14.00"
    assert "price_list" not in rows(bp, month, "sales_order")["SO-0001"]


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_drafts_change_nothing_and_wait_for_no_one(country, currency, vat):
    bp, month = made(country, currency, vat)
    bare = {k: v for k, v in month.items() if k != "records"}
    for ids in ([], held(bp, month)):
        assert figures(bp, month, ids) == figures(bp, bare, ids) and release(bp, month, ids) == release(bp, bare, ids)
        [credit], [transfer] = (rows(bp, month, k, ids).values() for k in ("credit_note", "stock_transfer"))
        assert credit["state"] == transfer["state"] == "draft" and "waiting" not in credit and "waiting" not in transfer
        invoice = rows(bp, month, "sales_invoice", ids)[credit["sales_invoice"]]
        assert credit["customer"] == invoice["customer"] and Decimal(credit["total_amount"]["value"]) < Decimal(invoice["total_amount"]["value"])
        assert credit["credit_date"] >= invoice["invoice_date"] and lines(credit)[0][0] in [i for i, _ in lines(invoice)]
        tables = {t["id"]: t["rows"] for t in figures(bp, month, ids)["reports"]["tables"]["stock_on_hand"]}
        there = {(r[0], r[1]): r[2] for r in tables["by_warehouse"]}
        assert transfer["source_warehouse"] != transfer["destination_warehouse"]
        assert all(int(n) <= there[transfer["source_warehouse"], i] for i, n in lines(transfer))


def test_what_a_plan_leaves_out_has_no_records():
    one = plan(**VAT)
    assert company_records(one, sample_month(one))["rows"]["stock_transfer"] == []   # nowhere to move goods to
    for gone in ("sales_quote", "stock_transfer", "purchase_receipt"):
        bp = cut(plan(branches=2, **VAT), gone)
        month = sample_month(bp)
        out = company_records(bp, month)["rows"]
        assert gone not in month["records"] and gone not in out and all(out[k] for k in NEW - {gone})
    bp = cut(plan(branches=2, **VAT), "sales_quote", "price_list")
    out = company_records(bp, sample_month(bp))["rows"]
    assert not any("price_list" in o or "sales_quote" in o for o in out["sales_order"])


@pytest.mark.parametrize("kind,change,where", [
    ("price_list", lambda r: r["lines"][0].update(rate="detail"), "price lists"),
    ("price_list", lambda r: r["lines"][0].update(item="detail"), "price lists"),
    ("price_list", lambda r: r["name"].update(en="detail \u202e"), "price lists"),
    ("sales_quote", lambda r: r.update(order="SO-0001"), "sales_quote QT-0001 order"),   # of another customer
    ("sales_quote", lambda r: r.update(valid_until="detail"), "sales_quote QT-0001 valid_until"),
    ("credit_note", lambda r: r.update(against="SO-0006"), "credit_note CN-0001 against"),
    ("credit_note", lambda r: r.update(reason="detail"), "credit_note CN-0001 reason"),
    ("stock_transfer", lambda r: r.update(destination_warehouse=r["source_warehouse"]), "stock transfer"),
    ("stock_transfer", lambda r: r.update(destination_warehouse="detail"), "stock_transfer ST-0001 destination_warehouse"),
    ("stock_transfer", lambda r: r["lines"][0].update(quantity="-1"), "stock transfer")])
def test_a_record_that_cannot_be_is_refused_without_its_text(kind, change, where):
    bp = plan(branches=2, **VAT)
    month = sample_month(bp)
    change(month["records"][kind][0])
    with pytest.raises(PracticeError) as stopped:
        company_records(bp, month)
    assert (stopped.value.code, stopped.value.where) == ("PRACTICE-MONTH", "month: " + where) and "detail" not in str(stopped.value)


def test_everything_made_up_says_so_and_the_month_is_only_read():
    bp = plan(branches=2, **VAT)
    month = sample_month(bp)
    before = copy.deepcopy(month)
    company_records(bp, month)
    assert month == before
    assert all(r["made_up"] is True for found in month["records"].values() for r in found)
    assert [o["id"] for o in month["documents"]["purchase_order"] if o.get("made_up")] == ["PO-0003", "PO-0004", "PO-0005"]
    assert "made_up" not in json.dumps(company_records(bp, month))
