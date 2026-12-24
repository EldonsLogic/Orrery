"""WEB-062: the money the sample month starts with (services/datasets/plan_bank.py)."""
from __future__ import annotations

import json
from decimal import Decimal

import pytest

from test_plan_month import COUNTRIES, plan, total
from services.datasets import plan_month
from services.datasets.plan_month import sample_month


@pytest.mark.parametrize("country,bank,cash", [("AE", "120000.00", "3000.00"), ("SA", "120000.00", "3000.00"),
                                               ("QA", "120000.00", "3000.00"), ("EG", "1200000.00", "30000.00")])
def test_the_opening_balance_of_each_country(country, bank, cash):
    for more in ({}, {"currency": "USD"}):   # another currency takes the figures of the plan's country
        made = sample_month(plan(country, country != "QA", **more))["bank"]
        assert made == {"made_up": True, "opening": [{"account": "bank", "amount": bank}, {"account": "cash", "amount": cash}]}


@pytest.mark.parametrize("country", COUNTRIES)
def test_one_supplier_invoice_is_paid_in_full(country):
    month = sample_month(plan(country, country != "QA"))
    [paid] = [p for p in month["documents"]["payment"] if p["payment_type"] == "pay"]
    bill = month["documents"]["purchase_invoice"][0]
    assert (paid["id"], paid["against"], paid["party"], paid["method"], paid["made_up"]) == ("PAY-0003", "BILL-0001", bill["party"], "bank_transfer", True)
    assert Decimal(paid["amount"]) == total(bill, month["tax"]["rate"]) and paid["date"] >= bill["date"]


def test_without_supplier_invoices_none_is_paid():
    blueprint = plan("AE")
    blueprint["entities"] = [e for e in blueprint["entities"] if e["id"] != "purchase_invoice"]
    assert [p["id"] for p in sample_month(blueprint)["documents"]["payment"]] == ["PAY-0001", "PAY-0002"]


@pytest.mark.parametrize("country", COUNTRIES)
def test_a_plan_without_payments_has_no_bank_and_the_rest_stays(country, monkeypatch):
    blueprint = plan(country, country != "QA")
    now = sample_month(blueprint)
    monkeypatch.setattr(plan_month, "sample_bank", lambda *a: None)
    before = sample_month(blueprint)
    assert json.dumps({k: v for k, v in now.items() if k != "bank"}) == json.dumps(before)
    monkeypatch.undo()
    blueprint["entities"] = [e for e in blueprint["entities"] if e["id"] != "payment"]
    assert "bank" not in sample_month(blueprint)
