"""Put the owner's interview answers into the draft Blueprint (WEB-062). Pure code: no model call, no network.

`instantiate()` takes the company answers; this takes the rest: `usual_settings()`, then what the owner answered
(`draft_input()["interview"]`, without the defaults).
Each answer is applied, or returned in `held` for a person: never dropped. Elements are found by id, not by position,
because `instantiate()` adds and removes elements. Credit notes, stock tracking, delivery notes, purchasing documents and
the e-invoicing environment are never removed or changed here: tax records and the ledger depend on them.
"""
from __future__ import annotations

import copy
import marshal
import math
from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Applied:
    blueprint: dict
    applied: tuple  # question ids whose answer is in the draft (including "yes, keep it")
    held: tuple     # question ids a person must look at; the draft keeps the template value, or a stricter limit (`_Stricter`)


class _Held(Exception):
    """This answer cannot go into the draft by rule."""


class _Stricter(_Held):
    """The draft now holds the next stricter limit it can hold, and a person adds the owner's own."""


def _get(items: list, ident: str) -> dict:
    for x in items:
        if x["id"] == ident:
            return x
    raise _Held(ident)


def _number(v: Any, field: str) -> Any:
    """A whole number: the plan holds no fractions (its digest refuses them), so a person takes over anything else."""
    if isinstance(v, float):
        if not v.is_integer():
            raise _Held(field)
        return int(v)
    return v


def _drop_shortcuts(role: dict, transitions: set) -> None:
    home = role.get("homeView", {})
    if "quickActions" in home:
        home["quickActions"] = [a for a in home["quickActions"] if a not in transitions]


def _limit(approval: str, flow: str, field: str) -> Callable:
    """The approval and the workflow guards hold the same limit: they move together or the draft contradicts itself. The
    draft holds whole numbers, so a limit with a fraction becomes the one below it: never looser than what the owner said."""
    def put(bp: dict, v: Any) -> None:
        whole = math.floor(v) if isinstance(v, float) else v
        conditions = _get(bp["approvals"], approval)["conditions"]
        guards = [g for t in _get(bp["workflows"], flow)["transitions"] for g in t.get("guards", [])]
        for rule in (*conditions, *guards):
            if rule["field"] == field:
                rule["value"] = whole
        if whole != v:
            raise _Stricter(field)
    return put


def _default(field: str, *entities: str) -> Callable:
    def put(bp: dict, v: Any) -> None:
        for ident in entities:
            f = _get(_get(bp["entities"], ident)["fields"], field)
            if "max" in f and v > f["max"]:  # the interview accepts longer terms than the field does
                raise _Held(field)
            f["default"] = _number(v, field)
    return put


def _sales_approver(bp: dict, v: str) -> None:
    transitions = _get(bp["workflows"], "sales_order_flow")["transitions"]
    approve = [_get(transitions, t) for t in ("approve_large", "approve_discount")]
    if any(v not in t["allowedRoles"] for t in approve):
        raise _Held(v)  # a role without the right to approve orders: widening rights is a person's decision
    if v == "owner":  # the template lets the general manager approve too
        for t in approve:
            t["allowedRoles"] = ["owner"]
        _drop_shortcuts(_get(bp["roles"], "general_manager"), {t["id"] for t in approve})
    for ident in ("large_sales_order_approval", "discount_approval"):
        _get(bp["approvals"], ident)["steps"][0]["approverRole"] = v


def _vat(key: str) -> Callable:
    def put(bp: dict, v: Any) -> None:
        vat = bp["compliance"]["vat"]
        if not vat.get("registered"):
            raise _Held(key)
        vat[key] = v
    return put


def _size_band(bp: dict, v: str) -> None:
    bp["company"]["sizeBand"] = v


def _sector(bp: dict, v: str) -> None:
    """The plan stays the one template we have; `gap_analysis` reads here which parts it does not cover for this business."""
    bp["company"]["industry"] = v


# The names of a document that is not for a company registered for VAT, in both languages.
_PLAIN_INVOICE = {"Tax invoice": "Invoice", "Tax invoices": "Invoices", "Tax invoice flow": "Invoice flow",
                  "Reduces a previously issued tax invoice.": "Reduces a previously issued invoice.",
                  "فاتورة ضريبية": "فاتورة", "الفواتير الضريبية": "الفواتير", "الفاتورة الضريبية": "الفاتورة",
                  "مسار الفاتورة الضريبية": "مسار الفاتورة"}


