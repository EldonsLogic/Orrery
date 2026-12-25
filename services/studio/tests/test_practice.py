"""QA-009: the practice build and the test month an approved plan drives. Every expected figure is worked out by hand."""
from __future__ import annotations

import copy
import json
import re
import shutil
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from decimal import ROUND_DOWN, Decimal

import pytest

from studio_testlib import REPO

for _sub in ("services/discovery", "services/discovery/templates"):
    if str(REPO / _sub) not in sys.path:
        sys.path.append(str(REPO / _sub))

from services.datasets.plan_month import sample_month  # noqa: E402
from services.studio import practice  # noqa: E402
from services.studio.practice import PracticeError, build, month as month_mod  # noqa: E402
from services.studio.practice.records import company_records  # noqa: E402
from services.studio.sample_parts import sample_parts  # noqa: E402
from services.studio.server import ENGINE_NAME  # noqa: E402
from simulator import simulated_port  # noqa: E402
from build_state.canon import content_digest, plain  # noqa: E402
from build_state.errors import BuildStateError  # noqa: E402
from build_state.machine import BuildStateMachine  # noqa: E402
from instantiate import instantiate  # noqa: E402
from interview.apply_answers import apply_answers  # noqa: E402

TEMPLATE = REPO / "services/discovery/templates/trading-distribution/blueprint.template.json"
HELD = ["SO-1", "INV-1", "BILL-1", "INV-2", "BILL-2", "PAY-1"]   # in the order of the month


def plan(limit="75000", country="ae", currency="AED", branches=1, no=(), **answers):
    """`no`: the questions the owner answered with no."""
    company = {"name_en": "Al Noor Trading", "name_ar": "النور للتجارة", "country": country, "currency": currency,
               "branches": branches, **answers}
    if country == "sa" and answers.get("vat_registered"):   # the validator asks a registered Saudi company for its number
        company["vat_number"] = "300000000000003"
    done = apply_answers(instantiate(TEMPLATE, company, now="2026-12-24T00:00:00Z"),
                         {"q_sales_order_threshold": limit, "q_sales_approver": "owner", **dict.fromkeys(no, False)})
    assert not done.held
    return done.blueprint


def digest_of(bp):
    """What the calling server holds for the plan the owner approved. A plan that has none is refused before it is compared."""
    try:
        return content_digest(plain(bp))
    except BuildStateError:
        return "unreadable"


def practise(bp, month):
    return practice.practise(bp, month, approved_digest=digest_of(bp))


def release(bp, month, ids):
    return practice.release(bp, month, ids, approved_digest=digest_of(bp))


def line(item, quantity, unit_price):
    return {"item": item, "quantity": quantity, "unit_price": unit_price}


def small_month(currency="AED", tax=("ZERO", "0")):
    """Two invoices, two supplier bills, one part payment and two orders, in the shape of datasets.plan_month."""
    def party(i, en, ar):
        return {"id": i, "name": {"en": en, "ar": ar}}
    return {"period": ["2026-10-01", "2026-10-31"], "currency": currency, "tax": {"code": tax[0], "rate": tax[1]},
            "customers": [party("CUST-1", "Paper Kite Stores", "متاجر الطائرة الورقية"), party("CUST-2", "Quiet Lantern Market", "سوق الفانوس الهادئ")],
            "suppliers": [party("SUP-1", "Three Lanterns Supply", "توريدات الفوانيس الثلاثة")],
            "items": [party("ITEM-1", "Rice 5 kg", "أرز ٥ كجم"), party("ITEM-2", "Tea box", "علبة شاي")],
            "documents": {
                "sales_order": [
                    {"id": "SO-1", "date": "2026-10-03", "party": "CUST-1", "lines": [line("ITEM-1", "640", "125.00")]},
                    {"id": "SO-2", "date": "2026-10-04", "party": "CUST-2", "lines": [line("ITEM-1", "560", "125.00")]}],
                "sales_invoice": [
                    {"id": "INV-1", "date": "2026-10-05", "due_date": "2026-11-04", "party": "CUST-1",
                     "lines": [line("ITEM-1", "10", "120.00")]},
                    {"id": "INV-2", "date": "2026-10-12", "due_date": "2026-11-11", "party": "CUST-2",
                     "lines": [line("ITEM-1", "3", "250.50"), line("ITEM-2", "2", "99.95")]}],
                "purchase_invoice": [
                    {"id": "BILL-1", "date": "2026-10-08", "party": "SUP-1", "lines": [line("ITEM-1", "100", "40.00")]},
                    {"id": "BILL-2", "date": "2026-10-20", "party": "SUP-1", "lines": [line("ITEM-2", "20", "80.25")]}],
                "payment": [
                    {"id": "PAY-1", "date": "2026-10-20", "party": "CUST-1", "against": "INV-1", "amount": "500.00"}]}}


def rows(result):
    return {r["metric"]: (r["expected"], r["actual"], r["status"]) for r in result["month"]["rows"]}


@pytest.fixture(scope="module")
def done():
    return practise(plan(), small_month())


# ---- the build
def test_the_plan_becomes_84_steps_and_every_check_passes(done):
    b = done["build"]
    assert b["stepCount"] == 84 and b["checks"] == {"total": 108, "passed": 108}
    assert sum(s["count"] for s in b["steps"]) == 84
    counts = {s["kind"]: s["count"] for s in b["steps"]}
    assert counts["entity.add"] + counts["entity.lines"] == len(plan()["entities"]) == 24
    assert b["tools"] == {"total": 91, "readOnly": 31, "needPerson": 15}
    assert all(s["label"]["en"] and s["label"]["ar"] and s["label"] != build.OTHER_STEPS for s in b["steps"])


@pytest.mark.parametrize("given", [{}, {"branches": 2}, {"branches": 2, "country": "sa", "currency": "SAR", "vat_registered": True, "vat_number": "300000000000003"}],
                         ids=["one branch", "two branches", "Saudi Arabia with VAT"])
def test_every_number_of_the_build_is_the_length_of_a_list_a_visitor_can_open(given):
    bp = plan(**given)
    steps = {s["kind"]: s for s in practise(bp, sample_month(bp))["build"]["steps"]}
    for s in steps.values():
        names = s["names"]["en"]
        assert s["count"] == len(names) == len(set(names)) == len(s["names"]["ar"]) and all(names + s["names"]["ar"]), s["kind"]
        assert not [n for n in names if "fixture" in n or n == "Other settings"], s["kind"]
    of = {kind: [x["labels"]["en"] for x in bp["locations"] if x["kind"] == kind] for kind in ("branch", "warehouse", "department")}
    assert {k: sorted(steps[f"location.{k}"]["names"]["en"]) for k in of} == {k: sorted(v) for k, v in of.items()}
    records = company_records(bp, sample_month(bp), approved_digest=digest_of(bp))
    kinds = {(e.get("pluralLabels") or e["labels"])["en"] for e in records["entities"] if e["kind"] != "child"}
    assert set(steps["entity.add"]["names"]["en"]) == kinds and len(kinds) == len(records["rows"]) == 14   # the lists of Records
    assert steps["location.branch"]["count"] == given.get("branches", 1) == steps["location.warehouse"]["count"]


