"""A made-up month for an approved plan (QA-009). One pure function: no clock, no random, no network.

Records and base documents come from the country's synthetic dataset. The plan decides the record fields, currency,
VAT registration, payment terms, branches and the approval limits. The VAT rate is the dataset's config value.
"""
from __future__ import annotations

import datetime as dt
import re
from decimal import ROUND_DOWN, ROUND_HALF_UP, ROUND_UP, Decimal

from .loader import load_market
from .money import d, s
from .names import MARKETS
from .plan_bank import PAID_ON, sample_bank, supplier_payment
from .plan_stock import order_bills, reorder_levels, sample_records, sample_stock

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKEND = {"AE": ("sat", "sun")}  # the others rest on Friday and Saturday (services/blueprint/validator/defaults.py)
LARGEST_LIMIT = Decimal("1e15")  # the contract's typed money holds 15 digits
PERIOD = ("2026-10-01", "2026-10-31")
THREE_DECIMALS = ("KWD", "BHD", "OMR", "JOD")   # the books of the practice company know no other currency with three
COUNTRIES = ("AE", "SA", "EG", "QA")
# Stand-ins for the dataset's edge-case customers (very long, punctuation, control characters, digits).
NORMAL_NAMES = (
    ("واحة المدينة للتجارة", "City Oasis Trading"), ("ركن الجودة للتموين", "Quality Corner Supplies"),
    ("دار الوفاء للتوزيع", "Dar Al Wafa Distribution"), ("مرسى الخليج للمواد الغذائية", "Gulf Harbour Foods"),
)
# The dataset's individual is "<name> Sample" (in Arabic it reads "the Trial"); a shop name is no real person's name.
INDIVIDUAL_NAME = ("بقالة النافذة الزرقاء", "Blue Window Grocery")
# The dataset's second order repeats the first once its discount is dropped, so it and its invoice get another quantity.
QUANTITIES = {"SO-0002": 12, "INV-0002": 12}
RENAMED_ITEMS = {"ITEM-013": ("علبة دبابيس تدبيس", "Box of staples")}  # the dataset calls it a rounding probe
# (date, supplier, ((item, quantity), ...)) - the dataset has no supplier bills.
BILLS = (
    ("2026-10-03", "SUP-001", (("ITEM-002", 20), ("ITEM-003", 30))),
    ("2026-10-11", "SUP-002", (("ITEM-005", 24), ("ITEM-004", 60), ("ITEM-001", 100))),
    ("2026-10-19", "SUP-004", (("ITEM-008", 200), ("ITEM-009", 40))),
)


def _value(value):
    return format(value, "f")


def _plus(date: str, days: int) -> str:
    return (dt.date.fromisoformat(date) + dt.timedelta(days=days)).isoformat()


def _workday(date: str, weekend) -> str:
    """The date, or the next working day of that week; the one before it when the next falls after the period."""
    day, step = date, 1
    while DAYS[dt.date.fromisoformat(day).weekday()] in weekend:
        day = _plus(day, step)
        if day > PERIOD[1]:
            day, step = date, -1
    return day


def _limit(rule: dict, value) -> Decimal:
    try:
        limit = d(value)
    except ArithmeticError:
        limit = None
    if limit is None or not limit.is_finite() or abs(limit) >= LARGEST_LIMIT:
        raise ValueError(f"approval rule {rule.get('id')!r}: the limit {value!r} is not a usable number")
    return limit


def _country(blueprint: dict) -> str:
    code = (blueprint.get("company") or {}).get("country")
    if code not in COUNTRIES:
        raise ValueError(f"no sample month for country {code!r}: the plan must be for AE, SA, EG or QA")
    return code


def _record(ident: str, names: tuple, fields: dict, values: dict) -> dict:
    """id and both names, then each value whose field the plan has; a select value the plan lacks falls to its default."""
    out = {"id": ident, "name": {"ar": names[0], "en": names[1]}}
    for name, value in values.items():
        field = fields.get(name)
        if field is None or value is None:
            continue
        if field["type"] == "select":
            options = [o["value"] for o in field.get("options", [])]
            if value not in options:
                value = field.get("default", options[0] if options else None)
        out[name] = value
    return out


