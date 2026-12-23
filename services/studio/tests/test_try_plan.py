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


def tried(bp, amount, kind="sales_order"):
    asked = read_amount({"kind": kind, "percent" if kind == "discount" else "amount": str(amount)})
    assert asked.refused is None
    return try_order(bp, asked)


def who(got):
    return [(s["role"]["en"], s["hours"], s["then"] and s["then"]["en"]) for s in got["steps"]]


@pytest.mark.parametrize("text,value", [
    ("80000", "80000"), (" 80,000 ", "80000"), ("80000.5", "80000.5"), ("٨٠٬٠٠٠", "80000"), ("٧٥٠٠٠٫٠١", "75000.01"),
    ("999,999,999,999", "999999999999")])
def test_an_amount_is_read_as_typed(text, value):
    assert read_amount({"amount": text}) == ("sales_order", Decimal(value), None)  # only an amount: a sales order
    assert read_amount({"kind": "purchase_order", "amount": text}) == ("purchase_order", Decimal(value), None)


@pytest.mark.parametrize("text", ["", "0", "0.00", "-5", "+5", "1e9", "8,00", "80,00,000", "1.234", "NaN", "Infinity", "80 000",
                                  "AED 5", "1" * 13, "1" * 400, "٨٠,", "²", "80\n000", None, 80000, True, ["8"], {"a": 1}])
def test_anything_else_is_not_an_amount(text):
    for kind in ("sales_order", "purchase_order"):
        assert read_amount({"kind": kind, "amount": text}) == (kind, None, "amount")


@pytest.mark.parametrize("text,value", [("12", "12"), ("12%", "12"), (" 12 % ", "12"), ("7.5", "7.5"), ("0", "0"), ("0.00", "0"), ("100", "100"),
                                        ("100.00", "100"), ("99.99", "99.99"), ("١٢٫٥٪", "12.5"), ("٠", "0")])
def test_a_discount_is_a_percent_from_0_to_100(text, value):
    assert read_amount({"kind": "discount", "percent": text}) == ("discount", Decimal(value), None)


@pytest.mark.parametrize("text", ["", "%", "-1", "+5", "100.01", "101", "1000", "012", "12.345", "12,5", "1e1", "NaN", "Infinity", "12%%", "%12", "²",
                                  "1\n2", "AED 5", "1" * 400, None, 12, 12.5, True, ["12"], {"a": 1}])
def test_anything_else_is_not_a_discount(text):
    assert read_amount({"kind": "discount", "percent": text}) == ("discount", None, "percent")


@pytest.mark.parametrize("body", [
    {"kind": "credit_note", "amount": "5"}, {"kind": "", "amount": "5"}, {"kind": None, "amount": "5"}, {"kind": ["discount"], "amount": "5"},
    {"kind": {"a": 1}}, {"kind": 1, "amount": "5"}, {"kind": "Discount", "percent": "5"},                      # a kind we do not know
    {"amount": "5", "role": "owner"}, {"kind": "discount", "percent": "5", "amount": "5"}, {"kind": "discount", "amount": "5"},
    {"kind": "purchase_order", "percent": "5"}, {"amount": "5", "percent": "5"}, {"amount": "5", "plan": {}},  # a key that does not belong
    [], "5", None])
def test_only_the_known_questions_are_read(body):
    asked = read_amount(body)
    assert (asked.value, asked.refused) == (None, "invalid_request")


@pytest.mark.parametrize("body,refused", [({}, "amount"), ({"kind": "sales_order"}, "amount"), ({"kind": "purchase_order"}, "amount"), ({"kind": "discount"}, "percent")])
def test_a_missing_number_is_asked_for(body, refused):
    assert read_amount(body).refused == refused


@pytest.mark.parametrize("amount,needed", [("74999.99", False), ("75000", False), ("75000.01", True), ("80000", True)])
def test_the_owners_limit_decides(amount, needed):
    got = tried(plan(q_sales_order_threshold=75000, q_sales_approver="owner"), amount)
    assert got["limit"] == "75,000" and got["currency"] == "AED"
    # the owner approves; passing it on to the owner again is not a step
    assert got["steps"] == ([{"role": {"en": "Owner", "ar": "المالك"}, "hours": None, "then": None}] if needed else [])


def test_the_usual_rule_passes_to_the_owner_when_nobody_answers():
    got = tried(plan(), "80000.5")
    assert (got["amount"], got["limit"]) == ("80,000.50", "50,000")
    assert [(s["role"]["en"], s["hours"], s["then"]["en"]) for s in got["steps"]] == [("General manager", 48, "Owner")]


def test_steps_come_in_the_plans_order_and_the_plan_is_not_changed():
    bp = plan()
    bp["approvals"][0]["steps"] = [{"order": 2, "approverRole": "owner", "mode": "any_one"},
                                   {"order": 1, "approverRole": "general_manager", "mode": "any_one"}]
    before = copy.deepcopy(bp)
    assert [s["role"]["en"] for s in tried(bp, 60000)["steps"]] == ["General manager", "Owner"]
    assert bp == before


