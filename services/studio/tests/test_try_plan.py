"""WEB-062: "Try your plan" is worked out by code from the plan's own approval rules."""
from __future__ import annotations

import copy
from decimal import Decimal

import pytest

from services.studio import apphost  # first: it puts the interview packages on the path
from services.studio.try_plan import read_amount, try_order
from interview.apply_answers import apply_answers

BASE = apphost.instantiate(apphost.TEMPLATE, {"name_en": "Al Noor Trading", "name_ar": "النور للتجارة", "country": "ae",
                                              "branches": 2, "currency": "AED"}, now="2026-12-23T00:00:00Z")


def plan(**answers):
    done = apply_answers(BASE, answers)
    assert not done.held
    return done.blueprint


@pytest.mark.parametrize("text,value", [
    ("80000", "80000"), (" 80,000 ", "80000"), ("80000.5", "80000.5"), ("٨٠٬٠٠٠", "80000"), ("٧٥٠٠٠٫٠١", "75000.01"),
    ("999,999,999,999", "999999999999")])
def test_an_amount_is_read_as_typed(text, value):
    assert read_amount(text) == Decimal(value)


@pytest.mark.parametrize("text", ["", "0", "0.00", "-5", "+5", "1e9", "8,00", "80,00,000", "1.234", "NaN", "Infinity", "80 000",
                                  "AED 5", "1" * 13, "1" * 400, "٨٠,", "²", "80\n000", None, 80000, True, ["8"], {"a": 1}])
def test_anything_else_is_not_an_amount(text):
    assert read_amount(text) is None


@pytest.mark.parametrize("amount,needed", [("74999.99", False), ("75000", False), ("75000.01", True), ("80000", True)])
def test_the_owners_limit_decides(amount, needed):
    got = try_order(plan(q_sales_order_threshold=75000, q_sales_approver="owner"), Decimal(amount))
    assert got["limit"] == "75,000" and got["currency"] == "AED"
    # the owner approves; passing it on to the owner again is not a step
    assert got["steps"] == ([{"role": {"en": "Owner", "ar": "المالك"}, "hours": None, "then": None}] if needed else [])


def test_the_usual_rule_passes_to_the_owner_when_nobody_answers():
    got = try_order(plan(), Decimal("80000.5"))
    assert (got["amount"], got["limit"]) == ("80,000.50", "50,000")
    assert [(s["role"]["en"], s["hours"], s["then"]["en"]) for s in got["steps"]] == [("General manager", 48, "Owner")]


def test_steps_come_in_the_plans_order_and_the_plan_is_not_changed():
    bp = plan()
    bp["approvals"][0]["steps"] = [{"order": 2, "approverRole": "owner", "mode": "any_one"},
                                   {"order": 1, "approverRole": "general_manager", "mode": "any_one"}]
    before = copy.deepcopy(bp)
    assert [s["role"]["en"] for s in try_order(bp, Decimal(60000))["steps"]] == ["General manager", "Owner"]
    assert bp == before


@pytest.mark.parametrize("change", [{"field": "branch"}, {"op": "in"}, {"value": "75000"}, {"value": True}, {"value": None}])
def test_a_rule_the_code_cannot_read_is_never_no_approval(change):
    bp = plan()
    bp["approvals"][0]["conditions"].append({"field": "total_amount", "op": "gt", "value": 1, **change})
    with pytest.raises((KeyError, ValueError)):
        try_order(bp, Decimal(10))
