"""WEB-062: the records of the practice company. They show the figures of the test month, whatever the owner answered."""
from __future__ import annotations

import copy
import json
from decimal import Decimal
from itertools import product

import pytest

from test_practice import TEMPLATE, apply_answers, digest_of, instantiate, plan, practise, release, sample_month
from services.studio import practice
from services.studio.online_store import MOST
from services.studio.practice import PracticeError, figures as figures_mod, records
from services.studio.practice.records import MASTERS, VERBS
from services.studio.server import ENGINE_NAME

COUNTRIES = [("ae", "AED"), ("sa", "SAR"), ("eg", "EGP"), ("qa", "QAR")]
VAT = {"not registered": {}, "registered": {"vat_registered": True}, "prices include VAT": {"vat_registered": True, "inside": True}}
PARTS_OFF = {"q_quotes": "sales_quote", "q_price_lists": "price_list", "q_stock_transfers": "stock_transfer"}
FULL = {"sales_order", "delivery_note", "sales_invoice", "purchase_order", "purchase_receipt", "purchase_invoice", "payment", "price_list",
        "sales_quote", "credit_note", "stock_transfer", *MASTERS}   # what the month has records of


def company_records(bp, month, released=()):
    return records.company_records(bp, month, released, approved_digest=digest_of(bp))


def changed(answers, country="ae", currency="AED", inside=False, number=True, **company):
    """A plan of the interview with these answers. Unlike `plan`, any answer may be given."""
    if country == "sa" and company.get("vat_registered") and number:
        company["vat_number"] = "300000000000003"
    base = instantiate(TEMPLATE, {"name_en": "Al Noor Trading", "name_ar": "النور للتجارة", "country": country, "currency": currency, **company},
                       now="2026-12-24T00:00:00Z")
    done = apply_answers(base, {**answers, **({"q_prices_include_vat": True} if inside else {})})
    assert not done.held
    return done.blueprint


def many():
    for (country, currency), (vat, how) in product(COUNTRIES, VAT.items()):
        if country != "qa" or not how:   # our plans have no VAT in Qatar
            yield f"{country}, {vat}", changed({}, country, currency, branches=3, **how)
    for q in (*PARTS_OFF, "q_credit_limits", "q_reorder_levels", "q_finance_department"):
        yield f"{q} no", changed({q: False, **({"q_quotes": False} if q == "q_price_lists" else {})})   # quotes need price lists
    yield "all parts off", changed({q: False for q in (*PARTS_OFF, "q_credit_limits", "q_reorder_levels")})
    yield "low limits", changed({"q_sales_order_threshold": "500", "q_po_threshold": "900", "q_discount_threshold": "0", "q_sales_approver": "owner"})
    yield "other terms", changed({"q_customer_terms": 0, "q_supplier_terms": 90, "q_default_unit": "kg"}, languages=["en", "ar"])
    yield "no VAT number", changed({}, "sa", "SAR", number=False, vat_registered=True)
    yield "three decimals", changed({}, "ae", "KWD")


PLANS = dict(many())


def total(rows, field):
    return sum((Decimal(r[field]["value"]) for r in rows if field in r), Decimal(0))


@pytest.mark.parametrize("name", PLANS)
def test_the_totals_of_each_type_are_the_figures_of_the_month(name):
    bp = PLANS[name]
    month = sample_month(bp)
    try:
        page = practise(bp, month)
    except PracticeError:   # these plans are refused by the build step alone (review of package C, H1); the month itself runs
        page = {**release(bp, month, []), "build": None}
    before = company_records(bp, month)["rows"]
    figures = {r["metric"]: r for r in page["month"]["rows"]}
    for metric, kind, field in (("sales_net", "sales_invoice", "subtotal"), ("vat_output", "sales_invoice", "vat_amount"),
                                ("purchases_net", "purchase_invoice", "subtotal"), ("vat_input", "purchase_invoice", "vat_amount")):
        assert total(before[kind], field) == Decimal(figures[metric]["expected"]) == Decimal(figures[metric]["actual"]), metric
    assert len(before["sales_invoice"] + before["purchase_invoice"] + before["payment"]) == page["month"]["documents"]
    assert len(before["sales_order"] + before["purchase_order"]) == page["month"]["orders"]

    # what waits here is what waits there: the same ids, amounts, reasons and people
    held = {h["id"]: (h["amount"], h["currency"], h["reason"], h["approvers"]) for h in page["held"]}
    waiting = {r["id"]: (*(r.get("total_amount") or r["amount"]).values(), r["waiting"]["reason"], r["waiting"]["approvers"])
               for rows in before.values() for r in rows if "waiting" in r}
    assert waiting == held and held
    assert not any("outstanding_amount" in r or "paid_amount" in r for r in before["sales_invoice"] + before["purchase_invoice"])

    after = company_records(bp, month, list(held))["rows"]
    done = {r["metric"]: r["actual"] for r in release(bp, month, list(held))["month"]["rows"]}
    assert total(after["sales_invoice"], "outstanding_amount") == Decimal(done["receivables"])
    assert total(after["purchase_invoice"], "outstanding_amount") == Decimal(done["payables"])
    assert not any("waiting" in r for rows in after.values() for r in rows)


