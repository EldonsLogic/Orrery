"""WEB-062: every interview answer changes the draft Blueprint or is reported as held. None is dropped silently."""
import itertools
import json
from pathlib import Path

import pytest
from build_state.canon import content_digest
from instantiate import DEFAULT_TEMPLATE, instantiate
from interview import load_catalog
from interview import apply_answers as module
from interview.apply_answers import apply_answers, usual_settings
from registry import Registry
from validator import ValidationContext, validate

NOW = "2026-12-21T10:00:00Z"
BASE = {"name_ar": "شركة اختبار", "name_en": "Sample Trading", "country": "sa", "vat_registered": True,
        "vat_number": "300000000000003", "branches": 2}
OPTIONAL = ("q_finance_department", "q_quotes", "q_price_lists", "q_stock_transfers", "q_credit_limits",
            "q_reorder_levels")
LIBRARY = Path(__file__).resolve().parents[3] / "blueprint"
PARTS = Registry.from_manifests([json.loads(p.read_text(encoding="utf-8")) for folder in ("fixtures/registry", "library/reports")
                                 for p in sorted((LIBRARY / folder).glob("*.json"))]).as_validation_context_registry()


def base(**over):
    return instantiate(DEFAULT_TEMPLATE, {**BASE, **over}, now=NOW)


def run(answers, **over):
    return apply_answers(base(**over), answers)


def by_id(items, ident):
    return next((x for x in items if x["id"] == ident), None)


def errors(bp):
    """With the component library, as the compiler validates: a part another part needs may not be gone."""
    return validate(bp, ValidationContext(registry=PARTS)).errors


@pytest.mark.parametrize("qid,value", [
    ("q_size_band", "25-49"), ("q_sales_order_threshold", 75000.0), ("q_discount_threshold", 5),
    ("q_po_threshold", 20000), ("q_sales_approver", "owner"), ("q_customer_terms", 45), ("q_supplier_terms", 60),
    ("q_default_unit", "kg"), ("q_prices_include_vat", True), ("q_vat_filing", "quarterly"),
    ("q_hijri_display", False), *((q, False) for q in OPTIONAL if q != "q_price_lists")])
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


LIMITS = {"q_sales_order_threshold": ("large_sales_order_approval", "sales_order_flow", "total_amount"),
          "q_discount_threshold": ("discount_approval", "sales_order_flow", "discount_percent"),
          "q_po_threshold": ("po_large_approval", "purchase_order_flow", "total_amount")}


@pytest.mark.parametrize("qid,value,below", [("q_sales_order_threshold", 1000.5, 1000), ("q_sales_order_threshold", 0.01, 0),
                                             ("q_po_threshold", 99999.99, 99999), ("q_discount_threshold", 7.5, 7), ("q_discount_threshold", 0.5, 0)])
def test_a_limit_with_a_fraction_becomes_the_whole_number_below_and_a_person_adds_the_exact_one(qid, value, below):
    """The digest of a plan refuses a float. The usual limit in its place let orders through that the owner wanted to see."""
    out, (approval, flow, name) = run({qid: value}), LIMITS[qid]
    assert (out.applied, out.held) == ((), (qid,)) and content_digest(out.blueprint) and validate(out.blueprint).ok
    assert [c["value"] for c in by_id(out.blueprint["approvals"], approval)["conditions"] if c["field"] == name] == [below]
    guards = [g for t in by_id(out.blueprint["workflows"], flow)["transitions"] for g in t.get("guards", []) if g["field"] == name]
    assert guards and {g["value"] for g in guards} == {below}
    assert out.blueprint == run({qid: below}).blueprint  # and nothing else in the plan moves


def test_a_limit_with_a_fraction_stays_beside_the_answers_that_follow_it():
    out = run({"q_sales_order_threshold": 1000.5, "q_sales_approver": "owner", "q_customer_terms": 45})
    assert out.held == ("q_sales_order_threshold",) and out.applied == ("q_sales_approver", "q_customer_terms")
    assert out.blueprint == run({"q_sales_order_threshold": 1000, "q_sales_approver": "owner", "q_customer_terms": 45}).blueprint


def test_a_period_with_a_fraction_goes_to_a_person_and_leaves_the_plan_as_it_was():
    out = run({"q_customer_terms": 30.5})
    assert (out.applied, out.held) == ((), ("q_customer_terms",)) and out.blueprint == base()


