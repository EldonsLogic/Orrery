"""The splits of the practice company's reports (WEB-062): sales by customer and by branch, the list of orders, and who owes how much
and until when. Every table adds up to the figure of its report. Sums of the month's documents only, in minor units.

A cell with nothing in it is None, and a column with nothing in any row is left out."""
from __future__ import annotations

from collections import Counter
from datetime import date

from .month import _date, _need

LIST = "sales.order_list"
SPLITS = {"sales.revenue_by_customer": "by_customer", "sales.revenue_by_branch": "by_branch"}
OWED = {"finance.receivables_aging": ("sales_invoice", "payment_in", "customer"),
        "finance.payables_aging": ("purchase_invoice", "payment_out", "supplier")}


def _table(ident: str, columns: dict, rows: list) -> list:
    """[the table], or nothing without rows. `columns` is id -> unit, a row is column -> cell."""
    kept = [c for c in columns if any(r[c] is not None for r in rows)]
    return [{"id": ident, "columns": [{"id": c, "unit": columns[c]} for c in kept], "rows": [[r[c] for c in kept] for r in rows]}] if rows else []


def branch_names(plan: dict) -> dict:
    """The branches an invoice of this plan can have, id -> names, in the plan's order."""
    fields = [f for e in plan["entities"] if e["id"] == "sales_invoice" for f in e["fields"]]
    return {o["value"]: {k: o["labels"][k] for k in ("en", "ar")} for f in fields if f["id"] == "branch" for o in f["options"]}


def _sales(books, ident: str) -> list:
    """Sales before VAT, what is entered and what waits: the biggest customer first, the branches in the plan's order."""
    plan, month, *_ = books.source
    column, key = ("customer", "party") if ident == "by_customer" else ("branch", "branch")
    known, parts = branch_names(plan), {True: Counter(), False: Counter()}
    for invoice in month["documents"]["sales_invoice"]:
        part, doc = invoice.get(key), books.docs[invoice["id"]]
        if key == "branch":
            if not known:
                return []
            _need(part in known, f"sales_invoice {invoice['id']} branch")
        parts[invoice["id"] in books.entered][part] += doc["total"] - doc["vat"]
    both = parts[True] + parts[False]
    order = sorted(both, key=(lambda p: (-both[p], p)) if ident == "by_customer" else list(known).index)

    def cell(entered: bool, part: str):
        return books.text(parts[entered][part]) if parts[entered][part] else None
    return _table(ident, {column: "name", "sales": "money", "waiting": "money"},
                  [{column: p, "sales": cell(True, p), "waiting": cell(False, p)} for p in order])


def _orders(books, state) -> list:
    """Every sales order of the month with VAT, in the order of the days. `state` says what the plan and a person decided."""
    return _table("orders", {"day": "day", "document": "text", "customer": "name", "amount": "money", "state": "state"},
                  [{"day": d["date"], "document": i, "customer": d["party"], "amount": books.text(d["total"]), "state": state(i, d["kind"])}
                   for i, d in sorted(books.docs.items(), key=lambda pair: (pair[1]["date"], pair[0])) if d["kind"] == "sales_order"])


def _owed(books, invoice_kind: str, payment_kind: str, party: str) -> list:
    """What is still open, by customer or supplier and by invoice. An invoice is late from the day after its due day."""
    plan, month, *_ = books.source
    today = date.fromisoformat(books.period[1])
    dated = any(f["id"] == "due_date" for e in plan["entities"] if e["id"] == invoice_kind for f in e["fields"])
    due = {d["id"]: d.get("due_date") for d in month["documents"].get(invoice_kind, [])} if dated else {}
    invoices, owed, late = [], Counter(), Counter()
    for i, left in books.open(invoice_kind, payment_kind).items():
        if left:
            doc, day = books.docs[i], due.get(i)
            days = (_date(day, f"{invoice_kind} {i} due_date") - today).days if day is not None else None
            is_late = days is not None and days < 0
            owed[doc["party"]] += left
            late[doc["party"]] += left if is_late else 0
            invoices.append({party: doc["party"], "document": i, "due": day, "days_left": None if is_late else days,
                             "days_late": -days if is_late else None, "owed": books.text(left)})
    people = [{party: p, "owed": books.text(owed[p]), "late": books.text(late[p]) if late[p] else None} for p in sorted(owed, key=lambda p: (-owed[p], p))]
    invoices.sort(key=lambda r: (r["due"] or "", r["document"]))   # the first one due comes first
    return [*_table("by_" + party, {party: "name", "owed": "money", "late": "money"}, people),
            *_table("by_invoice", {party: "name", "document": "text", "due": "day", "days_left": "count", "days_late": "count", "owed": "money"}, invoices)]


def split_tables(books, ref: str, state) -> list:
    """The tables that answer one metric of the plan's report; none when the month can't give it."""
    if ref in SPLITS and "sales_invoice" in books.has:
        return _sales(books, SPLITS[ref])
    if ref == LIST and "sales_order" in books.has:
        return _orders(books, state)
    if ref in OWED and OWED[ref][0] in books.has:
        return _owed(books, *OWED[ref])
    return []


def late_count(books, ref: str) -> int:
    """How many entered invoices of this aging report are late, counted in its own table, so that Home and the report agree."""
    for table in _owed(books, *OWED[ref]):
        columns = [c["id"] for c in table["columns"]]
        if table["id"] == "by_invoice" and "days_late" in columns:
            return sum(row[columns.index("days_late")] is not None for row in table["rows"])
    return 0