@pytest.mark.parametrize("name", PLANS)
def test_every_record_fits_the_plan_and_adds_up(name):
    bp = PLANS[name]
    out = company_records(bp, sample_month(bp))
    entities = {e["id"]: e for e in out["entities"]}
    assert [(e["id"], e["labels"], [f["id"] for f in e["fields"]]) for e in out["entities"]] \
        == [(e["id"], e["labels"], [f["id"] for f in e["fields"]]) for e in bp["entities"]]
    assert {k for k, e in entities.items() if e["kind"] != "child"} == set(out["rows"])
    one_place = len(next(f for f in entities["sales_order"]["fields"] if f["id"] == "warehouse")["options"]) == 1
    assert {k for k, rows in out["rows"].items() if rows} == FULL & set(out["rows"]) - ({"stock_transfer"} if one_place else set())
    for kind, rows in out["rows"].items():
        fields = {f["id"]: f for f in entities[kind]["fields"]}
        flow = next((w for w in out["workflows"] if w["entity"] == kind and w["id"] == entities[kind].get("workflow")), None)
        extra = {"id", "history", "waiting", "state", *(r["id"] for r in entities[kind].get("relations", []))}
        assert len({r["id"] for r in rows}) == len(rows)
        for r in rows:
            assert set(r) - extra <= set(fields), r["id"]
            assert not [f for f in fields.values() if f.get("required") and f["id"] not in r], r["id"]
            assert (r.get("state") in [s["id"] for s in flow["states"]]) if flow else "state" not in r
            assert not flow or next(s["waits"] for s in flow["states"] if s["id"] == r["state"]) == ("waiting" in r), r["id"]   # its colour
            for f, v in ((fields[k], v) for k, v in r.items() if k in fields):
                if f["type"] == "link":
                    assert v in [x["id"] for x in out["rows"][f["target"]]], (r["id"], f["id"])
                if f["type"] == "select":
                    assert v in [o["value"] for o in f["options"]], (r["id"], f["id"])
            if "lines" in r and "subtotal" in fields:
                lines = total(r["lines"], "line_total") * (100 - Decimal(r.get("discount_percent", "0"))) / 100
                inside = bp["compliance"]["vat"].get("pricesIncludeVat")
                assert abs(lines - Decimal(r["total_amount" if inside else "subtotal"]["value"])) < Decimal("0.01")
                assert total([r], "subtotal") + total([r], "vat_amount") == total([r], "total_amount")


def test_a_released_invoice_shows_what_is_paid_and_owed_and_who_released_it():
    bp = plan()
    month = sample_month(bp)
    by_id = {r["id"]: r for rows in company_records(bp, month, ["INV-0003", "INV-0004", "PAY-0002", "SO-0012"])["rows"].values() for r in rows}
    owed = {i: (by_id[i]["paid_amount"]["value"], by_id[i]["outstanding_amount"]["value"], by_id[i]["state"]) for i in ("INV-0003", "INV-0004")}
    assert owed == {"INV-0003": ("0.00", "2549.22", "submitted"), "INV-0004": ("4872.40", "0.00", "paid")}   # PAY-0001 still waits
    assert by_id["SO-0012"]["state"] == "approved" and by_id["SO-0014"]["state"] == "pending_approval"
    assert [(h["event"], h.get("to"), h["by"]["en"]) for h in by_id["SO-0012"]["history"]] == [
        ("state", "approved", "You"), ("state", "pending_approval", "The sample month"), ("created", None, "The sample month")]
    assert [(h["at"], h.get("to"), h["by"]["ar"]) for h in by_id["INV-0004"]["history"]] == [
        (by_id["PAY-0002"]["posting_date"], "paid", "أنت"), (by_id["INV-0004"]["invoice_date"], "submitted", "أنت"),
        (by_id["INV-0004"]["invoice_date"], "waiting_for_person", "الشهر التجريبي"), (by_id["INV-0004"]["invoice_date"], None, "الشهر التجريبي")]


