"""A made-up month for an approved plan (QA-009). One pure function: no clock, no random, no network.

Records and base documents come from the country's synthetic dataset. The plan decides the record fields, currency,
VAT registration, payment terms, branches and the approval limits. The VAT rate is the dataset's config value.
"""
from __future__ import annotations

import datetime as dt
import re
from decimal import ROUND_DOWN, Decimal

from .loader import load_market
from .money import compute_totals, d, s
from .names import MARKETS

PERIOD = ("2026-10-01", "2026-10-31")
COUNTRIES = ("AE", "SA", "EG", "QA")
# Stand-ins for the dataset's edge-case customers (very long, punctuation, control characters, digits).
NORMAL_NAMES = (
    ("واحة المدينة للتجارة", "City Oasis Trading"), ("ركن الجودة للتموين", "Quality Corner Supplies"),
    ("دار الوفاء للتوزيع", "Al Wafa Distribution"), ("مرسى الخليج للمواد الغذائية", "Gulf Harbour Foods"),
)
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


def _country(blueprint: dict) -> str:
    code = (blueprint.get("company") or {}).get("country") or (blueprint.get("compliance") or {}).get("country")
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
    terms = fields.get("payment_terms_days", {}).get("default")
    out = []
    for row in market[f"{kind}s"]:
        names, email = (row["name_ar"], row["name_en"]), row["email"]
        if row.get("edge_cases"):
            ar, en = next(spare)
            names = (MARKETS[code]["legal_ar"].format(ar), MARKETS[code]["legal_en"].format(en))
            email = f"accounts@{en.lower().replace(' ', '-')}.example.com"
        cr = row.get("cr_number")
        out.append(_record(row["code"], names, fields, {
            f"{kind}_code": row["code"], f"{kind}_name": names[0 if language == "ar" else 1],
            f"{kind}_type": row.get(f"{kind}_type"), "customer_group": row.get("customer_group"),
            "vat_number": row.get("vat_number"), "cr_number": re.sub(r"^[A-Z]+-", "", cr) if cr else None,  # the plan allows 10
            "phone": row["phone"], "email": email, "city": row[f"city_{language}"],
            "payment_terms_days": row["payment_terms_days"] if terms is None else terms,
            "credit_limit": row.get("credit_limit"), "disabled": False,
        }))
    return out


def _items(market: dict, fields: dict, language: str, registered: bool) -> list:
    rates = next(p for p in market["price_lists"] if p["is_default"])["rates"]
    out = []
    for row in market["items"]:
        names = RENAMED_ITEMS.get(row["code"], (row["name_ar"], row["name_en"]))
        out.append(_record(row["code"], names, fields, {
            "item_code": row["code"], "item_name": names[0 if language == "ar" else 1], "item_group": row["item_group"],
            "unit": row["unit"], "barcode": row["barcode"], "cost_price": s(d(row["cost_price"])),
            "selling_price": s(d(rates[row["code"]])), "vat_rate": row["vat_rate_percent"] if registered else None,
            "reorder_level": str(row["reorder_level"]), "disabled": False,
        }))
    return out


