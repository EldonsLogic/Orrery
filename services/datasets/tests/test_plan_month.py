"""QA-009: the sample month made from an approved plan (services/datasets/plan_month.py)."""
import copy
import json
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
for sub in ("services/discovery", "services/discovery/templates"):
    if str(REPO / sub) not in sys.path:
        sys.path.append(str(REPO / sub))

from instantiate import instantiate  # noqa: E402
from interview.apply_answers import apply_answers  # noqa: E402

from services.datasets.loader import load_market  # noqa: E402
from services.datasets.plan_month import sample_month  # noqa: E402

TEMPLATE = REPO / "services/discovery/templates/trading-distribution/blueprint.template.json"
COUNTRIES = ("AE", "SA", "EG", "QA")
CURRENCY = {"AE": "AED", "SA": "SAR", "EG": "EGP", "QA": "QAR"}
RATE = {"AE": "0.05", "SA": "0.15", "EG": "0.14"}
REGISTERED = tuple((c, True) for c in ("AE", "SA", "EG")) + tuple((c, False) for c in COUNTRIES)
DOC_KEYS = {"sales_order", "sales_invoice", "purchase_invoice", "payment", "purchase_order"}
CENT = Decimal("0.01")


def plan(country="AE", registered=True, answers=None, **base):
    start = instantiate(TEMPLATE, {"country": country.lower(), "name_en": "Sample Trading Co.", "name_ar": "شركة اختبار للتجارة",
                                   "vat_registered": registered, **base}, now="2026-01-01T00:00:00Z")
    return apply_answers(start, answers or {}).blueprint


def total(doc, rate, per_line=False):
    """The document total with tax, rounded once per document (dataset rule) or per line (the simulator's way)."""
    nets = [Decimal(ln["quantity"]) * Decimal(ln["unit_price"]) for ln in doc["lines"]]
    taxed = nets if per_line else [sum(nets)]
    return sum(nets) + sum((n * Decimal(rate)).quantize(CENT, ROUND_HALF_UP) for n in taxed)


def dataset_ids(country):
    return {o["id"] for o in load_market(country)["sales_orders"]}


def special_orders(month, country="AE"):
    return [o for o in month["documents"]["sales_order"] if o["id"] not in dataset_ids(country)]


def every_document(month):
    return [(kind, doc) for kind, docs in month["documents"].items() for doc in docs]


@pytest.mark.parametrize("country,registered", REGISTERED)
def test_shape_currency_and_tax(country, registered):
    month = sample_month(plan(country, registered))
    assert month["period"] == ["2026-10-01", "2026-10-31"]
    assert month["currency"] == CURRENCY[country]
    expected = {"code": "VAT", "rate": RATE[country]} if registered else {"code": "ZERO", "rate": "0"}
    assert month["tax"] == expected
    assert set(month["documents"]) == DOC_KEYS
    for key in ("customers", "suppliers", "items"):
        assert month[key] and all(set(r["name"]) == {"ar", "en"} and r["id"] for r in month[key])
    assert len(month["documents"]["purchase_invoice"]) == 3
    assert all(month["documents"][k] for k in DOC_KEYS)


def test_the_rate_comes_from_the_dataset_config(monkeypatch):
    import services.datasets.plan_month as module
    market = load_market("AE")
    market["config"]["vat"]["rate_percent"] = "7"
    monkeypatch.setattr(module, "load_market", lambda _code: copy.deepcopy(market))
    assert sample_month(plan("AE"))["tax"] == {"code": "VAT", "rate": "0.07"}


def test_currency_is_the_plans():
    assert sample_month(plan("AE", currency="USD"))["currency"] == "USD"


@pytest.mark.parametrize("country", COUNTRIES)
def test_same_plan_same_bytes_and_plan_untouched(country):
    blueprint = plan(country, country != "QA")
    before = copy.deepcopy(blueprint)
    one, two = sample_month(blueprint), sample_month(blueprint)
    assert json.dumps(one, ensure_ascii=False) == json.dumps(two, ensure_ascii=False)
    assert blueprint == before