SAUDI = {"country": "sa", "currency": "SAR", "vat_registered": True}
SAMPLES, OURS = (REPO / "services/blueprint" / part for part in ("fixtures/registry", "library/reports"))   # where the manifest of a part stands


def switched_on(bp) -> tuple:
    """(id of a part -> its two names, the ids marked as samples) of the row "Parts switched on"."""
    steps = practise(bp, sample_month(bp))["build"]["steps"]
    row = next(s for s in steps if s["kind"] == "component.enable")
    assert [s["kind"] for s in steps if "samples" in s] == ["component.enable"]
    session = build.PracticeSession(copy.deepcopy(bp))
    assert session.apply({})["ok"]
    ids = [s["subject"]["id"] for s in session.last_applied["steps"] if s["kind"] == "component.enable"]
    assert len(set(row["samples"])) == len(row["samples"]) and set(row["samples"]) <= set(range(row["count"]))
    return dict(zip(ids, zip(row["names"]["en"], row["names"]["ar"]), strict=True)), {ids[i] for i in row["samples"]}


@pytest.mark.parametrize("given", [{}, SAUDI], ids=["Emirates", "Saudi Arabia with VAT"])
def test_every_part_that_is_only_a_sample_is_marked_and_no_other(given):
    names, marked = switched_on(plan(**given))
    assert marked == set(sample_parts(plan(**given)))   # the approval page marks the same parts
    assert marked == {part for part in names if (SAMPLES / f"{part}.json").exists()}
    assert set(names) - marked == {part for part in names if (OURS / f"{part}.json").exists()}
    assert "core.customer" in marked and "reports.sales_overview" in set(names) - marked   # both kinds are there, one of them under the plan's own name
    if given:
        assert names["compliance.zatca_sa"] == ("E-invoicing - ZATCA", "الفوترة الإلكترونية - هيئة الزكاة") and "compliance.zatca_sa" in marked
    assert not re.search(r"fixture|\(", " ".join(en + ar for en, ar in names.values()), re.I)   # the page writes the mark, in the reader's language


def test_the_mark_of_a_sample_part_comes_from_its_place_in_the_library_and_not_from_its_name(monkeypatch, tmp_path):
    def named(folder, part, name):
        at = tmp_path / folder.name
        shutil.copytree(folder, at)
        file = at / f"{part}.json"
        file.write_text(json.dumps({**json.loads(file.read_text(encoding="utf-8")), "name": name}), encoding="utf-8")
        return at
    bare = {"en": "E-invoicing", "ar": "الفوترة الإلكترونية"}
    ours = {"en": "Sales overview (by month)", "ar": "نظرة على المبيعات (حسب الشهر)"}
    monkeypatch.setattr(build.P, "REGISTRY_DIR", named(SAMPLES, "compliance.zatca_sa", bare))
    monkeypatch.setattr(build, "REPORT_PARTS", named(OURS, "reports.sales_overview", ours))
    names, marked = switched_on(plan(**SAUDI))
    assert names["compliance.zatca_sa"] == tuple(bare.values()) and "compliance.zatca_sa" in marked
    assert names["reports.sales_overview"] == tuple(ours.values()) and "reports.sales_overview" not in marked


def test_the_sample_company_with_two_branches_has_two_more_steps():
    b = practise(plan(branches=2), small_month())["build"]   # one more branch, one more warehouse
    assert b["stepCount"] == 86 and b["checks"] == {"total": 110, "passed": 110}


def test_the_field_the_stand_in_cannot_hold_is_named(done):
    assert len(done["build"]["leftOut"]) == 1
    assert "Supplier invoice" in done["build"]["leftOut"][0]["en"] and "Invoice scan" in done["build"]["leftOut"][0]["en"]
    assert "صورة الفاتورة" in done["build"]["leftOut"][0]["ar"]


def test_the_mapping_is_the_one_the_rehearsal_uses():
    fixture = REPO / "evals/tests/fixtures/engine-mapping-interview-template.json"
    assert json.loads(build.MAPPING.read_text(encoding="utf-8")) == json.loads(fixture.read_text(encoding="utf-8"))


NO = ("q_quotes", "q_credit_limits", "q_reorder_levels", "q_stock_transfers", "q_finance_department")


@pytest.mark.parametrize("no", [*((q,) for q in NO), ("q_quotes", "q_price_lists"), ("q_price_lists", "q_quotes"), (*NO, "q_price_lists")],
                         ids=lambda no: "+".join(q[2:] for q in no))
def test_a_part_the_owner_does_not_use_never_stops_the_build(no, done):
    bp = plan(no=no)
    first = practise(bp, small_month())
    c = first["build"]["checks"]
    assert c["total"] == c["passed"] > 0 and first["build"]["stepCount"] <= done["build"]["stepCount"]
    out = release(bp, small_month(), [h["id"] for h in first["held"]])
    assert {r["status"] for r in out["month"]["rows"]} == {"match"} and out["month"]["verdict"] == "pass" and out["held"] == []


def test_the_mapping_loses_only_the_fields_the_plan_does_not_have():
    kept = {(u["blueprintEntity"], u["blueprintField"]) for u in build.PracticeSession(plan()).mapping["unmapped"]}
    assert kept == {(u["blueprintEntity"], u["blueprintField"]) for u in json.loads(build.MAPPING.read_text(encoding="utf-8"))["unmapped"]}
    less = {(u["blueprintEntity"], u["blueprintField"]) for u in build.PracticeSession(plan(no=("q_quotes", "q_credit_limits", "q_reorder_levels"))).mapping["unmapped"]}
    assert kept - less == {("sales_order", "sales_quote"), ("customer", "credit_limit"), ("item", "reorder_level")} and less < kept


def test_the_digest_is_the_one_the_owner_approved(done):
    assert done["planDigest"] == content_digest(plan())


def edited(bp):
    bp["approvals"][0]["conditions"][0]["value"] = "999999999"
    return bp