class _Month:
    """The values every document needs; one per call."""

    def __init__(self, market: dict, blueprint: dict):
        self.entities = {e["id"]: {f["id"]: f for f in e["fields"]} for e in blueprint.get("entities", [])}
        company = blueprint.get("company") or {}
        language = (company.get("languages") or {}).get("primary", "en")
        language = language if language in ("ar", "en") else "en"
        vat = (blueprint.get("compliance") or {}).get("vat") or {}
        configured = d(market["config"]["vat"]["rate_percent"])
        self.rate_percent = configured if vat.get("registered") else Decimal(0)
        self.included = bool(vat.get("pricesIncludeVat"))
        self.currency = (company.get("locale") or {}).get("currency") or market["meta"]["currency"]
        self.customers = _parties(market, "customer", self.entities.get("customer", {}), language)
        self.suppliers = _parties(market, "supplier", self.entities.get("supplier", {}), language)
        self.items = _items(market, self.entities.get("item", {}), language, self.rate_percent > 0)
        rates = next(p for p in market["price_lists"] if p["is_default"])["rates"]
        self.selling = {i["code"]: d(rates[i["code"]]) for i in market["items"]}
        self.cost = {i["code"]: d(i["cost_price"]) for i in market["items"]}
        self.terms = {r["code"]: r["payment_terms_days"] for r in market["customers"] + market["suppliers"]}
        for kind, rows in (("customer", self.customers), ("supplier", self.suppliers)):
            default = self.entities.get(kind, {}).get("payment_terms_days", {}).get("default")
            if default is not None:
                self.terms.update({r["id"]: default for r in rows})

    def total(self, lines: list) -> Decimal:
        rate = Decimal(0) if self.included else self.rate_percent
        return Decimal(compute_totals([(ln["quantity"], ln["unit_price"], "0") for ln in lines], "0", rate)["total"])

    def document(self, kind: str, ident: str, date: str, party: str, lines, index: int, **more) -> dict:
        prices = self.cost if kind.startswith("purchase") else self.selling
        doc = {"id": ident, "date": date, "party": party,
               "lines": [{"item": item, "quantity": str(qty), "unit_price": s(prices[item])} for item, qty in lines], **more}
        for name in ("branch", "warehouse"):  # the plan's own places, taken in turn
            options = self.entities.get(kind, {}).get(name, {}).get("options")
            if options:
                doc[name] = options[index % len(options)]["value"]
        return doc

    def near(self, prices: dict, limit: Decimal, above: bool):
        """(item, quantity) lines whose total with tax is one unit or a little more on the asked side of the limit;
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
            while total() <= limit:
                quantities[small] += 1
        else:
            while total() >= limit and quantities[small]:
                quantities[small] -= 1
        lines = [(item, qty) for item, qty in quantities.items() if qty]
        return lines if lines and (above or total() < limit) else None


def _limit_orders(month: _Month, approvals: list, orders: list, purchases: list) -> None:
    """One order each side of every total limit, and one order above every discount limit."""
    for rule in approvals:
        entity = (rule.get("appliesTo") or {}).get("entity")
        if entity not in ("sales_order", "purchase_order") or entity not in month.entities:
            continue
        sales = entity == "sales_order"
        docs, parties, prefix = (orders, month.customers, "SO") if sales else (purchases, month.suppliers, "PO")
        prices = month.selling if sales else month.cost

        def add(lines, **more):
            number = len(docs) + 1
            party = parties[(3 if sales else 1) % len(parties)]["id"]
            docs.append(month.document(entity, f"{prefix}-{number:04d}", f"2026-10-{27 + number % 4}", party, lines,
                                       number - 1, **more))

        for condition in rule.get("conditions") or []:
            if condition.get("op") not in ("gt", "gte"):
                continue
            limit = d(condition["value"])
            if condition.get("field") == "total_amount":
                for above in (True, False):
                    lines = month.near(prices, limit, above)
                    if lines:
                        add(lines)
            elif condition.get("field") == "discount_percent" and sales and limit < 100:
                add([("ITEM-001", 20), ("ITEM-004", 10)], discount_percent=_value(min(limit + 1, Decimal(100))))


def sample_month(blueprint: dict) -> dict:
    """The sample month for an approved plan. The same plan gives the same result; the plan is only read."""
    code = _country(blueprint)
    market = load_market(code)
    month = _Month(market, blueprint)

    # Base documents. Line and document discounts are left out: the only discounted order is the discount rule's.
    def lines(row):
        return [(ln["item"], ln["quantity"]) for ln in row["lines"]]

    orders = [month.document("sales_order", o["id"], o["order_date"], o["customer"], lines(o), n)
              for n, o in enumerate(market["sales_orders"])]
    delivered = {n["id"]: n["sales_order"] for n in market["delivery_notes"]}
    invoices = [month.document("sales_invoice", i["id"], i["invoice_date"], i["customer"], lines(i), n,
                               due_date=_plus(i["invoice_date"], month.terms[i["customer"]]),
                               against=delivered[i["delivery_note"]])
                for n, i in enumerate(market["sales_invoices"])]

    bills = [month.document("purchase_invoice", f"BILL-{n:04d}", date, supplier, rows, n - 1,
                            due_date=_plus(date, month.terms[supplier]),
                            supplier_invoice_number=f"{supplier}-{1000 + n}")
             for n, (date, supplier, rows) in enumerate(BILLS, 1)]

    billed = {i["id"]: i for i in invoices}
    originals = {i["id"]: d(i["expected"]["total"]) for i in market["sales_invoices"]}
    payments = []
    for n, p in enumerate(market["payments"]):
        total = month.total(billed[p["sales_invoice"]]["lines"])
        share = min(d(p["amount"]) / originals[p["sales_invoice"]], Decimal(1))  # part paid stays part paid
        payments.append({"id": p["id"], "date": p["posting_date"], "party": p["customer"], "lines": [],
                         "against": p["sales_invoice"], "amount": s(total * share), "payment_type": "receive",
                         "method": p["method"] if code == "SA" or p["method"] != "mada" else "cheque",
                         "bank_reference": p["bank_reference"]})

    purchases = []
    _limit_orders(month, blueprint.get("approvals") or [], orders, purchases)

    documents = {"sales_order": orders, "sales_invoice": invoices, "purchase_invoice": bills, "payment": payments,
                 "purchase_order": purchases}
    documents = {kind: docs if kind in month.entities else [] for kind, docs in documents.items()}
    rate = month.rate_percent / 100
    return {"period": list(PERIOD), "currency": month.currency,
            "tax": {"code": "VAT" if rate else "ZERO", "rate": _value(rate) if rate else "0"},
            "customers": month.customers, "suppliers": month.suppliers, "items": month.items, "documents": documents}
