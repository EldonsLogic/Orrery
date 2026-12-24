"""WEB-062: the money the sample month starts with (services/datasets/plan_bank.py)."""
from __future__ import annotations

import json

import pytest

from test_plan_month import COUNTRIES, plan
from services.datasets import plan_month
from services.datasets.plan_month import sample_month


@pytest.mark.parametrize("country,bank,cash", [("AE", "120000.00", "3000.00"), ("SA", "120000.00", "3000.00"),
                                               ("QA", "120000.00", "3000.00"), ("EG", "1200000.00", "30000.00")])
def test_the_opening_balance_of_each_country(country, bank, cash):
    for more in ({}, {"currency": "USD"}):   # another currency takes the figures of the plan's country
        made = sample_month(plan(country, country != "QA", **more))["bank"]
        assert made == {"made_up": True, "opening": [{"account": "bank", "amount": bank}, {"account": "cash", "amount": cash}]}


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