@pytest.mark.parametrize("approved", [lambda: content_digest(plan(limit="50000")), lambda: content_digest(plan()), lambda: None, lambda: ""],
                         ids=["another plan", "the plan before it was edited", "none", "empty"])
@pytest.mark.parametrize("call", ["practise", "release"])
def test_a_plan_that_is_not_the_approved_one_is_refused_before_anything_runs(call, approved, monkeypatch):
    monkeypatch.setattr(practice, "make_tools", lambda *a: pytest.fail("ran"))
    bp = edited(plan())
    with pytest.raises(PracticeError) as e:
        if call == "practise":
            practice.practise(bp, small_month(), approved_digest=approved())
        else:
            practice.release(bp, small_month(), [], approved_digest=approved())
    assert (e.value.code, e.value.where) == ("PRACTICE-PLAN", "plan: not the approved one")


def test_the_approved_digest_must_be_given():
    with pytest.raises(TypeError):
        practice.practise(plan(), small_month())
    with pytest.raises(TypeError):
        practice.release(plan(), small_month(), [])


def test_a_build_that_drops_another_number_of_fields_than_it_names_is_refused(monkeypatch):
    real = build.PracticeSession.apply
    monkeypatch.setattr(build.PracticeSession, "apply", lambda self, *a: {**real(self, *a), "droppedFields": 0})
    with pytest.raises(PracticeError) as e:
        practise(plan(), small_month())
    assert (e.value.code, e.value.where) == ("PRACTICE-PLAN", "build: fields left out")


# ---- the month
def test_sales_and_purchases_match_and_every_posting_and_the_large_order_wait(done):
    got = rows(done)
    assert got["sales_net"] == ("2151.40", "2151.40", "match") and got["purchases_net"] == ("5605.00", "5605.00", "match")
    assert got["vat_output"] == ("0.00", "0.00", "match")
    assert got["receivables"] == ("1651.40", None, "blocked_by_approval")
    assert got["payables"] == ("5605.00", None, "blocked_by_approval")
    assert done["month"]["documents"] == 5 and done["month"]["verdict"] == "pass_with_warnings"
    assert done["month"]["warnings"] == [] and done["month"]["verdictLabel"]["en"].endswith("The rest wait for a person.")
    assert [(h["id"], h["kind"], h["party"], h["amount"]) for h in done["held"]] == [
        ("SO-1", "sales_order", "CUST-1", "80000.00"), ("INV-1", "sales_invoice", "CUST-1", "1200.00"), ("BILL-1", "purchase_invoice", "SUP-1", "4000.00"),
        ("INV-2", "sales_invoice", "CUST-2", "951.40"), ("BILL-2", "purchase_invoice", "SUP-1", "1605.00"),
        ("PAY-1", "payment_in", "CUST-1", "500.00")]
    assert done["held"][0]["partyName"] == {"en": "Paper Kite Stores", "ar": "متاجر الطائرة الورقية"} and done["held"][0]["currency"] == "AED"
    assert done["held"][0]["reason"]["en"] == "Large sales order approval" and [a["en"] for a in done["held"][0]["approvers"]] == ["Owner"]


def test_what_the_month_does_not_test_is_said(done):
    said = done["month"]["notTested"]
    assert said[0]["en"].startswith("Orders: checked") and said[1]["en"].startswith("Splitting what is owed by age: each invoice has its own due date") and done["month"]["orders"] == 2


def order(ident, quantity, price="125.00", party="CUST-1", **more):
    return {"id": ident, "date": "2026-10-03", "party": party, "lines": [line("ITEM-1", quantity, price)], **more}


def test_orders_wait_only_above_the_plans_own_limits():
    m = small_month()
    m["documents"]["sales_order"] = [order("AT", "600"), order("OVER", "601"), order("TEN", "1", discount_percent="10"),
                                     order("ELEVEN", "1", discount_percent="11"), order("BOTH", "800", discount_percent="20")]
    m["documents"]["purchase_order"] = [order("PO-AT", "800", party="SUP-1"), order("PO-OVER", "801", party="SUP-1")]
    out = practise(plan(), m)
    held = {h["id"]: h for h in out["held"] if h["kind"].endswith("order")}
    assert list(held) == ["OVER", "ELEVEN", "BOTH", "PO-OVER"] and out["month"]["orders"] == 7
    assert held["ELEVEN"]["amount"] == "111.25" and held["ELEVEN"]["reason"]["en"] == "Discount approval"
    assert held["BOTH"]["amount"] == "80000.00" and held["BOTH"]["reason"]["en"] == "Large sales order approval; Discount approval"
    assert held["BOTH"]["reason"]["ar"] == "اعتماد أوامر البيع الكبيرة؛ اعتماد الخصم"
    assert [a["en"] for a in held["PO-OVER"]["approvers"]] == ["General manager", "Owner"]
    out = release(plan(), m, ["PO-OVER", "OVER"])
    assert [h["id"] for h in out["held"]][:2] == ["ELEVEN", "BOTH"] and out["month"]["rows"][0]["status"] == "blocked_by_approval"
    vat = small_month(tax=("VAT", "0.05"))
    vat["documents"]["sales_order"] = [order("AT", "600")]   # 75,000 and 5% VAT is above the limit
    assert practise(plan(vat_registered=True), vat)["held"][0]["amount"] == "78750.00"


def test_an_order_exactly_on_an_at_or_above_limit_is_held():
    bp, m = plan(), small_month()
    bp["approvals"][0]["conditions"][0]["op"] = "gte"
    m["documents"]["sales_order"] = [order("AT", "600"), order("UNDER", "599")]   # 75,000.00 and 74,875.00
    assert [h["id"] for h in practise(bp, m)["held"] if h["kind"] == "sales_order"] == ["AT"]


def test_a_rule_this_code_cannot_read_holds_the_order():
    bp = plan()
    rule = bp["approvals"][0]
    for conditions in ([{"field": "delivery_date", "op": "is_set"}], [{**rule["conditions"][0], "op": "neq", "value": 2}], []):
        rule["conditions"] = conditions
        assert month_mod._rules_met(bp, "sales_order", 100, "AED", Decimal(0)) == [rule]
    for limit, met in (({"value": {"amount": "0.99", "currency": "AED"}}, True), ({"money": {"amount": "1.00", "currency": "AED"}}, False),
                       ({"money": {"amount": "1.00", "currency": "USD"}}, True), ({"value": "ten"}, True), ({"value": "NaN"}, True), ({"value": "1e999999"}, True), ({"value": True}, True), ({}, True)):
        rule["conditions"] = [{"field": "total_amount", "op": "gt", **limit}]
        assert bool(month_mod._rules_met(bp, "sales_order", 100, "AED", Decimal(0))) is met, limit
    rule["conditions"] = [{"field": "total_amount", "op": "lt", "value": "1.00"}]
    assert month_mod._rules_met(bp, "sales_order", 100, "AED", Decimal(0)) == []