def _parties(market: dict, kind: str, fields: dict, language: str) -> list:
    code = market["meta"]["market"]
    spare = iter(NORMAL_NAMES)
    taxed = d(market["config"]["vat"]["rate_percent"]) > 0  # no VAT number where the country has no VAT
    terms = fields.get("payment_terms_days", {}).get("default")
    out = []
    for row in market[f"{kind}s"]:
        names, email = (row["name_ar"], row["name_en"]), row["email"]
        individual = row.get("customer_type") == "individual"
        if individual or row.get("edge_cases"):
            ar, en = INDIVIDUAL_NAME if individual else next(spare)
            names = (ar, en) if individual else (MARKETS[code]["legal_ar"].format(ar), MARKETS[code]["legal_en"].format(en))
            email = f"accounts@{en.lower().replace(' ', '-')}.example.com"
        cr = row.get("cr_number")
        out.append(_record(row["code"], names, fields, {
            f"{kind}_code": row["code"], f"{kind}_name": names[0 if language == "ar" else 1],
            f"{kind}_type": row.get(f"{kind}_type"), "customer_group": row.get("customer_group"),
            "vat_number": row.get("vat_number") if taxed else None, "cr_number": re.sub(r"^[A-Z]+-", "", cr) if cr else None,  # the plan allows 10
            "phone": row["phone"], "email": email, "city": row[f"city_{language}"],
            "payment_terms_days": row["payment_terms_days"] if terms is None else terms,
            "credit_limit": row.get("credit_limit"), "disabled": False,
        }))
    return out


def _items(market: dict, fields: dict, language: str, registered: bool, selling: dict) -> list:
    out = []
    for row in market["items"]:
        names = RENAMED_ITEMS.get(row["code"], (row["name_ar"], row["name_en"]))
        out.append(_record(row["code"], names, fields, {
            "item_code": row["code"], "item_name": names[0 if language == "ar" else 1], "item_group": row["item_group"],
            "unit": row["unit"], "barcode": row["barcode"], "cost_price": s(d(row["cost_price"])),
            "selling_price": s(selling[row["code"]]), "vat_rate": row["vat_rate_percent"] if registered else None,
            "reorder_level": str(row["reorder_level"]), "disabled": False,
        }))
    return out


