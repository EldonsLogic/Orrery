"""WEB-062: "Try your plan" is worked out by code from the plan's own approval rules."""
from __future__ import annotations

import copy
import json
from decimal import Decimal

import pytest

from services.studio import apphost  # first: it puts the interview packages on the path
from services.studio.try_plan import read_amount, try_order
from build_state.canon import content_digest
from interview.apply_answers import apply_answers
from validator.validate import validate

COUNTRY = {"SAR": "sa", "AED": "ae", "EGP": "eg", "QAR": "qa"}


def base(currency="AED"):
    return apphost.instantiate(apphost.TEMPLATE, {"name_en": "Al Noor Trading", "name_ar": "النور للتجارة", "country": COUNTRY[currency],
                                                  "branches": 2, "currency": currency}, now="2026-12-23T00:00:00Z")


BASE = base()


def plan(**answers):
    done = apply_answers(BASE, answers)
    assert not done.held
    return done.blueprint


def rule(bp, ident):
    return next(r for r in bp["approvals"] if r["id"] == ident)


def with_a_typed_limit(currency, amount, ident="large_sales_order_approval", named=None):
    """A plan whose limit is an amount with a fraction, in the one form the contract has for it (ADR-0084)."""
    bp = base(currency)
    rule(bp, ident)["conditions"] = [{"field": "total_amount", "op": "gt", "money": {"amount": amount, "currency": named or currency}}]
    return bp


def tried(bp, amount, kind="sales_order"):
    asked = read_amount({"kind": kind, "percent" if kind == "discount" else "amount": str(amount)})
    assert asked.refused is None
    return try_order(bp, asked)


def who(got):
    return [(s["role"]["en"], s["hours"], s["then"] and s["then"]["en"]) for s in got["steps"]]


@pytest.mark.parametrize("text,value", [
    ("80000", "80000"), (" 80,000 ", "80000"), ("80000.5", "80000.5"), ("٨٠٬٠٠٠", "80000"), ("٧٥٠٠٠٫٠١", "75000.01"),
    ("999,999,999,999", "999999999999"), ("۸۰٬۰۰۰", "80000"), ("۷۵۰۰۰٫۰۱", "75000.01"), ("٨٠،٠٠٠", "80000")])
def test_an_amount_is_read_as_typed(text, value):
    assert read_amount({"amount": text}) == ("sales_order", Decimal(value), None)  # only an amount: a sales order
    assert read_amount({"kind": "purchase_order", "amount": text}) == ("purchase_order", Decimal(value), None)


@pytest.mark.parametrize("text", ["", "0", "0.00", "-5", "+5", "1e9", "8,00", "80,00,000", "1.234", "1,000.500", "٨،٥", "NaN", "Infinity", "80 000",
                                  "AED 5", "1" * 13, "1" * 400, "80000" + " " * 20, "٨٠,", "²", "80\n000", None, 80000, True, ["8"], {"a": 1}])
def test_anything_else_is_not_an_amount(text):
    for kind in ("sales_order", "purchase_order"):
        assert read_amount({"kind": kind, "amount": text}) == (kind, None, "amount")


@pytest.mark.parametrize("text,value", [("12", "12"), ("12%", "12"), (" 12 % ", "12"), ("7.5", "7.5"), ("0", "0"), ("0.00", "0"), ("100", "100"),
                                        ("100.00", "100"), ("99.99", "99.99"), ("١٢٫٥٪", "12.5"), ("٠", "0"), ("۱۲٫۵٪", "12.5")])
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


def test_a_step_without_a_time_limit_passes_to_nobody():
    bp = plan()
    del rule(bp, "large_sales_order_approval")["steps"][0]["timeoutHours"]
    assert [(s["hours"], s["then"]) for s in tried(bp, 80000)["steps"]] == [(None, None)]


def test_steps_come_in_the_plans_order_and_the_plan_is_not_changed():
    bp = plan()
    bp["approvals"][0]["steps"] = [{"order": 2, "approverRole": "owner", "mode": "any_one"},
                                   {"order": 1, "approverRole": "general_manager", "mode": "any_one"}]
    before = copy.deepcopy(bp)
    assert [s["role"]["en"] for s in tried(bp, 60000)["steps"]] == ["General manager", "Owner"]
    assert bp == before


