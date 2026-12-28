"""WEB-062: books in a currency with three decimals. Every expected amount is worked out in the checks of the other test files, from the
month's own lines, rounded once in the smallest coin."""
from __future__ import annotations

from decimal import Decimal

import pytest

from test_practice import plan, practise, release, small_month
from test_practice_bank import check as check_bank
from test_practice_figures import check_agreement, made, totals
from test_practice_records import company_records
from test_practice_splits import check as check_splits
from test_practice_stock import check as check_stock, held
from services.datasets.plan_month import sample_month
from services.studio.practice import PracticeError
from simulator.money import EXPONENT

BOOKS = [("sa", "KWD"), ("ae", "KWD"), ("eg", "KWD"), ("sa", "BHD"), ("ae", "OMR"), ("eg", "JOD")]


def value(money) -> Decimal:
    return Decimal(money["value"])


@pytest.mark.parametrize("inside", [False, True])
@pytest.mark.parametrize("country,currency", BOOKS)
def test_every_figure_agrees_with_nothing_one_and_everything_approved(country, currency, inside):
    bp, month = made(country, currency, True, (("q_prices_include_vat", inside),))
    everything = held(bp, month)
    assert {p["id"] for p in month["documents"]["payment"]} | {i["id"] for i in month["documents"]["sales_invoice"]} <= set(everything)
    for ids in ([], ["INV-0004"], ["INV-0004", "PAY-0002"], everything):
        for check in (check_agreement, check_bank, check_splits, check_stock):
            check(bp, month, ids)
    assert practise(bp, month)["month"]["warnings"] == [] and release(bp, month, everything)["month"]["verdict"] == "pass"

    rows = {kind: {r["id"]: r for r in found} for kind, found in company_records(bp, month, everything)["rows"].items()}
    sold, bought = rows["sales_invoice"], rows["purchase_invoice"]
    assert [r["state"] for r in (sold["INV-0004"], sold["INV-0003"], bought["BILL-0001"])] == ["paid", "part_paid", "paid"]
    assert sold["INV-0004"]["outstanding_amount"] == bought["BILL-0001"]["outstanding_amount"] == {"value": "0.000", "currency": currency}
    for kind in ("sales_invoice", "purchase_invoice"):
        for ident, (net, vat) in totals(month, kind).items():
            assert (value(rows[kind][ident]["subtotal"]), value(rows[kind][ident]["vat_amount"])) == (net, vat)
    quoted = [o for o in rows["sales_order"].values() if "sales_quote" in o]   # the made-up papers beside the books follow the same rounding
    assert quoted and all(rows["sales_quote"][o["sales_quote"]]["total_amount"] == o["total_amount"] for o in quoted)
    for bill in bought.values():
        assert bill["total_amount"] == rows["purchase_order"][bill["purchase_order"]]["total_amount"]


@pytest.mark.parametrize("currency", EXPONENT)
def test_the_sample_month_pays_in_the_smallest_coin_of_every_currency_the_books_may_have(currency):
    """The sample month and the test month keep their own lists of currencies; here they are held together."""
    bp = plan(country="eg", currency=currency, branches=2, vat_registered=True)
    month = sample_month(bp)
    rows = company_records(bp, month, held(bp, month))["rows"]
    assert [value(r["outstanding_amount"]) for r in rows["sales_invoice"] if r["id"] == "INV-0004"] == [0]
    part = next(p["amount"] for p in month["documents"]["payment"] if p["id"] == "PAY-0001")
    assert len(part.split(".")[1]) == EXPONENT[currency]


@pytest.mark.parametrize("currency,amount,fits", [("KWD", "500.004", True), ("KWD", "500.0004", False), ("KWD", "500.", False),
                                                  ("AED", "500.00", True), ("AED", "500.004", False)])
def test_a_payment_has_no_more_decimals_than_its_currency(currency, amount, fits):
    bp, month = plan(currency=currency), small_month(currency=currency)
    month["documents"]["payment"][0]["amount"] = amount
    if fits:
        assert {h["id"]: h["amount"] for h in practise(bp, month)["held"]}["PAY-1"] == amount
    else:
        with pytest.raises(PracticeError) as stopped:
            practise(bp, month)
        assert (stopped.value.code, stopped.value.where) == ("PRACTICE-MONTH", "month: payment PAY-1 amount")