def test_releasing_all_makes_receivables_and_payables_compare():
    out = release(plan(), small_month(), HELD)
    got = rows(out)
    assert got["receivables"] == ("1651.40", "1651.40", "match") and got["payables"] == ("5605.00", "5605.00", "match")
    assert out["held"] == [] and out["released"] == HELD and out["month"]["verdict"] == "pass" and out["month"]["warnings"] == []


def test_a_pass_with_an_order_still_waiting_says_so():
    out = release(plan(), small_month(), HELD[1:])   # every posting, but not the large order
    assert [h["id"] for h in out["held"]] == ["SO-1"] and out["month"]["verdict"] == "pass"
    assert out["month"]["verdictLabel"] == {"en": "Every figure matches. Some items still wait for a person.",
                                            "ar": "كل الأرقام مطابقة. وبعض العناصر ما زالت تنتظر قرار شخص."}
    assert release(plan(), small_month(), HELD)["month"]["verdictLabel"] == {"en": "Passed", "ar": "ناجحة"}


def test_releasing_one_changes_only_that_one(done):
    out = release(plan(), small_month(), ["BILL-1"])
    assert out["held"] == [h for h in done["held"] if h["id"] != "BILL-1"] and out["released"] == ["BILL-1"]
    assert out["month"] == done["month"] and out["planDigest"] == done["planDigest"]   # the other bill still holds payables


def test_releasing_the_two_bills_compares_payables_only():
    got = rows(release(plan(), small_month(), ["BILL-2", "BILL-1"]))
    assert got["payables"] == ("5605.00", "5605.00", "match") and got["receivables"][2] == "blocked_by_approval"


def test_a_payment_is_not_released_before_its_invoice():
    with pytest.raises(PracticeError) as e:
        release(plan(), small_month(), ["PAY-1"])
    assert (e.value.code, e.value.where) == ("PRACTICE-PAYMENT", "approve the invoice before its payment")


@pytest.mark.parametrize("ids", [["INV-1", "PAY-1"], ["PAY-1", "INV-1"], ["INV-1"]])
def test_a_payment_goes_with_its_invoice_and_the_invoice_may_go_alone(ids):
    out = release(plan(), small_month(), ids)
    assert out["released"] == ids and not set(ids) & {h["id"] for h in out["held"]}


@pytest.mark.parametrize("tool", ["sales_invoice.create", "payment.create"])
def test_a_plan_that_makes_a_draft_itself_wait_is_refused(tool, monkeypatch):
    real = practice.make_tools

    def raised(bp):
        tools = copy.deepcopy(real(bp))
        next(t for t in tools["tools"] if t["name"] == tool)["risk_class"] = "R3"
        return tools
    monkeypatch.setattr(practice, "make_tools", raised)
    with pytest.raises(PracticeError) as e:
        practise(plan(), small_month())
    assert (e.value.code, e.value.where) == ("PRACTICE-PLAN", "run: a draft waits for a person")


@pytest.mark.parametrize("how", ["it waits outside the plan", "no role may enter it"])
def test_a_document_the_practice_system_does_not_take_is_refused_not_counted(how, monkeypatch):
    """Such a payment has no draft, so nothing about it could be listed or released, and it would count as entered."""
    if how == "it waits outside the plan":
        real = month_mod.StandIn.execute
        monkeypatch.setattr(month_mod.StandIn, "execute",
                            lambda self, call: {"status": "pending_approval"} if call.tool == "payment.create" else real(self, call))
    else:
        make = practice.make_tools
        monkeypatch.setattr(practice, "make_tools", lambda bp: {**make(bp), "tools": [
            {**t, "requires": {**t["requires"], "roles": []}} if t["name"] == "payment.create" else t for t in make(bp)["tools"]]})
    with pytest.raises(PracticeError) as e:
        practise(plan(), small_month())
    assert (e.value.code, e.value.where) == ("PRACTICE-MONTH", "month: a document was not taken")


def test_releasing_nothing_is_the_same_month(done):
    out = release(plan(), small_month(), [])
    assert (out["month"], out["held"], out["released"]) == (done["month"], done["held"], [])


@pytest.mark.parametrize("ids", [["INV-9"], ["INV-1", "SO-2"], ["INV-1", "INV-1"], [["INV-1"]], [None], "INV-1", None, {"INV-1": 1},
                                 ["INV-1"] * 5000, ["sample:sales_invoice:INV-1"], ["SIM-SALES_INVOICE-00001"]])
def test_an_id_that_is_not_waiting_is_refused(ids):
    with pytest.raises(PracticeError) as e:
        release(plan(), small_month(), ids)
    assert e.value.code == "PRACTICE-RELEASE"


def test_vat_is_rounded_once_for_the_whole_invoice():
    """The product's invoice rule: 60.00 + 47.57 (951.40 x 5%). Rounded line by line it would be 47.58."""
    bp, m = plan(vat_registered=True), small_month(tax=("VAT", "0.05"))
    got = rows(practise(bp, m))
    assert got["vat_output"] == ("107.57", "107.57", "match") and got["vat_input"] == ("280.25", "280.25", "match")
    got = rows(release(bp, m, ["INV-1", "INV-2", "PAY-1", "BILL-1", "BILL-2"]))
    assert got["receivables"] == ("1758.97", "1758.97", "match") and got["payables"] == ("5885.25", "5885.25", "match")


def test_an_invoice_paid_in_full_with_its_vat_is_no_overpayment():
    m = small_month(tax=("VAT", "0.05"))
    m["documents"]["payment"][0].update(against="INV-2", party="CUST-2", amount="998.97")   # 951.40 + 47.57
    out = release(plan(vat_registered=True), m, HELD)
    assert rows(out)["receivables"] == ("1260.00", "1260.00", "match") and out["month"]["warnings"] == [] and out["month"]["verdict"] == "pass"
    m["documents"]["payment"][0]["amount"] = "998.98"
    out = practise(plan(vat_registered=True), m)
    assert [(w["label"]["en"], w["documents"]) for w in out["month"]["warnings"]] == [("A payment exceeds its invoice", ["INV-2", "PAY-1"])]
    assert out["month"]["verdictLabel"]["en"] == "Passed with warnings"


def test_a_very_large_limit_still_works():
    m = small_month()
    m["documents"]["sales_order"] = [order("HUGE", "999999999999", "999.99")]
    assert practise(plan(limit="999999999999"), m)["held"][0]["amount"] == "999989999999000.01"