@pytest.mark.parametrize("currency", COUNTRY)
@pytest.mark.parametrize("kind,ident", [("sales_order", "large_sales_order_approval"), ("purchase_order", "po_large_approval")])
@pytest.mark.parametrize("amount,needed", [("1000.49", False), ("1000.50", False), ("1000.51", True), ("1,000.5", False), ("1000", False), ("1001", True)])
def test_a_limit_with_a_fraction_is_compared_to_the_last_digit(currency, kind, ident, amount, needed):
    bp = with_a_typed_limit(currency, "1000.50", ident)
    assert validate(bp).errors == validate(base(currency)).errors and content_digest(bp)  # a plan that can be approved
    got = tried(bp, amount, kind)
    assert (got["limit"], got["currency"], bool(got["steps"])) == ("1,000.50", currency, needed)
    assert "1000.5" not in json.dumps(bp).replace('"1000.50"', "")  # text only: the plan holds no float


@pytest.mark.parametrize("op,under,at,over", [("gt", False, False, True), ("gte", False, True, True), ("lt", True, False, False),
                                              ("lte", True, True, False), ("eq", False, True, False), ("neq", True, False, True)])
def test_every_comparison_of_the_contract_holds_at_just_under_and_just_above(op, under, at, over):
    bp = with_a_typed_limit("EGP", "1000.50")
    rule(bp, "large_sales_order_approval")["conditions"][0]["op"] = op
    assert [bool(tried(bp, amount)["steps"]) for amount in ("1000.49", "1000.50", "1000.51")] == [under, at, over]
    assert tried(bp, "5")["limit"] == ("1,000.50" if op == "gt" else None)  # only "more than" is a limit in the page's words


@pytest.mark.parametrize("amount,needed", [("999999999999.98", False), ("999999999999.99", True)])
def test_the_largest_amounts_keep_every_digit(amount, needed):
    """As floats, the limit and the second amount are one number, and the order would need no approval."""
    assert float("999999999999.989999") == float("999999999999.99")
    got = tried(with_a_typed_limit("SAR", "999999999999.989999"), amount)
    assert (got["limit"], bool(got["steps"])) == ("999,999,999,999.989999", needed)


@pytest.mark.parametrize("money", [
    {"amount": "1000.50", "currency": "SAR"}, {"amount": "-1000.50", "currency": "AED"}, {"amount": "1e3", "currency": "AED"},
    {"amount": 1000.5, "currency": "AED"}, {"amount": "NaN", "currency": "AED"}, {"currency": "AED"}, {"amount": "1000.50"}])
def test_a_typed_limit_that_cannot_be_compared_is_never_no_approval(money):
    bp = plan()
    rule(bp, "large_sales_order_approval")["conditions"] = [{"field": "total_amount", "op": "gt", "money": money}]
    with pytest.raises((KeyError, TypeError, ValueError)):
        tried(bp, 10)


@pytest.mark.parametrize("condition", [{"field": "total_amount", "op": "gt", "value": 1, "money": {"amount": "5000.50", "currency": "AED"}},
                                       {"field": "discount_percent", "op": "gt", "money": {"amount": "5", "currency": "AED"}}])
def test_two_limits_in_one_condition_or_money_for_a_percent_are_refused(condition):
    bp = plan()
    rule(bp, "large_sales_order_approval")["conditions"] = [condition]
    with pytest.raises(ValueError):
        tried(bp, 10)


def test_a_typed_limit_without_the_companys_currency_is_refused():
    bp = with_a_typed_limit("AED", "1000.50")
    del bp["company"]["locale"]["currency"]
    with pytest.raises(ValueError):
        tried(bp, 10)


@pytest.mark.parametrize("change", [{"field": "branch"}, {"op": "in"}, {"value": "75000"}, {"value": True}, {"value": None}, {"value": 0.5}])
def test_a_rule_the_code_cannot_read_is_never_no_approval(change):
    bp = plan()
    bp["approvals"][0]["conditions"].append({"field": "total_amount", "op": "gt", "value": 1, **change})
    with pytest.raises((KeyError, ValueError)):
        tried(bp, 10)


@pytest.mark.parametrize("kind", ["discount", "purchase_order"])
@pytest.mark.parametrize("change", [{"field": "branch"}, {"op": "in"}, {"value": "75000"}, {"value": True}, {"value": None}, {"value": 0.5}])
def test_the_same_holds_for_a_discount_and_a_purchase_order(kind, change):
    bp = plan()
    decides = rule(bp, "discount_approval" if kind == "discount" else "po_large_approval")
    decides["conditions"].append({"field": "total_amount", "op": "gt", "value": 1, **change})
    with pytest.raises((KeyError, ValueError)):
        tried(bp, 5, kind)