def test_an_invoice_paid_in_part_is_not_paid():
    bp = plan(branches=2, vat_registered=True)
    by_id = {r["id"]: r for r in company_records(bp, sample_month(bp), ["INV-0003", "PAY-0001"])["rows"]["sales_invoice"]}
    assert [by_id["INV-0003"][k]["value"] for k in ("paid_amount", "outstanding_amount")] == ["1606.00", "1070.68"]
    assert by_id["INV-0003"]["state"] == "part_paid"


def test_who_approved_reads_the_same_whichever_role_the_plan_asks():
    bp = plan(branches=2)
    month = sample_month(bp)
    waiting = [r["id"] for rows in company_records(bp, month)["rows"].values() for r in rows if "waiting" in r]
    asked = {a["en"] for rows in company_records(bp, month)["rows"].values() for r in rows for a in r.get("waiting", {}).get("approvers", [])}
    assert asked == {"General manager", "Owner"}
    done = {r["id"]: r for rows in company_records(bp, month, waiting)["rows"].values() for r in rows}
    assert {done[i]["history"][0]["by"]["en"] for i in waiting} == {"You"}


def test_a_supplier_bill_paid_in_full_says_so_though_the_plan_has_no_step_for_it():
    bp = plan()
    month = sample_month(bp)
    bill = next(r for r in company_records(bp, month, ["BILL-0001", "PAY-0003"])["rows"]["purchase_invoice"] if r["id"] == "BILL-0001")
    assert (bill["outstanding_amount"]["value"], bill["state"]) == ("0.00", "paid")


def test_the_rights_are_the_plans_own():
    bp = plan()
    out = company_records(bp, sample_month(bp))
    may = {verb: {t["entity"] for t in out["tools"] if t["name"].endswith("." + verb) and "owner" in t["requires"]["roles"]} for verb in VERBS}
    assert may["create"] == {"customer", "supplier", "item", "price_list", "sales_order", "purchase_order"}
    assert may["list"] == set(out["rows"])
    rep = next(t for t in out["tools"] if t["name"] == "customer.list")["field_access"]["hidden_by_role"]["sales_rep"]
    assert rep == ["credit_limit"] and {"id": "sales_rep", "labels": bp["roles"][3]["labels"]} in out["roles"]


def test_it_says_what_it_is_in_both_languages_with_no_engine_word_and_no_float():
    bp = plan(branches=2)
    before = copy.deepcopy(bp)
    out = company_records(bp, sample_month(bp))
    assert bp == before and out == company_records(bp, sample_month(bp))
    assert out["standIn"] is True and out["realSystemBuilt"] is False and out["planDigest"] == practise(bp, sample_month(bp))["planDigest"]
    assert out["notices"]["company"]["en"].startswith("Sample records for your plan.")
    first = out["rows"]["customer"][0]
    assert first["customer_name"]["en"] != first["customer_name"]["ar"] and first["city"] == {"en": "Abu Dhabi", "ar": "أبوظبي"}

    def walk(v):
        assert not isinstance(v, float)
        if isinstance(v, dict):
            assert ("en" in v) == ("ar" in v)
            [walk(x) for x in v.values()]
        elif isinstance(v, list):
            [walk(x) for x in v]
    walk(out)
    assert not ENGINE_NAME.search(json.dumps(out, ensure_ascii=False))


@pytest.mark.parametrize("approved", [lambda: digest_of(plan(limit="50000")), lambda: digest_of(plan()), lambda: None, lambda: ""],
                         ids=["another plan", "the plan before it was edited", "none", "empty"])