def test_prices_that_include_vat_hold_it_inside():
    """1200.00 holds 57.14 and 951.40 holds 45.30; the bills 4000.00 and 1605.00 hold 190.48 and 76.43."""
    bp, m = plan(vat_registered=True), small_month(tax=("VAT", "0.05"))
    bp["compliance"]["vat"]["pricesIncludeVat"] = True
    out = release(bp, m, ["INV-1", "INV-2", "PAY-1", "BILL-1", "BILL-2"])
    assert rows(out) == {"sales_net": ("2048.96", "2048.96", "match"), "vat_output": ("102.44", "102.44", "match"),
                         "purchases_net": ("5338.09", "5338.09", "match"), "vat_input": ("266.91", "266.91", "match"),
                         "receivables": ("1651.40", "1651.40", "match"), "payables": ("5605.00", "5605.00", "match")}
    assert release(bp, {**m, "prices_include_vat": True}, ["INV-1", "INV-2", "PAY-1", "BILL-1", "BILL-2"]) == out
    with pytest.raises(PracticeError):
        practise(bp, {**m, "prices_include_vat": False})   # the month was made for another plan
    assert practise(bp, m)["held"][1]["amount"] == "1200.00" and [h["id"] for h in out["held"]] == ["SO-1"]


@pytest.mark.parametrize("included", [True, False])
def test_a_wrong_expected_vat_does_not_match_the_stand_in(included, monkeypatch):
    """Both sides work the VAT out by themselves: were it one function, a mistake in it would still show as "Matches"."""
    bp, m = plan(vat_registered=True), small_month(tax=("VAT", "0.05"))
    bp["compliance"]["vat"]["pricesIncludeVat"] = included
    monkeypatch.setattr(month_mod, "_vat", lambda *a: 0)
    out = practise(bp, m)
    assert rows(out)["vat_output"][::2] == ("0.00", "mismatch") and rows(out)["vat_input"][2] == "mismatch"
    assert out["month"]["verdict"] == "blocked"


def test_a_fault_in_the_stand_ins_rounding_does_not_match_on_vat_on_top(monkeypatch):
    """The stand-in rounds with `round_half_up`: were the expected VAT rounded by it too, its fault would show as "Matches"."""
    def down(value, places=0):
        return int(value.to_integral_value(rounding=ROUND_DOWN))
    bp = plan(vat_registered=True)
    m = sample_month(bp)
    monkeypatch.setattr(simulated_port, "round_half_up", down)
    monkeypatch.setattr(month_mod, "round_half_up", down)
    assert rows(practise(bp, m))["vat_output"] == ("480.24", "480.22", "mismatch")


@pytest.mark.parametrize("rate", ["0.05", "0.14", "0.15", "0.1", "0.0825"])
def test_the_two_ways_to_take_the_vat_out_of_a_price_agree(rate):
    for total in (*range(0, 400), 10 ** 15, 10 ** 15 - 1, 10 ** 15 - 7):
        assert month_mod.StandIn._inside(total, Decimal(rate)) == month_mod._vat(total, Decimal(rate), True), total


def test_vat_half_way_rounds_up():
    assert [month_mod._vat(n, Decimal("0.05"), False) for n in (9, 10, 30, 29)] == [0, 1, 2, 1]
    assert [month_mod._vat(n, Decimal("0.05"), True) for n in (0, 10, 11, 105, 210)] == [0, 0, 1, 5, 10]


def test_vat_half_way_on_a_negative_total_rounds_away_from_zero():
    assert [month_mod._vat(n, Decimal("0.05"), False) for n in (-9, -10, -30, -29)] == [0, -1, -2, -1]
    assert [month_mod._vat(n, Decimal("0.6"), True) for n in (4, -4, 12, -12)] == [2, -2, 5, -5]   # 1.5 and 4.5
    for total in (-4, -12, -10 ** 15):
        assert month_mod.StandIn._inside(total, Decimal("0.6")) == month_mod._vat(total, Decimal("0.6"), True), total


@pytest.mark.parametrize("vat", ["not registered", "registered", "prices include VAT"])
@pytest.mark.parametrize("country,currency", [("ae", "AED"), ("sa", "SAR"), ("eg", "EGP"), ("qa", "QAR")])
@pytest.mark.parametrize("limit", ["75000", "50000"])
def test_the_real_sample_month_agrees_to_the_last_minor_unit(country, currency, vat, limit):
    bp = plan(limit=limit, country=country, currency=currency, branches=2, vat_registered=vat != "not registered" and country != "qa")
    if vat == "prices include VAT":
        bp["compliance"]["vat"]["pricesIncludeVat"] = True
    m = sample_month(bp)
    first = practise(bp, m)
    waiting = [h["id"] for h in first["held"]]
    out = release(bp, m, waiting)
    assert {r["status"] for r in out["month"]["rows"]} == {"match"} and out["month"]["verdict"] == "pass" and out["held"] == []
    assert {r["status"] for r in first["month"]["rows"]} == {"match", "blocked_by_approval"} and first["month"]["warnings"] == []
    kinds = [h["kind"] for h in first["held"]]
    assert kinds.count("sales_order") == 2 and kinds.count("purchase_order") == 1   # above the amount, above the discount
    assert kinds.count("sales_invoice") == len(m["documents"]["sales_invoice"]) and kinds.count("purchase_invoice") == 3


def test_a_payment_to_a_supplier_is_made_against_the_bill():
    m = small_month()
    m["documents"]["payment"].append({"id": "PAY-2", "date": "2026-10-25", "party": "SUP-1", "against": "BILL-1", "amount": "1000"})
    out = release(plan(), m, HELD + ["PAY-2"])
    assert rows(out)["payables"] == ("4605.00", "4605.00", "match") and rows(out)["receivables"][2] == "match"


def test_a_stand_in_that_loses_a_line_is_caught(monkeypatch):
    """The comparison must be able to fail: the stand-in drops each document's second line."""
    real = month_mod.SimulatedPort._create
    monkeypatch.setattr(month_mod.SimulatedPort, "_create",
                        lambda self, kind, m, args: real(self, kind, m, {**args, **({"lines": args["lines"][:1]} if "lines" in args else {})}))
    out = practise(plan(), small_month())
    assert rows(out)["sales_net"] == ("2151.40", "1951.50", "mismatch") and out["month"]["verdict"] == "blocked"
    assert any(w["severity"] == "blocking" for w in out["month"]["warnings"])