@pytest.mark.parametrize("change", [{"field": "branch"}, {"op": "in"}, {"value": "75000"}, {"value": True}, {"value": None}])
def test_a_rule_the_code_cannot_read_is_never_no_approval(change):
    bp = plan()
    bp["approvals"][0]["conditions"].append({"field": "total_amount", "op": "gt", "value": 1, **change})
    with pytest.raises((KeyError, ValueError)):
        tried(bp, 10)


@pytest.mark.parametrize("kind", ["discount", "purchase_order"])
@pytest.mark.parametrize("change", [{"field": "branch"}, {"op": "in"}, {"value": "75000"}, {"value": True}, {"value": None}])
def test_the_same_holds_for_a_discount_and_a_purchase_order(kind, change):
    bp = plan()
    rule = next(r for r in bp["approvals"] if r["id"] == ("discount_approval" if kind == "discount" else "po_large_approval"))
    rule["conditions"].append({"field": "total_amount", "op": "gt", "value": 1, **change})
    with pytest.raises((KeyError, ValueError)):
        tried(bp, 5, kind)


def test_a_rule_without_an_approver_is_never_no_approval():
    bp = plan()
    bp["approvals"][0]["steps"] = []
    with pytest.raises(ValueError):
        tried(bp, 60000)


@pytest.mark.parametrize("percent,needed", [("0", False), ("8", False), ("10", False), ("10.01", True), ("12", True), ("100", True)])
def test_a_discount_goes_to_the_owner_who_said_so(percent, needed):
    got = tried(plan(q_sales_approver="owner"), percent, "discount")
    assert (got["kind"], got["amount"], got["limit"]) == ("discount", percent, "10")
    assert who(got) == ([("Owner", None, None)] if needed else [])
    assert [r["en"] for r in got["rules"]] == ["Discount approval"]


def test_a_discount_follows_the_owners_own_limit():
    bp = plan(q_discount_threshold=5, q_sales_approver="owner")
    assert who(tried(bp, "5.01", "discount")) == [("Owner", None, None)] and tried(bp, "5", "discount")["steps"] == []
    next(r for r in bp["approvals"] if r["id"] == "discount_approval")["conditions"][0]["value"] = 7.5
    assert (tried(bp, "7.5", "discount")["steps"], tried(bp, "7.5", "discount")["limit"]) == ([], "7.5")
    assert who(tried(bp, "7.51", "discount")) == [("Owner", None, None)]


@pytest.mark.parametrize("amount,needed", [("99999.99", False), ("100000", False), ("100000.01", True), ("120000", True)])
def test_a_large_purchase_order_shows_both_steps_in_order(amount, needed):
    got = tried(plan(), amount, "purchase_order")
    assert (got["kind"], got["limit"], got["currency"]) == ("purchase_order", "100,000", "AED")
    assert who(got) == ([("General manager", None, None), ("Owner", None, None)] if needed else [])
    assert [r["en"] for r in got["rules"]] == ["Large purchase order approval"]


@pytest.mark.parametrize("answers,role", [({}, "General manager"), ({"q_sales_approver": "owner"}, "Owner")])
def test_the_answer_names_the_line_of_the_plan_that_decides(answers, role):
    """Nobody named as approver: the plan holds its usual one, and the answer says which rule that is."""
    got = tried(plan(**answers), 80000)
    assert got["steps"][0]["role"]["en"] == role
    assert got["rules"] == [{"en": "Large sales order approval", "ar": "اعتماد أوامر البيع الكبيرة"}]


@pytest.mark.parametrize("kind,rule", [("sales_order", "large_sales_order_approval"), ("discount", "discount_approval"), ("purchase_order", "po_large_approval")])
def test_a_plan_without_such_a_rule_says_so(kind, rule):
    bp = plan()
    bp["approvals"] = [r for r in bp["approvals"] if r["id"] != rule]
    got = tried(bp, 99, kind)
    assert (got["steps"], got["limit"], got["rules"]) == ([], None, [])


def test_a_rule_on_the_discount_and_the_amount_is_not_guessed():
    bp = plan()
    bp["approvals"][1]["conditions"].append({"field": "total_amount", "op": "gt", "value": 5000})
    assert tried(bp, 8, "discount")["steps"] == []  # the discount alone already settles it
    with pytest.raises(ValueError):
        tried(bp, 12, "discount")


def test_a_rule_without_conditions_applies_to_every_order():
    bp = plan()
    del bp["approvals"][2]["conditions"]
    got = tried(bp, 1, "purchase_order")
    assert (len(got["steps"]), got["limit"], len(got["rules"])) == (2, None, 1)


def test_the_limit_shown_comes_from_a_rule_on_that_number_alone():
    bp = plan(q_sales_order_threshold=50000)
    rule = next(r for r in bp["approvals"] if any(c["field"] == "discount_percent" for c in r["conditions"]))
    rule["conditions"].append({"field": "total_amount", "op": "gt", "value": 1000})
    assert tried(bp, "80,000")["limit"] == "50,000"