@pytest.mark.parametrize("country", COUNTRIES)
def test_records_use_the_plans_fields_and_fit_them(country):
    blueprint = plan(country, country != "QA")
    month = sample_month(blueprint)
    entities = {e["id"]: {f["id"]: f for f in e["fields"]} for e in blueprint["entities"]}
    for key, entity, needed in (("customers", "customer", "customer_name"), ("suppliers", "supplier", "supplier_name"),
                                ("items", "item", "item_name")):
        for record in month[key]:
            assert needed in record
            required = {i for i, f in entities[entity].items() if f.get("required")}
            assert required <= set(record), required - set(record)
            for name, value in record.items():
                if name in ("id", "name"):
                    continue
                field = entities[entity][name]  # a key the plan does not have fails here
                assert not isinstance(value, float) and value is not None
                if field["type"] == "select":
                    assert value in {o["value"] for o in field["options"]}, (name, value)
                if "maxLength" in field:
                    assert len(value) <= field["maxLength"], (name, value)
                if field["type"] in ("money", "decimal", "percent"):
                    assert isinstance(value, str) and Decimal(value).as_tuple().exponent >= -2
    if country == "QA":
        assert all("vat_rate" not in i for i in month["items"])


def test_a_field_the_plan_dropped_is_not_filled():
    blueprint = plan("AE")
    customer = next(e for e in blueprint["entities"] if e["id"] == "customer")
    customer["fields"] = [f for f in customer["fields"] if f["id"] != "cr_number"]
    assert all("cr_number" not in c for c in sample_month(blueprint)["customers"])


@pytest.mark.parametrize("country", COUNTRIES)
def test_no_odd_customer_or_item(country):
    text = json.dumps(sample_month(plan(country, country != "QA")), ensure_ascii=False)
    for c in load_market(country)["customers"]:
        if c["edge_cases"]:
            assert c["name_en"] not in text and c["name_ar"] not in text and c["email"] not in text
    for word in ("Synthetic", "Bidi", "Ma'ali", "Store No", "Rounding probe", "ثنائية", "التقريب"):
        assert word not in text
    assert not any(ch in text for ch in "‏⁧⁩")
    assert "frappe" not in text.lower() and "erpnext" not in text.lower()


@pytest.mark.parametrize("country,registered", REGISTERED)
def test_amounts_are_exact_text_and_references_resolve(country, registered):
    month = sample_month(plan(country, registered))
    customers = {c["id"] for c in month["customers"]}
    suppliers = {s["id"] for s in month["suppliers"]}
    items = {i["id"]: i for i in month["items"]}
    ids = [doc["id"] for _, doc in every_document(month)]
    assert len(ids) == len(set(ids))
    start, end = month["period"]
    for kind, doc in every_document(month):
        assert start <= doc["date"] <= end
        assert doc["party"] in (suppliers if kind.startswith("purchase") else customers)
        assert doc.get("due_date", doc["date"]) >= doc["date"]
        if kind == "payment":
            assert doc["lines"] == [] and isinstance(doc["amount"], str) and Decimal(doc["amount"]) > 0
            continue
        assert doc["lines"]
        for line in doc["lines"]:
            assert line["item"] in items
            for key in ("quantity", "unit_price"):
                value = line[key]
                assert isinstance(value, str) and Decimal(value) > 0 and Decimal(value).as_tuple().exponent >= -2


def test_bills_are_at_cost_and_orders_at_selling_price():
    month = sample_month(plan("AE"))
    items = {i["id"]: i for i in month["items"]}
    for kind, price in (("purchase_invoice", "cost_price"), ("purchase_order", "cost_price"), ("sales_order", "selling_price")):
        for doc in month["documents"][kind]:
            assert all(ln["unit_price"] == items[ln["item"]][price] for ln in doc["lines"])


