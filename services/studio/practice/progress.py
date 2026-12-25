"""What has happened to each document of the practice company so far (WEB-062). It is read from what exists at this moment: the
visitor's approvals, the goods that moved, the invoices and payments that are entered. The last step is the document's state. Records,
Departments, Reports and the answers of "Ask" all take a state and its words from here, so a document has one state on every page."""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import NamedTuple

from .month import INVOICES, ORDERS

# State -> its words, in the order a document can pass them. The pages' own copy is `practiceHome.states` in web/app/messages.
# Arabic is a draft until a native reader has checked it.
STATES = {
    "waiting": {"en": "Waiting for a person", "ar": "بانتظار قرار شخص"},
    "no_approval": {"en": "No approval needed", "ar": "لا يحتاج إلى موافقة"},
    "approved": {"en": "Approved", "ar": "معتمد"},
    "part_delivered": {"en": "Partly delivered", "ar": "تم تسليم جزء منه"},
    "delivered": {"en": "Delivered", "ar": "تم التسليم"},
    "part_received": {"en": "Partly received", "ar": "تم استلام جزء منه"},
    "received": {"en": "Received", "ar": "تم الاستلام"},
    "part_invoiced": {"en": "Partly invoiced", "ar": "تمت فوترة جزء منه"},
    "invoiced": {"en": "Invoiced", "ar": "تمت الفوترة"},
    "submitted": {"en": "Submitted", "ar": "مُصدرة"},
    "recorded": {"en": "Recorded", "ar": "مسجّلة"},
    "part_paid": {"en": "Partly paid", "ar": "تم سداد جزء منها"},
    "paid": {"en": "Paid", "ar": "مسددة"},
}
MOVED = {"sales_order": "delivered", "purchase_order": "received"}


class Step(NamedTuple):
    day: str
    state: str
    by_visitor: bool   # the visitor's own approval did it
    approved: str = ""   # the other document whose approval did it: an order's "invoice", an invoice's "payment"


def progress(plan: dict, sample, month: dict, waiting, released, stock) -> dict:
    """Document id -> its steps, the first one first. `sample` and `month` are the checked month, `waiting` and `released` the ids that
    wait for a person and those the visitor approved, `stock` what `count_stock` gave for them."""
    flows = {w["id"] for w in plan["workflows"]}
    own = {e["id"] for e in plan["entities"] if e.get("workflow") in flows}
    entered = [d for kind in (*INVOICES, "payment") for d in month["documents"].get(kind, []) if d["id"] not in waiting]
    out = {}
    for kind in (*ORDERS, *INVOICES, "payment"):
        for d in month["documents"].get(kind, []):
            ident, day, mine = d["id"], d["date"], d["id"] in released
            if ident in waiting:
                out[ident] = [Step(day, "waiting", False)]
                continue
            steps = [Step(day, "waiting", False)] if mine else []
            against = [e for e in entered if e.get("against") == ident]
            if kind in ORDERS:
                steps += [Step(day, "approved" if mine else "no_approval", mine), *_fulfilled(d, MOVED[kind], against, released, stock)]
            else:
                steps.append(Step(day, "submitted" if kind in own else "recorded", mine))
                if against:   # the entered payments of an invoice, the customer's or the supplier's, whichever steps the plan has for it
                    last = max(against, key=lambda p: (p["date"], p["id"]))
                    whole = sum(sample.docs[p["id"]]["total"] for p in against) >= sample.docs[ident]["total"]
                    steps.append(_through("payment", last["date"], "paid" if whole else "part_paid", last["id"] in released))
            out[ident] = steps
    return out


def _fulfilled(order: dict, word: str, invoices: list, released, stock):
    """What an order shows of its goods and its invoices. "Invoiced" says that nothing is left to do, so it needs all the goods to have
    moved, where the plan keeps stock at all."""
    moves = [m for m, counts in stock.moves if counts and m["order"] == order["id"]] if stock else []
    ordered = _pieces([order])

    def whole(part: list) -> bool:
        got = _pieces(part)
        return all(got[item] >= n for item, n in ordered.items())
    if moves:
        yield Step(max(m["date"] for m in moves), word if whole(moves) else "part_" + word, False)
    if invoices and (not stock or moves and whole(moves)):
        last = max(invoices, key=lambda i: (i["date"], i["id"]))
        yield _through("invoice", max([last["date"], *(m["date"] for m in moves)]), "invoiced" if whole(invoices) else "part_invoiced", last["id"] in released)


def _through(document: str, day: str, state: str, mine: bool) -> Step:
    return Step(day, state, mine, document if mine else "")


def _pieces(documents: list) -> Counter:
    found = Counter()
    for d in documents:
        for line in d["lines"]:
            found[line["item"]] += Decimal(line["quantity"])
    return found