def test_a_whole_number_that_came_as_a_float_is_in_the_plan_as_a_whole_number():
    bp = run({"q_sales_order_threshold": 75000.0, "q_customer_terms": 45.0}).blueprint
    assert content_digest(bp) and type(by_id(bp["approvals"], "large_sales_order_approval")["conditions"][0]["value"]) is int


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
            waits = ("q_price_lists",) if "q_price_lists" in mix and "q_quotes" not in mix else ()
            assert out.held == waits and errors(out.blueprint) == errors(start) == [], mix


@pytest.mark.parametrize("answers", [{"q_price_lists": False}, {"q_price_lists": False, "q_quotes": True},
                                     {"q_quotes": True, "q_price_lists": False}])
def test_no_price_lists_waits_for_a_person_while_quotes_need_them(answers):
    out = run(answers)
    assert out.held == ("q_price_lists",) and out.blueprint == base()   # quotes stay, and nothing is dropped unseen
    assert out.applied == tuple(q for q in answers if q == "q_quotes")


def test_no_quotes_and_no_price_lists_go_together_in_either_order():
    one, other = run({"q_quotes": False, "q_price_lists": False}), run({"q_price_lists": False, "q_quotes": False})
    assert one.blueprint == other.blueprint and one.held == other.held == () and errors(one.blueprint) == []
    assert '"price_list"' not in json.dumps(one.blueprint) and '"sales.price_list"' not in json.dumps(one.blueprint)
    assert one.applied == ("q_quotes", "q_price_lists") and other.applied == ("q_price_lists", "q_quotes")   # as they were given


def closed_answers():
    """Every answer to a yes/no question or a choice that this module takes."""
    return [(q.id, v) for q in load_catalog().questions if q.fills_by == "interview" and q.type in ("boolean", "choice")
            for v in (q.option_values() or [True, False])]


@pytest.mark.parametrize("country", ["sa", "ae", "eg", "qa"])
def test_every_closed_answer_gives_a_plan_the_library_accepts(country):
    company = {**BASE, "country": country, "vat_registered": country != "qa"}
    if country != "sa":
        company.pop("vat_number")
    start = instantiate(DEFAULT_TEMPLATE, company, now=NOW)
    for qid, value in closed_answers():
        assert errors(apply_answers(start, {qid: value}).blueprint) == [], (qid, value)


def test_the_order_of_two_answers_makes_no_difference():
    start = base()
    changing = [a for a in closed_answers() if apply_answers(start, dict([a])).blueprint != start or a == ("q_price_lists", False)]
    assert len(changing) > 15
    for a, b in ((a, b) for a, b in itertools.combinations(changing, 2) if a[0] != b[0]):
        one, other = apply_answers(start, dict([a, b])), apply_answers(start, dict([b, a]))
        assert one.blueprint == other.blueprint and set(one.held) == set(other.held), (a, b)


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


def test_an_answer_that_is_held_halfway_leaves_nothing_behind(monkeypatch):
    def halfway(bp, value):
        bp["entities"].clear()
        bp["meta"]["changed"] = value
        raise module._Held("halfway")
    monkeypatch.setitem(module.SET, "q_po_threshold", halfway)
    start = base()
    out = apply_answers(start, {"q_po_threshold": 1, "q_quotes": True})
    assert out.held == ("q_po_threshold",) and out.blueprint == start == base()


def test_the_copy_for_one_answer_is_the_same_plan_and_shares_nothing_with_it():
    start = base()
    own = module._own(start)
    assert own == start and json.dumps(own) == json.dumps(start) and content_digest(own) == content_digest(start)  # the order of the keys too

    def parts(x):
        yield id(x)
        for y in x.values() if type(x) is dict else x:
            if type(y) in (dict, list):
                yield from parts(y)
    assert not set(parts(own)) & set(parts(start))


def test_an_unknown_question_is_held_not_ignored():
    assert run({"q_new": "x"}).held == ("q_new",)


def test_the_usual_settings_change_only_the_reorder_levels_of_the_template():
    """The template has reorder levels and the interview's usual setting is No; every other usual setting is the template's."""
    usual = usual_settings(load_catalog())
    assert usual["q_reorder_levels"] is False and usual["q_customer_terms"] == 30
    assert not {"q_roles", "q_warehouses", "q_branch_manager_scope", "q_vat_filing", "q_hijri_display"} & set(usual)
    out = run(usual)
    assert out.held == () and out.blueprint == run({"q_reorder_levels": False}).blueprint != base()
