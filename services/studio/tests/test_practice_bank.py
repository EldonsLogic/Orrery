"""WEB-062: the practice company knows its bank and cash balance. Every expected sum is worked out here from the month's payments."""
from __future__ import annotations

import json
from decimal import Decimal

import pytest

from test_practice import plan, release, sample_month
from test_practice_figures import COMPANIES, by_metric, figures, made
from test_practice_stock import VAT, cut, held
from services.studio.practice import PracticeError


def amount(value) -> Decimal:
    return Decimal(value["amount"])


def moves(out) -> list:
    [table] = out["departments"]["tables"]["accounting"]
    return [dict(zip([c["id"] for c in table["columns"]], row)) for row in table["rows"]]


def check(bp, month, ids):
    """The opening balance and the entered payments, account by account; what waits is only beside them."""
    out, waiting = figures(bp, month, ids), set(held(bp, month, ids))
    account = {r["account"]: Decimal(r["amount"]) for r in month["bank"]["opening"]}
    waits, entered = {"in": Decimal(0), "out": Decimal(0)}, []
    for p in month["documents"]["payment"]:
        out_of = p["payment_type"] == "pay"
        if p["id"] in waiting:
            waits["out" if out_of else "in"] += Decimal(p["amount"])
        else:
            account["cash" if p["method"] == "cash" else "bank"] += Decimal(p["amount"]) * (-1 if out_of else 1)
            entered.append(p["id"])
    cash, rows = out["home"]["cash"], moves(out)
    assert {a: amount(cash[a]) for a in ("bank", "cash")} == account and min(account.values()) >= 0
    assert {side: amount(v) for side, v in cash.get("waiting", {}).items()} == {side: v for side, v in waits.items() if v}
    assert amount(cash["value"]) == sum(account.values()) == Decimal(rows[-1]["balance"])
    assert by_metric(out["departments"]["homes"]["accounting"]["figures"])["finance.cash_position"] == cash["value"]["amount"]
    assert {v["currency"] for v in (cash["value"], cash["bank"], cash["cash"])} == {month["currency"]} and cash["madeUp"] is True
    balance = Decimal(rows[0]["balance"])
    assert balance == sum(Decimal(r["amount"]) for r in month["bank"]["opening"]) and rows[0]["day"] == month["period"][0]
    for r in rows[1:]:
        balance += Decimal(r["in"] or 0) - Decimal(r["out"] or 0)
        assert Decimal(r["balance"]) == balance >= 0 and (r["in"] is None) != (r["out"] is None)
        assert r["party"] in out["names"] and r["what"] in out["names"]
    assert sorted(r["document"] for r in rows[1:]) == sorted(entered) and [r["day"] for r in rows] == sorted(r["day"] for r in rows)
    return out, sum(account.values())


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_the_balance_is_the_opening_and_what_a_person_approved(country, currency, vat):
    bp, month = made(country, currency, vat)
    waiting = held(bp, month)
    _, first = check(bp, month, [])
    assert first == sum(Decimal(r["amount"]) for r in month["bank"]["opening"])
    check(bp, month, ["INV-0003", "PAY-0001"])
    out, last = check(bp, month, waiting)
    received = Decimal(by_metric(out["departments"]["homes"]["accounting"]["figures"])["finance.money_received"])
    assert last - first == received - sum(Decimal(p["amount"]) for p in month["documents"]["payment"] if p["payment_type"] == "pay")


def test_the_sample_company_of_the_emirates():
    bp = plan(branches=2, **VAT)
    month = sample_month(bp)
    first, last = figures(bp, month), figures(bp, month, held(bp, month))
    assert first["home"]["cash"] == {"value": {"amount": "123000.00", "currency": "AED"}, "bank": {"amount": "120000.00", "currency": "AED"},
                                     "cash": {"amount": "3000.00", "currency": "AED"}, "waiting": {"in": {"amount": "6722.02", "currency": "AED"}, "out": {"amount": "2988.09", "currency": "AED"}},
                                     "madeUp": True}
    assert last["home"]["cash"]["value"]["amount"] == "126733.93" and "waiting" not in last["home"]["cash"]
    assert moves(last)[1] == {"day": "2026-10-16", "what": "payment_in", "document": "PAY-0001", "party": "CUST-002", "in": "1606.00", "out": None,
                              "balance": "124606.00"}
    assert moves(last)[-1] == {"day": "2026-10-21", "what": "payment_out", "document": "PAY-0003", "party": "SUP-001", "in": None, "out": "2988.09",
                               "balance": "126733.93"}
    assert first["waiting"] == 16 and last["waiting"] == 0
    assert last["names"]["opening_balance"] == {"en": "Opening balance (made up)", "ar": "الرصيد الافتتاحي (تجريبي)"}


def test_cash_goes_to_the_cash_box():
    bp = plan(branches=2, **VAT)
    month = sample_month(bp)
    next(p for p in month["documents"]["payment"] if p["id"] == "PAY-0001")["method"] = "cash"
    out, _ = check(bp, month, held(bp, month))
    assert out["home"]["cash"]["cash"]["amount"] == "4606.00"


def test_a_payment_without_its_invoice_is_still_refused():
    bp, month = made("ae", "AED", True)
    with pytest.raises(PracticeError, match="PRACTICE-PAYMENT"):
        figures(bp, month, ["PAY-0001"])


def test_a_plan_without_payments_shows_no_balance_and_no_zero():
    bp = cut(plan(branches=2, **VAT), "payment")
    month = sample_month(bp)
    out = figures(bp, month, held(bp, month))
    assert "cash" not in out["home"] and out["departments"]["tables"] == {} and "cash_position" not in json.dumps(out)


@pytest.mark.parametrize("country,currency,vat", COMPANIES)
def test_nothing_else_changes(country, currency, vat):
    """The same month without its bank gives every other figure and waiting item as it is."""
    bp, month = made(country, currency, vat)
    bare = {k: v for k, v in month.items() if k != "bank"}
    for ids in ([], held(bp, month)):
        assert release(bp, month, ids) == release(bp, bare, ids)
        now, before = figures(bp, month, ids), figures(bp, bare, ids)
        assert now["home"].pop("cash") and now["departments"]["tables"].pop("accounting")   # the low items stay, equal in both
        assert now["departments"]["homes"]["accounting"]["figures"].pop()["metric_id"] == "finance.cash_position"
        assert set(before["names"]) <= set(now.pop("names")) and before.pop("names") and now == before


@pytest.mark.parametrize("change,where", [
    (lambda m: m["documents"]["payment"][0].update(method="barter"), "payment PAY-0001 method"),
    (lambda m: m["documents"]["payment"][0].pop("method"), "payment PAY-0001 method"),
    (lambda m: m["bank"]["opening"].pop(), "opening balance"),
    (lambda m: m["bank"]["opening"][0].update(amount="5.00"), "balance below zero"),
    (lambda m: m["bank"]["opening"].append(m["bank"]["opening"][0]), "opening balance"),
    (lambda m: m["bank"]["opening"][0].update(amount="-5.00"), "opening balance")])
def test_money_that_cannot_be_is_refused_not_dropped(change, where):
    bp = plan(branches=2, **VAT)
    month = sample_month(bp)
    change(month)
    with pytest.raises(PracticeError) as stopped:
        figures(bp, month, ["BILL-0001", "PAY-0003"])
    assert (stopped.value.code, stopped.value.where) == ("PRACTICE-MONTH", "month: " + where)