def _renamed(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _renamed(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_renamed(v) for v in node]
    return _PLAIN_INVOICE.get(node, node) if isinstance(node, str) else node


def _not_registered(bp: dict) -> None:
    """An owner who said that the company is not registered for VAT: the document is an invoice, and there is no VAT report. The
    fields, the tax rules and the functions that compute them stay: they are not decided here."""
    bp["i18n"]["glossary"] = [t for t in bp["i18n"]["glossary"] if t["term"] != "tax_invoice"]
    for part in ("entities", "workflows", "i18n"):
        bp[part] = _renamed(bp[part])
    bp["reports"] = [r for r in bp["reports"] if r["id"] != "vat_summary"]
    bp["components"] = [c for c in bp["components"] if c["id"] != "reports.vat_summary"]
    for role in bp["roles"]:
        home = role.get("homeView", {})
        if "reports" in home:
            home["reports"] = [r for r in home["reports"] if r != "vat_summary"]


def _hijri(bp: dict, v: bool) -> None:
    bp["compliance"]["hijriDisplay"]["enabled"] = v


def _drop_field(entity: str, field: str) -> Callable:
    def drop(bp: dict) -> None:
        ent = _get(bp["entities"], entity)
        ent["fields"].remove(_get(ent["fields"], field))
        for role in bp["roles"]:
            for p in role["permissions"]:
                if p["entity"] == entity and field in p.get("hiddenFields", []):
                    p["hiddenFields"].remove(field)
                    if not p["hiddenFields"]:
                        del p["hiddenFields"]
    return drop


def _drop_entity(entity: str, needed_by: str = "") -> Callable:
    """Remove a document, its lines, its workflow, links to it, rights on it and components nothing else uses.
    Held while `needed_by` is in the draft: that document's component requires this one's, so the plan could not be built."""
    def drop(bp: dict) -> None:
        if any(e["id"] == needed_by for e in bp["entities"]):
            raise _Held(needed_by)
        gone = {entity, *(r["target"] for r in _get(bp["entities"], entity).get("relations", []))}
        removed = [e for e in bp["entities"] if e["id"] in gone]
        bp["entities"] = [e for e in bp["entities"] if e["id"] not in gone]
        for e in bp["entities"]:
            e["fields"] = [f for f in e["fields"] if f.get("target") not in gone]
        lost = {t["id"] for w in bp["workflows"] if w["entity"] in gone for t in w["transitions"]}
        bp["workflows"] = [w for w in bp["workflows"] if w["entity"] not in gone]
        lost -= {t["id"] for w in bp["workflows"] for t in w["transitions"]}
        for role in bp["roles"]:
            role["permissions"] = [p for p in role["permissions"] if p["entity"] not in gone]
            _drop_shortcuts(role, lost)
        used = {c["component"] for e in bp["entities"] for c in e.get("components", [])}
        unused = {c["component"] for e in removed for c in e.get("components", [])} - used
        bp["components"] = [c for c in bp["components"] if c["id"] not in unused]
    return drop


def _drop_finance(bp: dict) -> None:
    bp["locations"].remove(_get(bp["locations"], "dept_finance"))


SET: dict[str, Callable] = {
    "q_sector": _sector,
    "q_size_band": _size_band,
    "q_sales_order_threshold": _limit("large_sales_order_approval", "sales_order_flow", "total_amount"),
    "q_discount_threshold": _limit("discount_approval", "sales_order_flow", "discount_percent"),
    "q_po_threshold": _limit("po_large_approval", "purchase_order_flow", "total_amount"),
    "q_sales_approver": _sales_approver,
    "q_customer_terms": _default("payment_terms_days", "customer", "sales_invoice"),
    "q_supplier_terms": _default("payment_terms_days", "supplier", "purchase_invoice"),
    "q_default_unit": _default("unit", "item"),
    "q_prices_include_vat": _vat("pricesIncludeVat"),
    "q_vat_filing": _vat("filingPeriod"),
    "q_hijri_display": _hijri,
}
# "No" removes the part; "yes" keeps what the template already has.
DROP: dict[str, Callable] = {
    "q_finance_department": _drop_finance,
    "q_quotes": _drop_entity("sales_quote"),
    "q_price_lists": _drop_entity("price_list", needed_by="sales_quote"),
    "q_stock_transfers": _drop_entity("stock_transfer"),
    "q_credit_limits": _drop_field("customer", "credit_limit"),
    "q_reorder_levels": _drop_field("item", "reorder_level"),
    "q_vat_registered": _not_registered,  # only the owner's own No: "not sure" keeps the tax invoice for a person to check
}
# The only answer that matches the template; any other one needs a person.
KEEP: dict[str, Any] = {"q_credit_notes": True, "q_delivery_notes": True, "q_purchase_orders": True,
                        "q_goods_receipts": True, "q_stock_tracking": True, "q_einvoice_environment": "sandbox"}


# Read after the others, whichever was asked first: "no" to price lists depends on the answer about quotes.
LAST = ("q_price_lists",)


def usual_settings(catalog) -> dict:
    """{question id: usual setting} of the questions answered here, for the ones the owner left to us. The template
    differs from the interview in one of them (it has reorder levels, the usual setting is No). A setting that names a
    rule ("all_roles", "country_pack") is not a value: the template and the country pack already follow it."""
    return {q.id: q.default for q in catalog.questions
            if q.fills_by == "interview" and q.type != "text" and q.default not in (None, "country_pack")}


def _own(plan: dict) -> dict:
    """A copy of a plan, which is plain data, for one answer that may be held halfway. `copy.deepcopy` gives the same and took a third of all the
    work the online demo does for one visitor."""
    return marshal.loads(marshal.dumps(plan))


def apply_answers(blueprint: dict, answers: dict) -> Applied:
    """Return a new draft with the validated answers ({question id: value}) in it. The input is not modified, and the
    order of the answers makes no difference to the draft."""
    bp, applied, held = copy.deepcopy(blueprint), [], []
    for qid in sorted(answers, key=LAST.__contains__):
        value, work = answers[qid], _own(bp)
        try:
            if qid in SET:
                SET[qid](work, value)
            elif qid in DROP:
                if value is not True:
                    DROP[qid](work)
            elif qid not in KEEP or value != KEEP[qid]:
                raise _Held(qid)
        except _Stricter:
            held.append(qid)
        except _Held:
            held.append(qid)
            continue
        else:
            applied.append(qid)
        bp = work
    return Applied(bp, tuple(q for q in answers if q in applied), tuple(q for q in answers if q in held))