@pytest.mark.parametrize("op,value", [("gt", 10), ("lt", 10), ("gte", 0), ("neq", 5)])
def test_a_purchase_order_rule_on_a_discount_is_never_no_approval(op, value):
    """Nobody asked for the discount of the purchase order: a rule on it alone cannot be answered."""
    bp = plan()
    rule(bp, "po_large_approval")["conditions"] = [{"field": "discount_percent", "op": op, "value": value}]
    for amount in ("1", "50000", "999999"):
        with pytest.raises(ValueError):
            tried(bp, amount, "purchase_order")
    assert tried(bp, "1", "sales_order")["steps"] == [] and tried(bp, "1", "discount")["steps"] == []  # their own rules are still read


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
    assert tried(bp, "4.99", "discount")["steps"] == [] and tried(bp, "5", "discount")["limit"] == "5"


@pytest.mark.parametrize("kind", ["sales_order", "purchase_order"])
def test_two_roles_with_one_name_are_told_apart(kind):
    """The name alone would not say who decides; a name that only one role has comes without its id."""
    bp = plan()
    assert all(set(s["role"]) == {"en", "ar"} for s in tried(bp, 200000, kind)["steps"])
    next(r for r in bp["roles"] if r["id"] == "owner")["labels"]["en"] = "General manager"
    steps = tried(bp, 200000, kind)["steps"]
    assert steps[0]["role"]["id"] == "general_manager"
    other = steps[0]["then"] if kind == "sales_order" else steps[1]["role"]
    assert other == {"en": "General manager", "ar": "المالك", "id": "owner"}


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


@pytest.mark.parametrize("kind,ident", [("sales_order", "large_sales_order_approval"), ("discount", "discount_approval"), ("purchase_order", "po_large_approval")])
def test_a_plan_without_such_a_rule_says_so(kind, ident):
    bp = plan()
    bp["approvals"] = [r for r in bp["approvals"] if r["id"] != ident]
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
    rule(bp, "discount_approval")["conditions"].append({"field": "total_amount", "op": "gt", "value": 1000})
    assert tried(bp, "80,000")["limit"] is None and tried(plan(q_sales_order_threshold=50000), "80,000")["limit"] == "50,000"


@pytest.mark.parametrize("condition", [{"field": "total_amount", "op": "gte", "value": 1000}, {"field": "total_amount", "op": "lt", "value": 9000},
                                       {"field": "discount_percent", "op": "lt", "value": 5}])
def test_no_limit_is_named_beside_a_second_rule_of_another_shape(condition):
    """An order of 2,000 waited for an approval beside "your plan asks for approval above 50,000"."""
    bp = plan(q_sales_order_threshold=50000)
    bp["approvals"].append({**copy.deepcopy(rule(bp, "large_sales_order_approval")), "id": "second", "conditions": [condition]})
    got = tried(bp, 2000)
    assert (len(got["steps"]), got["limit"]) == (1, None)


def test_the_smallest_limit_is_shown_and_none_that_is_not_the_whole_truth():
    bp = plan(q_sales_order_threshold=50000)
    first = rule(bp, "large_sales_order_approval")
    bp["approvals"].append({**copy.deepcopy(first), "id": "second", "conditions": [{"field": "total_amount", "op": "gt", "value": 20000}]})
    assert (tried(bp, 30000)["limit"], len(tried(bp, 30000)["steps"])) == ("20,000", 1)
    bp["approvals"][-1]["conditions"].append({"field": "total_amount", "op": "gt", "value": 60000})  # both have to hold
    assert (tried(bp, 30000)["limit"], tried(bp, 30000)["steps"]) == (None, [])
    del bp["approvals"][-1]["conditions"]  # every order needs this one
    assert (tried(bp, 1)["limit"], len(tried(bp, 1)["steps"])) == (None, 1)


def test_a_rule_on_another_action_does_not_answer():
    bp = plan()
    rule(bp, "large_sales_order_approval")["appliesTo"]["action"] = "cancel"
    got = tried(bp, 80000)
    assert (got["steps"], got["limit"], got["rules"]) == ([], None, [])
