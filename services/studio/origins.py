"""Where each line of the draft plan came from (WEB-062): the owner's own words, or a usual setting nobody confirmed yet.

The value on a line is read from the Blueprint itself, never from the answer, so the list cannot claim something the
plan does not hold: an answer the plan does not show is marked for a person. Read only; the Blueprint and its digest
are not touched. Pure code: no model call, no network."""
from __future__ import annotations

from instantiate import vat_applies  # apphost has put services/discovery/templates on the path

from .talk import _show, _unsendable, sendable

# said: from the owner's words. assumed: a usual setting, to be confirmed. held: the owner said something the plan does
# not hold, or nobody knows whether the company is registered for VAT or whether its country has none, so a person must act.
# missing: nobody has given it and there is no usual setting.
STATUSES = ("said", "assumed", "held", "missing")


def _find(items: list, ident: str) -> dict:
    return next((x for x in items if x["id"] == ident), {})


def _has(entity: str, field: str = None):
    def read(bp):
        found = _find(bp["entities"], entity)
        return bool(_find(found.get("fields", []), field) if field and found else found)
    return read


def _default(entity: str, field: str):
    return lambda bp: _find(_find(bp["entities"], entity).get("fields", []), field).get("default")


def _limit(approval: str, field: str):
    return lambda bp: next((c["value"] for c in _find(bp["approvals"], approval).get("conditions", [])
                            if c["field"] == field), None)


def _vat(key: str):
    return lambda bp: bp["compliance"]["vat"].get(key)


def _names(items: list) -> dict:
    """Names the plan itself holds, in both languages."""
    return {lang: " / ".join(x["labels"].get(lang) or x["labels"]["en"] for x in items) for lang in ("en", "ar")}


def _manager_scope(bp: dict) -> dict:
    places = _find(bp["roles"], "branch_sales_manager").get("scope", {}).get("values", [])
    return _names([x for x in bp["locations"] if x["id"] in places])


# question id -> the plan's value, in the form the interview uses; a dict of names is shown as it is
READ = {
    "q_company_name": lambda bp: {k: bp["company"]["legalName"][k] for k in ("en", "ar")},
    "q_sector": lambda bp: bp["company"].get("industry"),
    "q_country": lambda bp: bp["company"]["country"].lower(),
    "q_languages": lambda bp: [bp["company"]["languages"]["primary"], *bp["company"]["languages"].get("secondary", [])],
    "q_currency": lambda bp: bp["company"]["locale"].get("currency"),
    "q_cr_number": lambda bp: bp["company"].get("crNumber"),
    "q_size_band": lambda bp: bp["company"].get("sizeBand"),
    "q_branches": lambda bp: sum(x["kind"] == "branch" for x in bp["locations"]),
    "q_warehouses": lambda bp: _names([x for x in bp["locations"] if x["kind"] == "warehouse"]),
    "q_finance_department": lambda bp: bool(_find(bp["locations"], "dept_finance")),
    "q_roles": lambda bp: _names(bp["roles"]),
    "q_branch_manager_scope": _manager_scope,
    "q_sales_order_threshold": _limit("large_sales_order_approval", "total_amount"),
    "q_discount_threshold": _limit("discount_approval", "discount_percent"),
    "q_po_threshold": _limit("po_large_approval", "total_amount"),
    "q_sales_approver": lambda bp: _find(bp["approvals"], "large_sales_order_approval")["steps"][0]["approverRole"],
    "q_quotes": _has("sales_quote"),
    "q_delivery_notes": _has("delivery_note"),
    "q_credit_notes": _has("credit_note"),
    "q_customer_terms": _default("customer", "payment_terms_days"),
    "q_credit_limits": _has("customer", "credit_limit"),
    "q_purchase_orders": _has("purchase_order"),
    "q_goods_receipts": _has("purchase_receipt"),
    "q_supplier_terms": _default("supplier", "payment_terms_days"),
    "q_stock_tracking": lambda bp: any(c["id"] == "stock.ledger" for c in bp["components"]),
    "q_default_unit": _default("item", "unit"),
    "q_reorder_levels": _has("item", "reorder_level"),
    "q_stock_transfers": _has("stock_transfer"),
    "q_price_lists": _has("price_list"),
    "q_prices_include_vat": _vat("pricesIncludeVat"),
    "q_vat_registered": lambda bp: bp["compliance"]["vat"]["registered"],
    "q_vat_number": lambda bp: bp["company"].get("vatNumber"),
    "q_vat_filing": _vat("filingPeriod"),
    "q_einvoice_environment": lambda bp: bp["compliance"]["eInvoicing"].get("environment"),
    "q_hijri_display": lambda bp: bp["compliance"]["hijriDisplay"]["enabled"],
}
VAT_ONLY = ("q_prices_include_vat", "q_vat_number", "q_vat_filing")  # no such line for a company not registered for VAT
MONEY = ("q_sales_order_threshold", "q_po_threshold")
PERCENT = ("q_discount_threshold",)