@pytest.mark.parametrize("country,registered", REGISTERED)
def test_payments_match_their_invoice(country, registered):
    month = sample_month(plan(country, registered))
    invoices = {i["id"]: i for i in month["documents"]["sales_invoice"]}
    rate = month["tax"]["rate"]
    paid = []
    for payment in month["documents"]["payment"]:
        invoice = invoices[payment["against"]]
        assert payment["party"] == invoice["party"] and payment["date"] >= invoice["date"]
        amount = Decimal(payment["amount"])
        if amount == total(invoice, rate):
            assert amount == total(invoice, rate, per_line=True)  # the simulator leaves no cent open
            paid.append("full")
        else:
            assert 0 < amount < total(invoice, rate)
            paid.append("part")
    assert sorted(paid) == ["full", "part"]


def test_prices_that_include_vat_are_not_taxed_twice():
    month = sample_month(plan("AE", answers={"q_prices_include_vat": True}))
    invoices = {i["id"]: i for i in month["documents"]["sales_invoice"]}
    assert any(Decimal(p["amount"]) == total(invoices[p["against"]], "0") for p in month["documents"]["payment"])


@pytest.mark.parametrize("country,registered", REGISTERED)
@pytest.mark.parametrize("sales,purchase", [(75000, 50000), (1000, 250)])
def test_orders_just_above_and_below_each_limit(country, registered, sales, purchase):
    month = sample_month(plan(country, registered, {"q_sales_order_threshold": sales, "q_po_threshold": purchase}))
    rate = month["tax"]["rate"]
    price = {i["id"]: Decimal(i["selling_price"]) for i in month["items"]}
    step = price["ITEM-008"] * (1 + Decimal(rate)) + 2  # the cheapest item used to top up
    plain = [o for o in special_orders(month, country) if "discount_percent" not in o]
    for orders, limit in ((plain, sales), (month["documents"]["purchase_order"], purchase)):
        assert all(ln["item"] != "ITEM-013" for o in orders for ln in o["lines"])
        totals = sorted(total(o, rate) for o in orders)
        assert len(totals) == 2
        assert limit - step < totals[0] < limit < totals[1] < limit + step
        assert sorted(total(o, rate, per_line=True) for o in orders)[0] < limit
        assert all(total(o, rate, per_line=True) != limit for o in orders)


def test_changing_the_limits_moves_only_the_special_orders():
    base = sample_month(plan("AE"))
    moved = sample_month(plan("AE", answers={"q_sales_order_threshold": 75000, "q_po_threshold": 50000}))
    assert special_orders(base) != special_orders(moved)
    assert base["documents"]["purchase_order"] != moved["documents"]["purchase_order"]
    for key in ("sales_invoice", "purchase_invoice", "payment"):
        assert base["documents"][key] == moved["documents"][key]


@pytest.mark.parametrize("limit", [5, 10])
def test_one_order_above_the_discount_rule(limit):
    month = sample_month(plan("AE", answers={"q_discount_threshold": limit}))
    discounted = [o for o in month["documents"]["sales_order"] if "discount_percent" in o]
    assert [o["discount_percent"] for o in discounted] == [str(limit + 1)]
    assert discounted[0]["id"] not in {i.get("against") for i in month["documents"]["sales_invoice"]}


def test_branches_and_payment_terms_come_from_the_plan():
    month = sample_month(plan("AE", branches=3, answers={"q_customer_terms": 60}))
    assert {d["branch"] for d in month["documents"]["sales_order"]} == {"hq", "branch_2", "branch_3"}
    assert {c["payment_terms_days"] for c in month["customers"]} == {60}


@pytest.mark.parametrize("blueprint", [{"company": {"country": "KW"}}, {"company": {}}, {}])
def test_an_unknown_country_is_refused(blueprint):
    with pytest.raises(ValueError, match="AE, SA, EG or QA"):
        sample_month(blueprint)
