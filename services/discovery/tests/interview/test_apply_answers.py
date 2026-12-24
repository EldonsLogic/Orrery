"""WEB-062: every interview answer changes the draft Blueprint or is reported as held. None is dropped silently."""
import itertools
import json

import pytest
from instantiate import DEFAULT_TEMPLATE, instantiate
from interview import load_catalog
from interview.apply_answers import apply_answers, usual_settings
from validator import ValidationContext, validate

NOW = "2026-12-21T10:00:00Z"
BASE = {"name_ar": "شركة اختبار", "name_en": "Sample Trading", "country": "sa", "vat_registered": True,
        "vat_number": "300000000000003", "branches": 2}
OPTIONAL = ("q_finance_department", "q_quotes", "q_price_lists", "q_stock_transfers", "q_credit_limits",
            "q_reorder_levels")


def base(**over):
    return instantiate(DEFAULT_TEMPLATE, {**BASE, **over}, now=NOW)


def run(answers, **over):
    return apply_answers(base(**over), answers)


def by_id(items, ident):
    return next((x for x in items if x["id"] == ident), None)


def errors(bp):
    return validate(bp, ValidationContext()).errors


@pytest.mark.parametrize("qid,value", [
    ("q_size_band", "25-49"), ("q_sales_order_threshold", 75000.0), ("q_discount_threshold", 5),
    ("q_po_threshold", 20000), ("q_sales_approver", "owner"), ("q_customer_terms", 45), ("q_supplier_terms", 60),
    ("q_default_unit", "kg"), ("q_prices_include_vat", True), ("q_vat_filing", "quarterly"),
    ("q_hijri_display", False), *((q, False) for q in OPTIONAL)])
def test_one_answer_changes_the_draft_and_keeps_it_valid(qid, value):
    out = run({qid: value})
    assert out.applied == (qid,) and out.held == ()
    assert out.blueprint != base()
    assert errors(out.blueprint) == errors(base())


def test_every_interview_question_is_applied_or_held():
    other = {"text": "Jeddah only", "boolean": False}
    answers = {}
    for q in load_catalog().questions:
        if q.fills_by == "interview":
            answers[q.id] = other.get(q.type) if q.type in other else (7 if not q.options else q.option_values()[-1])
    out = run(answers)
    assert set(out.applied) | set(out.held) == set(answers)
    assert not set(out.applied) & set(out.held)


def test_a_limit_moves_the_approval_and_every_workflow_guard_together():
    bp = run({"q_sales_order_threshold": 75000.0, "q_discount_threshold": 5}).blueprint
    assert by_id(bp["approvals"], "large_sales_order_approval")["conditions"][0]["value"] == 75000
    assert by_id(bp["approvals"], "discount_approval")["conditions"][0]["value"] == 5
    guards = [g for t in by_id(bp["workflows"], "sales_order_flow")["transitions"] for g in t.get("guards", [])]
    assert {g["value"] for g in guards if g["field"] == "total_amount"} == {75000}
    assert {g["value"] for g in guards if g["field"] == "discount_percent"} == {5}
    assert "75000.0" not in json.dumps(bp)


def test_when_only_the_owner_approves_no_other_role_can_approve():
    bp = run({"q_sales_approver": "owner"}).blueprint
    for ident in ("large_sales_order_approval", "discount_approval"):
        assert by_id(bp["approvals"], ident)["steps"][0]["approverRole"] == "owner"
    flow = by_id(bp["workflows"], "sales_order_flow")
    for ident in ("approve_large", "approve_discount"):
        assert by_id(flow["transitions"], ident)["allowedRoles"] == ["owner"]
        assert ident not in by_id(bp["roles"], "general_manager")["homeView"]["quickActions"]


def test_no_quotes_removes_the_document_its_component_and_every_reference():
    bp = run({"q_quotes": False}).blueprint
    text = json.dumps(bp)
    assert '"sales_quote"' not in text and '"sales_quote_line"' not in text and '"sales.quote"' not in text


@pytest.mark.parametrize("country", ["sa", "ae", "eg", "qa"])
def test_any_mix_of_unused_parts_stays_valid(country):
    vat = country == "sa"
    over = {"country": country, "vat_registered": vat}
    answers = {**BASE, **over}
    if not vat:
        answers.pop("vat_number")
    start = instantiate(DEFAULT_TEMPLATE, answers, now=NOW)
    for size in range(1, len(OPTIONAL) + 1):
        for mix in itertools.combinations(OPTIONAL, size):
            out = apply_answers(start, dict.fromkeys(mix, False))
            assert out.held == () and errors(out.blueprint) == errors(start), mix


@pytest.mark.parametrize("qid,value", [
    ("q_credit_notes", False), ("q_delivery_notes", False), ("q_purchase_orders", False), ("q_goods_receipts", False),
    ("q_stock_tracking", False), ("q_einvoice_environment", "production"), ("q_sales_approver", "accountant"),
    ("q_customer_terms", 365), ("q_warehouses", "Jeddah"), ("q_roles", "owner, accountant"), ("q_branch_manager_scope", "Jeddah")])
def test_answers_that_need_a_person_are_held_and_change_nothing(qid, value):
    out = run({qid: value})
    assert out.held == (qid,) and out.applied == () and out.blueprint == base()


def test_vat_answers_are_held_when_the_company_is_not_registered():
    start = instantiate(DEFAULT_TEMPLATE, {k: v for k, v in BASE.items() if not k.startswith("vat")}, now=NOW)
    out = apply_answers(start, {"q_vat_filing": "monthly", "q_prices_include_vat": True})
    assert out.held == ("q_vat_filing", "q_prices_include_vat") and out.blueprint == start


def test_yes_keeps_the_template_part_and_the_input_is_not_modified():
    start = base()
    before = json.dumps(start)
    out = apply_answers(start, {"q_quotes": True, "q_credit_notes": True, "q_einvoice_environment": "sandbox"})
    assert out.blueprint == start and out.held == ()
    apply_answers(start, {"q_quotes": False, "q_po_threshold": 1})
    assert json.dumps(start) == before


def test_an_unknown_question_is_held_not_ignored():
    assert run({"q_new": "x"}).held == ("q_new",)


def test_the_usual_settings_change_only_the_reorder_levels_of_the_template():
    """The template has reorder levels and the interview's usual setting is No; every other usual setting is the template's."""
    usual = usual_settings(load_catalog())
    assert usual["q_reorder_levels"] is False and usual["q_customer_terms"] == 30
    assert not {"q_roles", "q_warehouses", "q_branch_manager_scope", "q_vat_filing", "q_hijri_display"} & set(usual)
    out = run(usual)
    assert out.held == () and out.blueprint == run({"q_reorder_levels": False}).blueprint != base()