def _text(q, value, bp: dict):
    """The plan's value in both languages, or None when the plan leaves it open."""
    if value is None or value == "":
        return None
    if isinstance(value, dict):
        return value
    currency = bp["company"]["locale"].get("currency") if q.id in MONEY else None
    unit = "%" if q.id in PERCENT else ""
    return {lang: (f"{currency}\u00a0" if currency else "") + _show(q, {q.id: value}, lang) + unit for lang in ("en", "ar")}


def in_plan(q, bp: dict):
    """What the plan holds on this question, as the screen shows it in both languages."""
    return _text(q, READ[q.id](bp), bp)


def _same(q, answer: dict, value) -> bool:
    """The plan holds what the owner answered."""
    if q.id == "q_company_name":
        return value == {"en": answer.get("name_en", "").strip(), "ar": answer.get("name_ar", "").strip()}
    said = answer.get(q.keys[0])
    if isinstance(said, str) and isinstance(value, str):
        return said.strip().lower() == value.strip().lower()
    return type(said) is not dict and said == value and isinstance(said, bool) == isinstance(value, bool)


def vat_open(session, blueprint: dict) -> bool:
    """The plan has no VAT registration and the owner did not say so: its documents stay as they are until a person has checked."""
    answer = session.answers.get("q_vat_registered")
    return not blueprint["compliance"]["vat"]["registered"] and (answer is None or answer["status"] == "default")


def origins(catalog, session, blueprint: dict, held) -> list:
    """One row per line of the plan the interview covers, in the order of the questions."""
    rows = []
    no_vat = not blueprint["compliance"]["vat"]["registered"]
    no_einvoices = blueprint["compliance"]["eInvoicing"]["mode"] == "none"
    for q in catalog.questions:
        value, answer = READ[q.id](blueprint), session.answers.get(q.id)
        said = answer is not None and answer["status"] != "default"
        if not said and q.id in VAT_ONLY and no_vat:
            continue
        if q.id == "q_einvoice_environment" and no_einvoices and q.id not in held:
            continue  # the plan has no e-invoicing, so there is no mode to show
        if said:
            status = "said" if q.id not in held and _same(q, answer["values"], value) else "held"
        else:  # no value and no usual setting: nobody has given it yet
            status = "assumed" if q.default is not None else "missing"
        if q.id == "q_sector" and status in ("held", "missing"):
            value = None  # the plan is the one for a trading company: that says nothing about this one
        row = {"id": q.id, "status": status, "value": _text(q, value, blueprint)}
        if status == "held" and q.id in VAT_ONLY and no_vat:
            row["needs"] = "vat"
        if q.id == "q_vat_registered" and not vat_applies(blueprint["company"]["country"]):
            if status != "said":  # their own No is what the plan says
                row.update(status="held", needs="no_vat")
        elif q.id == "q_vat_registered" and vat_open(session, blueprint):
            row.update(status="held", needs="vat_check")
        words = answer.get("quote") if said else None
        if words and not _unsendable(words):
            row["quote"] = words
            if "around" in answer:  # what stands before and after these words in the owner's sentence
                row["around"] = [sendable(x) for x in answer["around"]]
        rows.append(row)
    return rows