@pytest.mark.parametrize("country,currency", [("sa", "SAR"), ("eg", "EGP"), ("qa", "QAR")])
def test_the_other_three_countries_build_and_run(country, currency):
    bp = plan(country=country, currency=currency)
    vat = bp["compliance"]["vat"]["registered"]
    out = practise(bp, small_month(currency, ("VAT", "0.15") if vat else ("ZERO", "0")))
    c = out["build"]["checks"]
    assert c["total"] == c["passed"] > 0 and rows(out)["sales_net"][2] == "match" and len(out["held"]) == 6


def test_a_plan_with_another_limit_holds_another_order(done):
    out = practise(plan(limit="50000"), small_month())
    assert [h["id"] for h in out["held"]][:2] == ["SO-1", "SO-2"] and [h["id"] for h in done["held"]][:2] == ["SO-1", "INV-1"]
    assert out["planDigest"] != done["planDigest"] and out["build"] == done["build"] and out["month"] == done["month"]


# ---- what it says about itself
def strings(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from strings(v)
    elif isinstance(x, str):
        yield x


def test_every_part_says_that_it_ran_on_a_stand_in(done):
    for out in (done, release(plan(), small_month(), HELD)):
        for part in (out, out["month"], *([out["build"]] if "build" in out else [])):
            assert part["standIn"] is True and part["realSystemBuilt"] is False
        assert out["notices"]["company"]["en"] == "Sample records for your plan. No real system has been built."
    assert done["build"]["teamCheck"] == "skipped"
    text = "\n".join(strings(done))
    assert not ENGINE_NAME.search(text) and not re.search(r"\b(live|go-live|done|certified|in production|team_reviewed)\b", text, re.I)
    assert not re.search(r"SIM-[A-Z]|art_[0-9a-f]|sha256:|t_practice", text)   # nothing that looks like a record of a real system


def test_the_page_texts_use_the_owners_words_and_still_say_what_this_is(done):
    said = "\n".join([*strings(done), *strings([PracticeError(code).body() for code in build.ERRORS])])
    assert not re.search(r"stand-in|\bpost(ed|ing)|النظام البديل|ترحيل|رحَّل", said)
    assert done["notices"]["build"] == {
        "en": "Built on a practice system inside this demo, to show the steps. The real build runs on our business system.",
        "ar": "بُني على نظام تجريبي داخل هذا العرض لتوضيح الخطوات. البناء الحقيقي يتم على نظام الأعمال لدينا."}
    assert done["notices"]["month"]["en"] == "A made-up month, run on the same practice system. It shows how we test a plan. It does not test the real system."
    assert done["held"][1]["reason"] == {"en": "Your plan leaves this for a person to approve.", "ar": "خطتك تترك الموافقة على هذا المستند لشخص."}
    assert "not entered in the books" in done["month"]["notTested"][0]["en"] and "ولا تُقيَّد في الدفاتر" in done["month"]["notTested"][0]["ar"]


def test_all_text_is_in_both_languages_and_no_number_is_a_float(done):
    def walk(x):
        assert not isinstance(x, float)
        if isinstance(x, dict):
            if "en" in x or "ar" in x:
                assert set(x) == {"en", "ar"}, x
                many = isinstance(x["en"], list)   # the names of a build step are two lists, in the same order
                for en, ar in zip(x["en"], x["ar"], strict=True) if many else [(x["en"], x["ar"])]:
                    assert en.strip() and re.search(r"[\u0600-\u06ff]", ar), x
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk({k: v for k, v in done.items()})
    assert json.loads(json.dumps(done, ensure_ascii=False)) == done
    assert all(Decimal(h["amount"]) > 0 for h in done["held"])


def test_a_plan_that_holds_the_engines_name_gives_no_output():
    m = small_month()
    m["customers"][0]["name"]["en"] = "ERP" + "Next Stores"
    with pytest.raises(PracticeError) as e:
        practise(plan(), m)
    assert e.value.code == "PRACTICE-TEXT" and not ENGINE_NAME.search(json.dumps(e.value.body()))


# ---- safety
def test_no_real_engine_no_network_no_files_and_no_gate(monkeypatch, tmp_path, done):
    def never(*a, **k):
        raise AssertionError("not allowed in a practice run")
    monkeypatch.setenv("STUDIO_ENGINE", "no_such_module:factory")
    monkeypatch.setenv("ADAPTER_HARNESS", "no_such_module:factory")
    monkeypatch.setattr(BuildStateMachine, "__init__", never)
    monkeypatch.setattr(socket.socket, "connect", never)
    import builtins
    import io
    real = io.open

    def read_only(file, mode="r", *a, **k):
        assert not set(mode) & set("wax+"), file
        return real(file, mode, *a, **k)
    monkeypatch.setattr(builtins, "open", read_only)
    monkeypatch.setattr(io, "open", read_only)
    assert practise(plan(), small_month()) == done


def test_the_inputs_are_not_changed():
    bp, m = plan(), small_month()
    before = copy.deepcopy((bp, m))
    release(bp, m, HELD)
    practise(bp, m)
    assert (bp, m) == before


def test_many_at_once_agree_and_do_not_mix(done):
    other = small_month()
    other["documents"]["sales_invoice"][0]["lines"][0]["unit_price"] = "220.00"
    jobs = [small_month() if n % 2 else other for n in range(16)]
    with ThreadPoolExecutor(16) as pool:
        out = list(pool.map(lambda m: practise(plan(), m), jobs))
    assert all(o == done for o in out[1::2])
    assert all(rows(o)["sales_net"] == ("3151.40", "3151.40", "match") and o == out[0] for o in out[0::2])


def test_no_module_of_the_practice_run_keeps_state():
    for module in (practice, build, month_mod):
        assert not [n for n, v in vars(module).items() if not n.startswith("__") and type(v) in (list, set)]


def _drop(m, *path):
    for p in path[:-1]:
        m = m[p]
    del m[path[-1]]


BAD_MONTHS = {
    "not an object": lambda m: [],
    "other currency": lambda m: m.update(currency="SAR"),
    "tax without registration": lambda m: m.update(tax={"code": "VAT", "rate": "0.05"}),
    "unknown tax": lambda m: m.update(tax={"code": "GST", "rate": "0"}),
    "price as a float": lambda m: m["documents"]["sales_invoice"][0]["lines"][0].update(unit_price=1.5),
    "price as a number": lambda m: m["documents"]["sales_invoice"][0]["lines"][0].update(unit_price=120),
    "price with three decimals": lambda m: m["documents"]["sales_invoice"][0]["lines"][0].update(unit_price="1.005"),
    "price below zero": lambda m: m["documents"]["sales_invoice"][0]["lines"][0].update(unit_price="-1"),
    "price not a number": lambda m: m["documents"]["sales_invoice"][0]["lines"][0].update(unit_price="NaN"),
    "digits in another script": lambda m: m["documents"]["sales_invoice"][0]["lines"][0].update(unit_price="١٢٠"),
    "an invoice too large to add up": lambda m: m["documents"]["sales_invoice"][0]["lines"][0].update(quantity="9" * 13),
    "huge quantity": lambda m: m["documents"]["sales_invoice"][0]["lines"][0].update(quantity="9" * 30),
    "part of a fils": lambda m: m["documents"]["sales_invoice"][0]["lines"][0].update(quantity="0.333", unit_price="0.10"),
    "a discount on an invoice": lambda m: m["documents"]["sales_invoice"][0].update(discount_percent="5"),
    "more than all off": lambda m: m["documents"]["sales_order"][0].update(discount_percent="101"),
    "VAT inside, not yes or no": lambda m: m.update(prices_include_vat="yes"),
    "nothing paid": lambda m: m["documents"]["payment"][0].update(amount="0"),
    "unknown customer": lambda m: m["documents"]["sales_invoice"][0].update(party="CUST-9"),
    "a supplier who buys": lambda m: m["documents"]["sales_invoice"][0].update(party="SUP-1"),
    "unknown item": lambda m: m["documents"]["sales_invoice"][0]["lines"][0].update(item="ITEM-9"),
    "unknown kind": lambda m: m["documents"].update(ledger_entry=[]),
    "id used twice": lambda m: m["documents"]["payment"][0].update(id="INV-1"),
    "odd id": lambda m: m["documents"]["sales_invoice"][0].update(id="INV 1\n"),
    "no lines": lambda m: m["documents"]["sales_invoice"][0].update(lines=[]),
    "no date": lambda m: _drop(m, "documents", "sales_invoice", 0, "date"),
    "date outside the month": lambda m: m["documents"]["sales_invoice"][0].update(date="2026-11-01"),
    "not a date": lambda m: m["documents"]["sales_invoice"][0].update(date="5 October"),
    "period backwards": lambda m: m.update(period=["2026-10-31", "2026-10-01"]),
    "a whole year": lambda m: m.update(period=["2026-01-01", "2026-12-31"]),
    "paid against nothing": lambda m: m["documents"]["payment"][0].update(against="INV-9"),
    "paid by someone else": lambda m: m["documents"]["payment"][0].update(party="CUST-2"),
    "no name": lambda m: _drop(m, "customers", 0, "name", "ar"),
    "no invoices": lambda m: m.update(documents={}),
    "too many documents": lambda m: m["documents"].update(sales_order=[dict(m["documents"]["sales_order"][0], id=f"SO-{n}") for n in range(400)]),
    "too many lines": lambda m: m["documents"]["sales_invoice"][0].update(lines=[line("ITEM-1", "1", "1")] * 101),
    "too much text": lambda m: m["customers"][0]["name"].update(en="x" * 500),
    "too large": lambda m: m.update(notes=["x" * 19000] * 60),
    **{f"a name with U+{ord(ch):04X}": lambda m, ch=ch: m["customers"][0]["name"].update(en=f"Paper{ch} Kite") for ch in
       "\x00\n\x1b\x7f\x85\u061c\u200e\u200f\u2028\u2029\u202a\u202e\u2066\u2069"},
    "an item name that turns the text round": lambda m: m["items"][0]["name"].update(ar="\u202eأرز"),
}


@pytest.mark.parametrize("name", BAD_MONTHS)
def test_a_month_it_cannot_run_is_refused_before_anything_is_built(name, monkeypatch):
    monkeypatch.setattr(build.PracticeSession, "__init__", lambda *a: pytest.fail("built"))
    m = small_month()
    changed = BAD_MONTHS[name](m)
    with pytest.raises(PracticeError) as e:
        practise(plan(), m if changed is None else changed)
    assert e.value.code == "PRACTICE-MONTH" and e.value.where.startswith("month")


@pytest.mark.parametrize("tax", [("ZERO", "0"), ("VAT", "0.15")], ids=["no VAT for a registered plan", "15% for a 5% plan"])
def test_a_month_with_another_vat_rate_than_the_plans_is_refused(tax):
    with pytest.raises(PracticeError) as e:
        practise(plan(vat_registered=True), small_month(tax=tax))
    assert (e.value.code, e.value.where) == ("PRACTICE-MONTH", "month: tax rate of another plan")


@pytest.mark.parametrize("planned, rate", [(7.7, "0.077"), (5, "0.05"), (14, "0.14"), (15, "0.15"), (0, "0")])
def test_the_months_rate_is_the_plans_own_number(planned, rate):
    bp = plan(vat_registered=True)
    bp["compliance"]["vat"]["defaultRatePercent"] = planned   # 7.7 as a float: check_month alone, a plan file holds whole numbers
    assert month_mod.check_month(small_month(tax=("VAT", rate)), bp).rate == Decimal(rate)


@pytest.mark.parametrize("planned, rate", [(7.7, "0.0771"), (5, "0.15"), (0, "0.05"), (True, "0.01"), ("5", "0.05"), (float("nan"), "0.05")])
def test_a_rate_that_is_not_the_plans_number_is_refused(planned, rate):
    bp = plan(vat_registered=True)
    bp["compliance"]["vat"]["defaultRatePercent"] = planned
    with pytest.raises(PracticeError) as e:
        month_mod.check_month(small_month(tax=("VAT", rate)), bp)
    assert (e.value.code, e.value.where) == ("PRACTICE-MONTH", "month: tax rate of another plan")


def deep(n):
    x = {}
    for _ in range(n):
        x = {"a": x}
    return x


@pytest.mark.parametrize("change", [lambda bp: None, lambda bp: [], lambda bp: {}, lambda bp: bp.pop("roles") and bp, lambda bp: {**bp, "x": deep(5000)},
                                    lambda bp: {**bp, "meta": {**bp["meta"], "note": "x" * 300_000}}, lambda bp: {**bp, "n": 1.5},
                                    lambda bp: {**bp, "components": bp["components"][:-1] + [{"id": "core.unknown", "versionRange": "^1.0.0"}]},
                                    lambda bp: bp.pop("approvals") and bp, lambda bp: {**bp, "approvals": [{"id": "x"}]},
                                    lambda bp: {**bp, "entities": bp["entities"][:3]}, lambda bp: {**bp, "company": {"locale": []}}])
def test_a_plan_it_cannot_build_gives_a_plain_error(change):
    with pytest.raises(PracticeError) as e:
        practise(change(plan()), small_month())
    body = e.value.body()
    assert e.value.code == "PRACTICE-PLAN" and set(body["error"]["message"]) == {"en", "ar"} and body["ok"] is False
    assert not re.search(r"Traceback|Error\(|CMP-|STUDIO-", json.dumps(body))


def odd_plans():
    def at(path, value):
        def change(bp):
            x = bp
            for p in path[:-1]:
                x = x[p]
            x[path[-1]] = value
        return change
    label = ("approvals", 0, "labels")
    return {"currency is a list": at(("company", "locale", "currency"), ["AED"]), "no approval label": at(label, None),
            "approval label is a number": at((*label, "en"), 5), "approval label in one language": at(label, {"en": "Large"}),
            "a very long approval label": at((*label, "en"), "x" * 19_000), "meta is text": at(("meta",), "x"),
            "meta has no id": lambda bp: bp["meta"].pop("id"), "an unknown part": at(("components", -1, "id"), "core.unknown"),
            "a guard with an odd comparison": lambda bp: next(g for w in bp["workflows"] for t in w["transitions"] for g in t.get("guards", [])).update(op={}),
            "a rule with an odd comparison": at(("approvals", 0, "conditions", 0, "op"), {}), "a step with no role": at(("approvals", 0, "steps"), [{}]),
            "an approver nobody has": at(("approvals", 0, "steps", 0, "approverRole"), "nobody"), "a role that is text": at(("roles", 0), "owner")}


@pytest.mark.parametrize("name", odd_plans())
@pytest.mark.parametrize("call", ["practise", "release"])
def test_a_malformed_plan_is_refused_by_both_calls_with_a_plain_error(call, name):
    bp = plan()
    odd_plans()[name](bp)
    with pytest.raises(PracticeError) as e:
        practise(bp, small_month()) if call == "practise" else release(bp, small_month(), [])
    assert e.value.code == "PRACTICE-PLAN" and e.value.where.startswith("plan")   # before anything is built


@pytest.mark.parametrize("fault", [KeyError("x"), TypeError("x"), AttributeError("x"), IndexError("x"), ValueError("x"), ZeroDivisionError("x")])
def test_a_fault_on_the_way_is_a_plain_error_that_names_its_kind(fault, monkeypatch):
    def fails(*a):
        raise fault
    monkeypatch.setattr(practice, "run_month", fails)
    with pytest.raises(PracticeError) as e:
        practise(plan(), small_month())
    assert (e.value.code, e.value.where, e.value.__cause__) == ("PRACTICE-PLAN", f"run: {type(fault).__name__}", None)


def test_the_log_keeps_the_kind_and_place_of_a_fault_without_its_text(monkeypatch, caplog):
    def fails(*a):
        raise KeyError("inside-detail")
    monkeypatch.setattr(practice, "run_month", fails)
    with pytest.raises(PracticeError) as e:
        practise(plan(), small_month())
    assert e.value.body() == {"ok": False, "error": {"code": "PRACTICE-PLAN", "message": build.ERRORS["PRACTICE-PLAN"]}}
    said = json.dumps(e.value.body()) + str(e.value)
    assert not any(word in said for word in ("inside-detail", "Traceback", "fails", ".py"))
    logged = [r for r in caplog.records if r.name == "services.studio.practice"]
    assert [r.levelname for r in logged] == ["ERROR"]
    assert "type=KeyError at=" in caplog.text and "fails:" in caplog.text   # the kind and the place
    assert "inside-detail" not in caplog.text   # an error text can repeat a customer's words


def test_the_practice_run_leaves_the_import_path_of_other_suites_alone():
    """Two folders hold a package called `metrics`; a test that puts its own folder first must still be able to."""
    code = "import sys; import services.studio.practice; print([p for p in sys.path if p.endswith('operate')])"
    assert subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip() == "[]"


@pytest.fixture
def checks(monkeypatch):
    """The plans the validator really looked at, with an empty memory of plans that passed."""
    seen, real = [], build.validate
    monkeypatch.setattr(build, "PASSED", build.Passed(3))
    monkeypatch.setattr(build, "validate", lambda p, context: seen.append(content_digest(p)) or real(p, context))
    return seen


def test_the_very_same_plan_is_checked_once(checks):
    mine = plan()
    first = build.check_plan(mine)
    assert build.check_plan(copy.deepcopy(mine)) == first and checks == [first[1]]
    assert build.check_plan(mine)[0] is not mine  # still an own copy


@pytest.mark.parametrize("change", [lambda p: p["company"]["legalName"].update(en="Another"), lambda p: p["meta"].update(createdAt="2026-01-01T00:00:00Z"),
                                    lambda p: p["approvals"].reverse()])
def test_a_plan_that_differs_in_anything_is_checked_itself(checks, change):
    mine = plan()
    build.check_plan(mine)
    other = copy.deepcopy(mine)
    change(other)
    build.check_plan(other)
    assert len(set(checks)) == 2


def test_a_plan_is_checked_again_when_the_component_library_changed(checks, monkeypatch):
    mine, parts = plan(), build.library()
    build.check_plan(mine)
    used = {c["id"] for c in mine["components"]}
    monkeypatch.setattr(build, "library", lambda: [m for m in parts if m["id"] not in used])
    with pytest.raises(PracticeError) as refused:
        build.check_plan(mine)
    assert refused.value.code == "PRACTICE-PLAN" and len(checks) == 2


def test_only_a_plan_that_passed_is_remembered(checks):
    bad = plan()
    bad["roles"][0]["id"] = "Not An Id"
    for _ in range(2):
        with pytest.raises(PracticeError):
            build.check_plan(bad)
    assert len(checks) == 2 and not build.PASSED._seen


def test_what_is_remembered_says_nothing_about_a_plan_and_has_an_end(checks):
    for n in range(5):
        build.check_plan(plan(limit=str(60_000 + n)))
    assert len(build.PASSED._seen) == 3 and all(re.fullmatch(r"[0-9a-f]{64}", k) and v is None for k, v in build.PASSED._seen.items())
    build.check_plan(plan(limit="60000"))  # the oldest was forgotten
    assert len(checks) == 6


def test_the_size_of_a_plan_has_its_own_limit():
    bp = plan()
    bp["notes"] = ["x" * 19_000] * 14
    with pytest.raises(PracticeError) as e:
        practise(bp, small_month())
    assert (e.value.code, e.value.where) == ("PRACTICE-SIZE", "plan: size")


def test_the_largest_plan_of_the_interview_is_accepted():
    out = practise(plan(branches=50), small_month())
    assert out["build"]["stepCount"] == 84 + 2 * 49 and out["build"]["checks"]["passed"] == out["build"]["checks"]["total"]