class _Month:
    """The values every document needs; one per call."""

    def __init__(self, market: dict, blueprint: dict):
        self.entities = {e["id"]: {f["id"]: f for f in e["fields"]} for e in blueprint.get("entities", [])}
        company = blueprint.get("company") or {}
        week = (company.get("locale") or {}).get("week") or {}
        self.weekend = week.get("weekendDays", WEEKEND.get(market["meta"]["market"], ("fri", "sat")))
        language = (company.get("languages") or {}).get("primary", "en")
        language = language if language in ("ar", "en") else "en"
        vat = (blueprint.get("compliance") or {}).get("vat") or {}
        configured = d(market["config"]["vat"]["rate_percent"])
        self.rate_percent = configured if vat.get("registered") else Decimal(0)
        self.included = bool(vat.get("pricesIncludeVat"))
        self.currency = (company.get("locale") or {}).get("currency") or market["meta"]["currency"]
        self.coin = Decimal("0.001" if self.currency in THREE_DECIMALS else "0.01")
        self.customers = _parties(market, "customer", self.entities.get("customer", {}), language)
        self.suppliers = _parties(market, "supplier", self.entities.get("supplier", {}), language)
        rates = next(p for p in market["price_lists"] if p["is_default"])["rates"]
        self.selling = {i["code"]: d(rates[i["code"]]) for i in market["items"]}
        self.cost = {i["code"]: d(i["cost_price"]) for i in market["items"]}
        self.items = _items(market, self.entities.get("item", {}), language, self.rate_percent > 0, self.selling)
        self.terms = {r["code"]: r["payment_terms_days"] for r in market["customers"] + market["suppliers"]}
        self.terms.update({r["id"]: r["payment_terms_days"]  # the plan's default, where it has one
                           for r in self.customers + self.suppliers if "payment_terms_days" in r})

    def total(self, lines: list) -> Decimal:
        """With VAT, rounded once for the whole document, as the books do it."""
        net = sum((d(ln["quantity"]) * d(ln["unit_price"]) for ln in lines), Decimal(0))
        return self.rounded(net * (1 + (Decimal(0) if self.included else self.rate_percent) / 100))

    def rounded(self, amount: Decimal) -> Decimal:
        """In the smallest coin of the plan's currency, half away from zero."""
        return amount.quantize(self.coin, ROUND_HALF_UP)

    def document(self, kind: str, ident: str, date: str, party: str, lines, index: int, **more) -> dict:
        prices = self.cost if kind.startswith("purchase") else self.selling
        doc = {"id": ident, "date": _workday(date, self.weekend), "party": party,
               "lines": [{"item": item, "quantity": str(qty), "unit_price": s(prices[item])} for item, qty in lines], **more}
        for name in ("branch", "warehouse"):  # the plan's own places, taken in turn
            options = self.entities.get(kind, {}).get(name, {}).get("options")
            if options:
                doc[name] = options[index % len(options)]["value"]
        if kind.endswith("_invoice"):
            doc["due_date"] = _plus(doc["date"], self.terms[party])  # the terms exactly, weekend or not
        return doc

    def near(self, prices: dict, limit: Decimal, above: bool):
        """(item, quantity) lines whose total with tax is just under the limit, or at least one unit above it;
        None when no listed item is cheap enough to stay below it."""
        rate = Decimal(0) if self.included else self.rate_percent / 100
        ranked = sorted((c for c in prices if c not in RENAMED_ITEMS), key=lambda code: (-prices[code], code))
        big, middle, small = ranked[0], ranked[len(ranked) // 2], ranked[-1]
        rest = (limit + (1 if above else -1)) / (1 + rate)
        quantities = {}
        for item, share in ((big, Decimal("0.7")), (middle, Decimal("0.8"))):
            quantities[item] = int((max(rest, 0) * share / prices[item]).to_integral_value(ROUND_DOWN))
            rest -= quantities[item] * prices[item]
        quantities[small] = int((max(rest, 0) / prices[small]).to_integral_value(ROUND_DOWN))

        def total():
            return self.total([{"quantity": str(q), "unit_price": s(prices[i])} for i, q in quantities.items() if q])

        if above:
            while total() < limit + 1:
                quantities[small] += 1
        return [(item, qty) for item, qty in quantities.items() if qty] or None


def _limit_orders(month: _Month, approvals: list, orders: list, purchases: list) -> list:
    """One order each side of every total limit, and one order above every discount limit. Returns the total limits: (entity, op, limit)."""
    limits = []
    for rule in approvals:
        entity = (rule.get("appliesTo") or {}).get("entity")
        if entity not in ("sales_order", "purchase_order") or entity not in month.entities:
            continue
        sales = entity == "sales_order"
        docs, parties, prefix = (orders, month.customers, "SO") if sales else (purchases, month.suppliers, "PO")
        prices = month.selling if sales else month.cost

        def add(lines, other=0, **more):
            number = len(docs) + 1
            party = parties[((3 if sales else 1) - other) % len(parties)]["id"]  # a pair goes to two parties
            docs.append(month.document(entity, f"{prefix}-{number:04d}", f"2026-10-{26 + number % 4}", party, lines,
                                       number - 1, **more))

        for condition in rule.get("conditions") or []:
            field = condition.get("field")
            if condition.get("op") not in ("gt", "gte") or field not in ("total_amount", "discount_percent"):
                continue
            typed = condition.get("money")  # in another currency it never holds for these orders (ADR-0084)
            if typed and typed.get("currency") != month.currency:
                continue
            limit = _limit(rule, typed.get("amount") if typed else condition.get("value"))
            if field == "total_amount":
                limits.append((entity, condition["op"], limit))
                for other, above in enumerate((True, False)):
                    lines = month.near(prices, limit, above)
                    if lines:
                        add(lines, other)
            elif sales and limit < 100:
                add([("ITEM-001", 20), ("ITEM-004", 10)], discount_percent=_value(min(limit + 1, Decimal(100))))
    return limits


def _cover_credit(month: _Month, orders: list) -> None:
    """No customer's order is above their credit limit: a smaller limit goes up to the next thousand."""
    largest = {}
    for order in orders:
        largest[order["party"]] = max(largest.get(order["party"], 0), month.total(order["lines"]))
    for customer in month.customers:
        top = largest.get(customer["id"], 0)
        if "credit_limit" in customer and d(customer["credit_limit"]) < top:
            customer["credit_limit"] = s((top / 1000).to_integral_value(ROUND_UP) * 1000)


def sample_month(blueprint: dict) -> dict:
    """The sample month for an approved plan. The same plan gives the same result; the plan is only read."""
    code = _country(blueprint)
    market = load_market(code)
    month = _Month(market, blueprint)

    # Base documents. Line and document discounts are left out: the only discounted order is the discount rule's.
    def lines(row):
        return [(ln["item"], QUANTITIES.get(row["id"], ln["quantity"])) for ln in row["lines"]]

    orders = [month.document("sales_order", o["id"], o["order_date"], o["customer"], lines(o), n)
              for n, o in enumerate(market["sales_orders"])]
    delivered = {n["id"]: n["sales_order"] for n in market["delivery_notes"]}
    invoices = [month.document("sales_invoice", i["id"], i["invoice_date"], i["customer"], lines(i), n,
                               against=delivered[i["delivery_note"]])
                for n, i in enumerate(market["sales_invoices"])]

    bills = [month.document("purchase_invoice", f"BILL-{n:04d}", date, supplier, rows, n - 1,
                            supplier_invoice_number=f"{supplier}-{1000 + n}")
             for n, (date, supplier, rows) in enumerate(BILLS, 1)]

    billed = {i["id"]: i for i in invoices}
    originals = {i["id"]: d(i["expected"]["total"]) for i in market["sales_invoices"]}
    payments, methods = [], {o["value"] for o in month.entities.get("payment", {}).get("method", {}).get("options", [])}
    for n, p in enumerate(market["payments"]):
        total = month.total(billed[p["sales_invoice"]]["lines"])
        share = min(d(p["amount"]) / originals[p["sales_invoice"]], Decimal(1))  # part paid stays part paid
        payments.append({"id": p["id"], "date": _workday(p["posting_date"], month.weekend), "party": p["customer"], "lines": [],
                         "against": p["sales_invoice"], "amount": _value(month.rounded(total * share)), "payment_type": "receive",
                         "method": p["method"] if not methods or p["method"] in methods else "cheque",
                         "bank_reference": p["bank_reference"]})
    if "purchase_invoice" in month.entities:
        payments.append(supplier_payment(f"PAY-{len(payments) + 1:04d}", bills[0], _value(month.total(bills[0]["lines"])),
                                         _workday(PAID_ON, month.weekend), f"SYN-{code}-{len(payments) + 1:04d}"))

    purchases = []
    limits = _limit_orders(month, blueprint.get("approvals") or [], orders, purchases)
    order_bills(month, bills, purchases)
    _cover_credit(month, orders)

    documents = {"sales_order": orders, "sales_invoice": invoices, "purchase_invoice": bills, "payment": payments,
                 "purchase_order": purchases}
    documents = {kind: docs if kind in month.entities else [] for kind, docs in documents.items()}
    rate = month.rate_percent / 100
    stock = sample_stock(month.entities, market, documents)
    if stock:
        reorder_levels(month, limits, documents, stock)
    more = {"stock": stock, "bank": sample_bank(month.entities, code),
            "records": sample_records(month, market, documents)}
    return {"period": list(PERIOD), "currency": month.currency, "prices_include_vat": month.included,
            "tax": {"code": "VAT" if rate else "ZERO", "rate": _value(rate) if rate else "0"},
            "customers": month.customers, "suppliers": month.suppliers, "items": month.items, "documents": documents,
            **{part: made for part, made in more.items() if made}}   # a part the plan does not have is absent
