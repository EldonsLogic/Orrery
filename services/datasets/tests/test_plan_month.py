"""QA-009: the sample month made from an approved plan (services/datasets/plan_month.py)."""
import copy
import datetime as dt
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

from services.datasets import plan_stock  # noqa: E402
from services.datasets.loader import load_market  # noqa: E402
from services.datasets.plan_month import _Month, sample_month  # noqa: E402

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
    """The document total with tax, rounded once per document (dataset rule) or per line (a site set to round each line)."""
    nets = [Decimal(ln["quantity"]) * Decimal(ln["unit_price"]) for ln in doc["lines"]]
    taxed = nets if per_line else [sum(nets)]
    return sum(nets) + sum((n * Decimal(rate)).quantize(CENT, ROUND_HALF_UP) for n in taxed)


def dataset_ids(country):
    return {o["id"] for o in load_market(country)["sales_orders"]}


def special_orders(month, country="AE"):
    return [o for o in month["documents"]["sales_order"] if o["id"] not in dataset_ids(country)]


def special_purchases(month):
    return [o for o in month["documents"]["purchase_order"] if "made_up" not in o]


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
    for word in ("Sample", "تجريبي", "Synthetic", "Bidi", "Ma'ali", "Store No", "Rounding probe", "ثنائية", "التقريب"):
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
        assert doc["party"] in (suppliers if kind.startswith("purchase") or doc.get("payment_type") == "pay" else customers)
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
    invoices = {i["id"]: i for kind in ("sales_invoice", "purchase_invoice") for i in month["documents"][kind]}
    rate = month["tax"]["rate"]
    paid = []
    for payment in month["documents"]["payment"]:
        invoice = invoices[payment["against"]]
        assert payment["payment_type"] == ("pay" if payment["against"].startswith("BILL") else "receive")
        assert payment["party"] == invoice["party"] and payment["date"] >= invoice["date"]
        amount = Decimal(payment["amount"])
        if amount == total(invoice, rate):
            assert amount == total(invoice, rate, per_line=True)  # no cent stays open, whichever way VAT is rounded
            paid.append("full")
        else:
            assert 0 < amount < total(invoice, rate)
            paid.append("part")
    assert sorted(paid) == ["full", "full", "part"]   # two from customers, one to a supplier


@pytest.mark.parametrize("inside", [False, True])
@pytest.mark.parametrize("currency,coin", [("KWD", "0.001"), ("BHD", "0.001"), ("OMR", "0.001"), ("JOD", "0.001"), ("USD", "0.01")])
@pytest.mark.parametrize("country", ["AE", "SA", "EG"])
def test_a_payment_is_rounded_once_in_the_coins_of_the_plans_currency(country, currency, coin, inside):
    month = sample_month(plan(country, currency=currency, answers={"q_prices_include_vat": inside}))
    rate, amounts = Decimal(0) if inside else Decimal(RATE[country]), {p["id"]: p["amount"] for p in month["documents"]["payment"]}
    due = {}
    for doc in month["documents"]["sales_invoice"] + month["documents"]["purchase_invoice"]:
        net = sum(Decimal(ln["quantity"]) * Decimal(ln["unit_price"]) for ln in doc["lines"])
        due[doc["id"]] = net + (net * rate).quantize(Decimal(coin), ROUND_HALF_UP)
    assert {len(n.split(".")[1]) for n in amounts.values()} == {len(coin.split(".")[1])}
    assert (Decimal(amounts["PAY-0002"]), Decimal(amounts["PAY-0003"])) == (due["INV-0004"], due["BILL-0001"])   # paid in full, to the last coin
    assert 0 < Decimal(amounts["PAY-0001"]) < due["INV-0003"]


@pytest.mark.parametrize("currency,half,up", [("SAR", "0.005", "0.01"), ("SAR", "2.345", "2.35"), ("KWD", "0.0005", "0.001"), ("KWD", "2.3445", "2.345")])
def test_half_a_coin_is_rounded_up(currency, half, up):
    """Away from zero, not to the even coin next to it."""
    assert _Month(load_market("SA"), plan("SA", currency=currency)).rounded(Decimal(half)) == Decimal(up)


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
    for orders, limit in ((plain, sales), (special_purchases(month), purchase)):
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


def days(doc):
    return (dt.date.fromisoformat(doc["due_date"]) - dt.date.fromisoformat(doc["date"])).days


def weekdays(month):
    return {dt.date.fromisoformat(d["date"]).strftime("%a") for _, d in every_document(month)}


@pytest.mark.parametrize("country", COUNTRIES)
def test_order_invoice_payment_chain_terms_and_working_days(country):
    month = sample_month(plan(country, country != "QA", answers={"q_customer_terms": 60, "q_supplier_terms": 45}))
    docs = month["documents"]
    orders = {o["id"]: o for o in docs["sales_order"]}
    for invoice in docs["sales_invoice"]:
        order = orders[invoice["against"]]
        assert order["party"] == invoice["party"] and order["date"] <= invoice["date"] and days(invoice) == 60
        assert {ln["item"] for ln in invoice["lines"]} <= {ln["item"] for ln in order["lines"]}
    assert {days(b) for b in docs["purchase_invoice"]} == {45}
    methods = {p["method"] for p in docs["payment"]}
    assert ("mada" in methods) == (country == "SA")
    [field] = [f for e in plan(country, country != "QA")["entities"] if e["id"] == "payment" for f in e["fields"] if f["id"] == "method"]
    assert methods <= {o["value"] for o in field["options"]}
    assert not weekdays(month) & ({"Sat", "Sun"} if country == "AE" else {"Fri", "Sat"})