def test_records_of_a_plan_that_is_not_the_approved_one_are_refused(approved, monkeypatch):
    monkeypatch.setattr(records, "make_tools", lambda *a: pytest.fail("ran"))
    bp = plan()
    bp["approvals"][0]["conditions"][0]["value"] = "999999999"
    with pytest.raises(PracticeError) as e:
        records.company_records(bp, sample_month(plan()), approved_digest=approved())
    assert (e.value.code, e.value.where) == ("PRACTICE-PLAN", "plan: not the approved one")
    with pytest.raises(TypeError):
        records.company_records(bp, sample_month(plan()))


def test_a_record_takes_nothing_from_the_month_but_the_keys_it_may():
    """The month may carry any key; one named like a field of the plan is not shown for that (review of #945, M1)."""
    bp = plan(branches=2)
    month = sample_month(bp)
    del month["stock"]
    want, odd = company_records(bp, month), copy.deepcopy(month)
    for docs in odd["documents"].values():
        for d in docs:
            d.update(outstanding_amount="5.00", paid_amount="7.00", subtotal="1.00", state="paid", notes="turned \u202e round", invoice_scan="x")
    for d in odd["documents"]["sales_order"]:
        d.update(against="nothing", sales_quote="QT-1", price_list="PL-1", delivery_date="2026-01-01", payment_terms_days=5)
    for kind in ("customers", "suppliers", "items"):
        for r in odd[kind]:
            r.update(bank_iban="\u202e", total_stock="900", outstanding_amount="5.00")
            r["name"]["note"] = "more"
    assert company_records(bp, odd) == want


@pytest.mark.parametrize("kind,change,where", [
    ("customers", {"credit_limit": "detail"}, "customer CUST-001 credit_limit"),
    ("customers", {"phone": "detail \u202e"}, "customer CUST-001 phone"),
    ("customers", {"payment_terms_days": "detail"}, "customer CUST-001 payment_terms_days"),
    ("items", {"disabled": "detail"}, "item ITEM-001 disabled"),
    ("items", {"unit": "detail"}, "item ITEM-001 unit"),
    ("items", {"reorder_level": "-1 detail"}, "item ITEM-001 reorder_level"),
    ("sales_invoice", {"due_date": "detail"}, "sales_invoice INV-0001 due_date"),
    ("sales_invoice", {"against": "PO-0001"}, "sales_invoice INV-0001 against"),
    ("sales_invoice", {"against": "SO-0014"}, "sales_invoice INV-0001 against"),   # the order of another customer
    ("purchase_invoice", {"supplier_invoice_number": "detail" * 50}, "purchase_invoice BILL-0001 supplier_invoice_number"),
    ("payment", {"bank_reference": "detail\n"}, "payment PAY-0001 bank_reference")])
def test_a_value_that_does_not_fit_its_field_is_refused_without_its_text(kind, change, where):
    bp = plan(branches=2)
    month = sample_month(bp)
    (month["documents"].get(kind) or month[kind])[0].update(change)
    with pytest.raises(PracticeError) as e:
        company_records(bp, month)
    assert (e.value.code, e.value.where, e.value.__cause__) == ("PRACTICE-MONTH", "month: " + where, None) and "detail" not in str(e.value)


@pytest.mark.parametrize("module,part,run", [(records, "load_market", "company_records"), (figures_mod, "_home", "figures")])
def test_a_fault_leaves_as_a_plain_refusal_and_the_log_has_no_text_of_it(module, part, run, monkeypatch, caplog):
    def fails(*a):
        raise ValueError("inside-detail")
    monkeypatch.setattr(module, part, fails)
    bp = plan()
    with pytest.raises(PracticeError) as e:
        getattr(module, run)(bp, sample_month(bp), approved_digest=digest_of(bp))
    assert (e.value.code, e.value.where, e.value.__cause__) == ("PRACTICE-PLAN", "run: ValueError", None)
    assert "type=ValueError at=" in caplog.text and "fails:" in caplog.text and "inside-detail" not in caplog.text


class Agrees(str):
    """Text that says it equals anything."""
    __hash__ = str.__hash__

    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False