def test_the_plans_own_week_wins_and_dates_stay_in_the_period():
    blueprint = plan("AE")
    blueprint["company"].setdefault("locale", {})["week"] = {"startDay": "sun", "weekendDays": ["thu", "fri", "sat"]}
    blueprint["approvals"] *= 2  # more limit orders, so some reach the last days of the month
    month = sample_month(blueprint)
    assert not weekdays(month) & {"Thu", "Fri", "Sat"}
    assert all(month["period"][0] <= d["date"] <= month["period"][1] for _, d in every_document(month))


@pytest.mark.parametrize("condition,found", [
    ({"op": "gte", "value": 5000}, 2), ({"op": "gt", "money": {"amount": "5000", "currency": "AED"}}, 2),
    ({"op": "gt", "money": {"amount": "5000", "currency": "USD"}}, 0), ({"op": "lt", "value": 5000}, 0)])
def test_every_way_a_plan_writes_a_limit(condition, found):
    blueprint = plan("AE")
    blueprint["approvals"] = blueprint["approvals"][:1]
    blueprint["approvals"][0]["conditions"] = [{"field": "total_amount", **condition}]
    assert len(special_orders(sample_month(blueprint))) == found


@pytest.mark.parametrize("value", ["5,000", "", None, "NaN", "Infinity", "1e999999"])
def test_an_unreadable_limit_names_its_rule(value):
    blueprint = plan("AE")
    blueprint["approvals"][0]["conditions"] = [{"field": "total_amount", "op": "gt", "value": value}]
    with pytest.raises(ValueError, match="large_sales_order_approval"):
        sample_month(blueprint)


def test_the_order_above_a_limit_is_at_least_one_above():
    month = sample_month(plan("SA", answers={"q_sales_order_threshold": 47000}))
    totals = [total(o, "0.15") for o in special_orders(month, "SA") if "discount_percent" not in o]
    assert max(totals) >= 47001


def test_limits_with_prices_that_include_vat():
    month = sample_month(plan("AE", answers={"q_prices_include_vat": True}))
    assert month["prices_include_vat"] is True and sample_month(plan("AE"))["prices_include_vat"] is False
    totals = sorted(total(o, "0") for o in special_orders(month) if "discount_percent" not in o)
    assert 49995 < totals[0] < 50000 < totals[1] < 50005


def test_arabic_plan_and_a_dropped_document_kind():
    blueprint = plan("AE")
    blueprint["company"]["languages"]["primary"] = "ar"
    blueprint["entities"] = [e for e in blueprint["entities"] if e["id"] != "payment"]
    month = sample_month(blueprint)
    assert month["documents"]["payment"] == [] and all(c["customer_name"] == c["name"]["ar"] for c in month["customers"])
    blueprint["company"]["languages"]["primary"] = "en"
    assert all(c["customer_name"] == c["name"]["en"] for c in sample_month(blueprint)["customers"])


@pytest.mark.parametrize("country,registered", REGISTERED)
def test_orders_differ_and_stay_within_the_customers_credit_limit(country, registered):
    month = sample_month(plan(country, registered))
    orders = month["documents"]["sales_order"]
    assert len({json.dumps([o["party"], o["lines"]]) for o in orders}) == len(orders)
    limits = {c["id"]: Decimal(c["credit_limit"]) for c in month["customers"]}
    assert all(total(o, month["tax"]["rate"]) <= limits[o["party"]] for o in orders)
    for pair in ([o for o in special_orders(month, country) if "discount_percent" not in o], special_purchases(month)):
        assert len({o["party"] for o in pair}) == 2


def test_qatar_parties_carry_no_vat_number():
    for country in COUNTRIES:
        month = sample_month(plan(country, False))
        assert any("vat_number" in r for r in month["customers"] + month["suppliers"]) == (country != "QA")


def levels(month):
    return {i["id"]: i["reorder_level"] for i in month["items"]}


@pytest.mark.parametrize("country", COUNTRIES)
def test_the_items_of_a_purchase_order_that_waits_have_a_round_reorder_level_just_above_what_is_left(country):
    """By hand: the opening stock, less the sales orders below the limits, plus the purchase orders below theirs, and the next round number.
    In Egypt the order brings so few pallets that a round number would keep them low, so that level is what is left. The others keep 20."""
    month = sample_month(plan(country, False, branches=2))
    [order] = [o for o in special_purchases(month) if total(o, "0") > 100000]
    left, later = dict.fromkeys(levels(month), 0), dict.fromkeys(levels(month), 0)   # later: more, once everything is approved
    for row in month["stock"]["opening"]:
        left[row["item"]] += int(row["quantity"])
    for sign, kind, limit in ((-1, "sales_order", 50000), (1, "purchase_order", 100000)):
        for doc in month["documents"][kind]:
            for ln in doc["lines"]:
                (left if total(doc, "0") <= limit and "discount_percent" not in doc else later)[ln["item"]] += sign * int(ln["quantity"])
    wanted = {ln["item"] for ln in order["lines"]}

    def round_number(n):
        step = 100 if n >= 1000 else 50 if n >= 500 else 10 if n >= 100 else 5
        return str((n // step + 1) * step)
    few = {i for i in wanted if later[i] <= 5}
    assert len(wanted) == 3 and few == ({"ITEM-012"} if country == "EG" else set())
    assert levels(month) == {i: "20" if i not in wanted else str(left[i]) if i in few else round_number(left[i]) for i in left}


@pytest.mark.parametrize("left,room,level", [
    (2098, 3188, 2100), (1198, 1307, 1200), (91, 71, 95), (104, 71, 110), (520, 400, 550), (2100, 500, 2200), (0, 20, 5),   # by size
    (2012, 88, 2050), (2012, 38, 2020), (2012, 8, 2015), (2012, 3, 2012), (91, 4, 91)])   # the next smaller step where the first goes too far
def test_a_reorder_level_is_round_and_stays_below_what_the_approval_brings(left, room, level):
    assert plan_stock._round_above(left, room) == level and left <= level < left + room


@pytest.mark.parametrize("country,branches,sales,purchase", [("AE", 50, 2000, 900), ("EG", 50, 5000, 10000), ("SA", 1, 50000, 10000)])
def test_with_other_limits_a_level_is_round_wherever_a_round_number_fits(country, branches, sales, purchase):
    """By hand: a level stays below what is left once the smallest waiting order of its item is approved, and every waiting sales order too.
    Where the sales orders take more than that order brings, the item stays low whatever its level, and the sales orders do not count."""
    month = sample_month(plan(country, False, {"q_sales_order_threshold": str(sales), "q_po_threshold": str(purchase)}, branches=branches))
    left, takes, brings = dict.fromkeys(levels(month), 0), dict.fromkeys(levels(month), 0), {}
    for row in month["stock"]["opening"]:
        left[row["item"]] += int(row["quantity"])
    for sign, kind, limit in ((-1, "sales_order", sales), (1, "purchase_order", purchase)):
        for doc in month["documents"][kind]:
            waits = total(doc, "0") > limit or "discount_percent" in doc
            for item in {ln["item"] for ln in doc["lines"]}:
                pieces = sum(int(ln["quantity"]) for ln in doc["lines"] if ln["item"] == item)
                if not waits:
                    left[item] += sign * pieces
                elif sign < 0:
                    takes[item] += pieces
                else:
                    brings.setdefault(item, []).append(pieces)
    assert brings and any(len(orders) > 1 or takes[item] for item, orders in brings.items())
    for item, orders in brings.items():
        room = min(orders) - takes[item] if min(orders) > takes[item] else min(orders)
        round_ones = [n for n in range(left[item] + 1, left[item] + room) if n % 5 == 0]
        assert int(levels(month)[item]) in (round_ones or [left[item]] if left[item] >= 0 else [20]), item


def test_reorder_levels_stay_as_they_are_where_no_purchase_order_waits_or_the_plan_has_no_stock_or_no_levels():
    twenty = {"20"}
    blueprint = plan("AE", branches=2)
    blueprint["approvals"] = [r for r in blueprint["approvals"] if r["appliesTo"]["entity"] != "purchase_order"]
    assert set(levels(sample_month(blueprint)).values()) == twenty
    blueprint = plan("AE", branches=2)
    blueprint["entities"] = [e for e in blueprint["entities"] if e["id"] not in ("stock_transfer", "delivery_note", "purchase_receipt")]
    assert set(levels(sample_month(blueprint)).values()) == twenty
    assert not any("reorder_level" in i for i in sample_month(plan("AE", answers={"q_reorder_levels": False}))["items"])


@pytest.mark.parametrize("op,waits", [("gt", False), ("gte", True)])
def test_an_order_of_exactly_the_limit_waits_only_when_the_rule_says_from_there_up(op, waits, monkeypatch):
    """SO-0006 is the only order of the dataset with ITEM-010. While it waits, its pieces are not taken off the level (here not rounded)."""
    monkeypatch.setattr(plan_stock, "STEPS", ())
    blueprint = plan("AE", False, branches=2)
    exact = total(next(o for o in sample_month(blueprint)["documents"]["sales_order"] if o["id"] == "SO-0006"), "0")

    def level(limit):
        blueprint["approvals"][0]["conditions"] = [{"field": "total_amount", "op": op, "value": str(limit)}]
        month = sample_month(blueprint)
        below = [o for o in special_orders(month) if "discount_percent" not in o and total(o, "0") < limit]   # it follows the limit
        return int(levels(month)["ITEM-010"]) + sum(int(ln["quantity"]) for o in below for ln in o["lines"] if ln["item"] == "ITEM-010")
    assert level(exact) - level(exact + 1) == (12 if waits else 0)