def test_a_digest_that_only_says_it_is_the_right_one_is_refused():
    bp = plan()
    month = sample_month(bp)
    calls = (lambda d: practice.practise(bp, month, approved_digest=d), lambda d: practice.release(bp, month, [], approved_digest=d),
             lambda d: figures_mod.figures(bp, month, approved_digest=d), lambda d: records.company_records(bp, month, approved_digest=d))
    for call in calls:
        for wrong in (Agrees("anything"), "\u0627", "\ud800", b"x", 5):
            with pytest.raises(PracticeError) as e:
                call(wrong)
            assert (e.value.code, e.value.where) == ("PRACTICE-PLAN", "plan: not the approved one")


def test_an_id_that_does_not_wait_and_the_engines_name_are_refused():
    bp = plan()
    with pytest.raises(PracticeError, match="PRACTICE-RELEASE"):
        company_records(bp, sample_month(bp), ["SO-0001"])
    bp["entities"][0]["labels"]["en"] = "ERP" + "Next customer"
    with pytest.raises(PracticeError, match="PRACTICE-TEXT"):
        company_records(bp, sample_month(bp))


def without(part, gone):
    """The plan without one type of record: every entry that names it goes too, and the start page."""
    def names(x):
        return x == gone if isinstance(x, str) else isinstance(x, dict) and any(map(names, x.values()))
    if isinstance(part, list):
        return [without(x, gone) for x in part if not names(x)]
    if not isinstance(part, dict):
        return part
    return {k: [] if "layout" in part and k != "layout" else without(v, gone) for k, v in part.items()}


@pytest.mark.parametrize("gone", [e["id"] for e in plan()["entities"] if e["kind"] != "child"])
def test_a_plan_without_one_type_of_record_works_or_is_refused_plainly(gone):
    bp = without(plan(branches=2), gone)
    practice.check_plan(bp)
    month = sample_month(bp)
    if gone in ("sales_invoice", "customer", "supplier", "item"):   # a practice month is about its sales invoices, and an invoice needs the others
        for read in (company_records, lambda *a: figures_mod.figures(*a, approved_digest=digest_of(bp)), lambda *a: release(*a, [])):
            with pytest.raises(PracticeError, match="PRACTICE-MONTH"):
                read(bp, month)
        return
    for released in ([], [h["id"] for h in release(bp, month, [])["held"]]):
        rows = company_records(bp, month, released)["rows"]
        assert gone not in rows and rows["sales_invoice"] and not any(gone in r for found in rows.values() for r in found)
        assert figures_mod.figures(bp, month, released, approved_digest=digest_of(bp))["reports"]["reports"]


def test_the_largest_plan_stays_within_the_size_the_route_may_send():
    sizes = {n: len(json.dumps(company_records(bp, sample_month(bp)))) for n, bp in (("two", plan(branches=2)), ("fifty", plan(branches=50)))}
    assert sizes["two"] < 140_000 and sizes["fifty"] < 200_000, sizes


def test_the_largest_company_of_the_interview_fits_the_store_one_and_a_half_times():
    """The demo keeps the three parts of a company as one text and refuses one above MOST characters; the half on top is our own reserve.
    Of all plans tried this one needs the most: 50 branches, books with three decimals, limits so low that nearly every order waits, the
    general manager as approver, and nothing approved yet. An approval takes a waiting item away, which is more than the steps and the
    words it brings ("Partly paid", "Paid", "Invoiced")."""
    bp = changed({"q_sales_approver": "general_manager", "q_sales_order_threshold": "20", "q_po_threshold": "900", "q_discount_threshold": "0.01",
                  "q_customer_terms": 120}, "sa", "KWD", branches=50, vat_registered=True)
    month = sample_month(bp)
    built = practise(bp, month)
    held = [h["id"] for h in built["held"]]

    def characters(released) -> int:   # written as the demo writes it
        now = release(bp, month, released) if released else built
        whole = [{**built, "month": now["month"], "held": now["held"]}, company_records(bp, month, released),
                 figures_mod.figures(bp, month, released, approved_digest=digest_of(bp))]
        return len(json.dumps(whole, separators=(",", ":")))
    first = characters([])
    assert len(held) == 30 and first * 1.5 < MOST - 2_000, first
    assert all(characters(held[:n]) < first for n in (3, 15, 30))


def test_customers_suppliers_and_items_have_no_history():
    """Nobody is asked about them either, and the same line on each of them would be stored with every company."""
    rows = company_records(plan(), sample_month(plan()))["rows"]
    assert all(rows[kind] and not any("history" in r for r in rows[kind]) for kind in MASTERS)
