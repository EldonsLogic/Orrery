"""ERP-013 slice B: post one approved opening through the engine's own documents, then compare.

Called once per apply, inside the caller's transaction, after the masters. The engine computes every
ledger, stock and payment-ledger row; this module only fills documents with the approved figures and
reads the ledger back. Engine documents are submitted with `_submit()`, frappe's own submit
(document.py:1253-1255): the journal entry and stock reconciliation override `submit()` to queue above
100 lines (journal_entry.py:191-195, stock_reconciliation.py:1326-1338; the job calls `submit()`,
submission_queue.py:95), so here they post in the foreground of this one transaction. The opening invoice tool is never used: from 50 rows it queues and commits.
"""
from __future__ import annotations

from decimal import Context, Decimal, localcontext

from .errors import ImportFailure
from .live_check import (check_balance_sheet_accounts, check_due_dates, check_item_reposts, check_payment_ledger,
                         check_stock_ledger, stock_held_before, whole_unit_fractions)
from .validation import RATE_PRECISION, at, derived_rate

CONTROL = {"Receivable", "Payable", "Stock"}
WIDE = Context(prec=128)  # #952 Low 6: our own sums never round at 28 digits (as validation.py)
OPENING_TIME = "00:00:00"  # #952 Low 5: the stock document at the start of its day, never the clock of the run


def _dec(value) -> Decimal:
    return Decimal(str(value))


def journal_lines(tb_rows, docname, temporary):
    """Opening entry lines: every non-control line as approved, plus the temporary account's offset.

    Control lines (receivable, payable, stock) come only from their subledger documents, so the offset is
    their net; with an approved, balanced trial balance the temporary account then nets to zero.
    """
    lines, control_net = [], Decimal(0)
    for _, row in tb_rows:
        debit, credit = _dec(row["debit"]), _dec(row["credit"])
        if row["account_type"] in CONTROL:
            with localcontext(WIDE):
                control_net += debit - credit
        elif debit or credit:
            lines.append({"account": docname(row["account"]), "debit_in_account_currency": str(debit),
                          "credit_in_account_currency": str(credit)})
    if control_net:
        lines.append({"account": temporary, "debit_in_account_currency": str(max(control_net, Decimal(0))),
                      "credit_in_account_currency": str(max(-control_net, Decimal(0)))})
    return lines


def expected_ledger(tb_rows, docname, temporary):
    """What the ledger must show per account for this batch: the approved net, and zero on temporary."""
    expected = {temporary: Decimal(0)}
    for _, row in tb_rows:
        with localcontext(WIDE):
            net = _dec(row["debit"]) - _dec(row["credit"])
        if net:
            account = docname(row["account"])
            with localcontext(WIDE):
                expected[account] = expected.get(account, Decimal(0)) + net
    return expected


def compare_ledger(expected, actual):
    """Return the accounts whose ledger differs from the approved figure (nothing is repaired)."""
    accounts = set(expected) | set(actual)
    return sorted(a for a in accounts if expected.get(a, Decimal(0)) != actual.get(a, Decimal(0)))


def _invoice(kind, company, row, party, account, temporary, cost_center, uom, label="Opening Invoice Item"):
    """The opening tool's own invoice shape (opening_invoice_creation_tool.py get_invoice_dict), one per row
    with its own control account (Q-554); the importer refused two rows for one party and account."""
    sales = kind == "AR"
    return {"doctype": "Sales Invoice" if sales else "Purchase Invoice", "company": company,
            "customer" if sales else "supplier": party, "debit_to" if sales else "credit_to": account,
            "posting_date": row["posting_date"], "due_date": row["due_date"], "set_posting_time": 1,
            "is_opening": "Yes", "is_pos": 0, "update_stock": 0, "disable_rounded_total": 1,
            "currency": row["currency"], "cost_center": cost_center,
            "items": [{"item_name": label, "description": label, "qty": 1,
                       "rate": str(row["amount"]), "uom": uom, "conversion_factor": 1, "cost_center": cost_center,
                       "income_account" if sales else "expense_account": temporary}]}


def post_opening(backend, plan, pending):
    """Post the held lines; return the vouchers made. Any refusal raises and the caller rolls back."""
    f, tenant, company = backend.frappe, plan["tenant_id"], plan["company"]
    temporary = backend._temporary_account(company)
    cost_center = f.db.get_value("Company", company, "cost_center")
    uom = f.db.get_single_value("Stock Settings", "stock_uom") or "Nos"
    label = f._("Opening Invoice Item")  # the engine's own translated line text, as its opening tool uses

    def docname(value, target="Account", where=None):
        try:
            return backend._docname(tenant, company, target, value)
        except ImportFailure as exc:  # B2 item 3: the row and field that name the missing master
            raise (at(exc, where) if where else exc) from None

    vouchers, invoices, due = [], [], []
    # #952 M2: before anything is submitted, every trial balance line that posts must be on a balance sheet account
    # (the engine refuses income and expense accounts in an opening, gl_entry.py:207-217).
    tb_rows = pending.get("TrialBalance", [])
    posting = [(index, docname(row["account"], where={"list": "TrialBalance", "rows": [index], "field": "account"}))
               for index, row in tb_rows if _dec(row["debit"]) or _dec(row["credit"])]
    on_temporary = sorted(index for index, account in posting if account == temporary)
    if on_temporary:  # #1024 Eldon L2: the offsets account must end at zero (live.py docstring); never a line of its own
        raise ImportFailure("IMP-TEMPORARY-LINE", where={"list": "TrialBalance", "rows": on_temporary, "field": "account"})
    check_balance_sheet_accounts(f, company, posting)
    stock = pending.get("Stock", [])
    stock_rows, approved, items = {}, {}, []
    if stock:
        # The engine rounds a stock quantity to the field's precision (stock_reconciliation.py:621-624, :979;
        # Document.precision, document.py:2926-2952: the field's own, else the site's float precision, else 3),
        # and the stock ledger keeps `cint(float_precision) or 2` (#952 M1, stock_ledger.py:792, :1461). A finer
        # quantity would post another quantity: refused first (the preview refuses above 2 already, Q-557).
        qty_places = _qty_places(f.new_doc("Stock Reconciliation Item").precision("qty"),
                                 f.db.get_default("float_precision"))
        for index, row in stock:
            with localcontext(WIDE):
                places = -_dec(row["qty"]).normalize().as_tuple().exponent
            if qty_places is None or places > qty_places:
                raise ImportFailure("IMP-NUMBER", where={"list": "Stock", "rows": [index], "field": "qty"})
            where = {"list": "Stock", "rows": [index]}
            warehouse = docname(row["warehouse"], "Warehouse", {**where, "field": "warehouse"})
            # The engine books stock on the warehouse's account, not on the row: they must be the same account.
            booked = backend._engine_call({"list": "Stock", "rows": [index]}, lambda: _warehouse_account(f, warehouse))
            if booked != docname(row["account"], where={**where, "field": "account"}):
                raise ImportFailure("IMP-RECONCILE", where={"list": "Stock", "rows": [index], "field": "account"})
            rate = derived_rate(_dec(row["qty"]), _dec(row["amount"]), RATE_PRECISION,
                                currency_precision=plan["currency_precision"])
            item = docname(row["item_code"], "Item", {**where, "field": "item_code"})
            stock_rows[(item, warehouse)] = index
            approved[(item, warehouse)] = (index, row["qty"], row["amount"])
            items.append({"item_code": item, "warehouse": warehouse, "qty": str(row["qty"]), "valuation_rate": str(rate)})
        # F1 and F2 (bench job findings): what the engine's own checks of the stock document would refuse inside the
        # submit with no row is read in the books first, before any opening document is made.
        rows = [(index, item, warehouse) for (item, warehouse), index in stock_rows.items()]
        held = stock_held_before(f, f"{plan['posting_date']} {OPENING_TIME}", rows)
        if held:
            raise ImportFailure("IMP-STOCK-HELD", where={"list": "Stock", "rows": held, "field": "warehouse"})
        fractions = whole_unit_fractions(f, [(index, item, qty) for (item, _), (index, qty, _) in approved.items()])
        if fractions:
            raise ImportFailure("IMP-WHOLE-UNIT", where={"list": "Stock", "rows": fractions, "field": "qty"})

    def make(values):
        doc = f.get_doc(values)
        if values["doctype"] in ("Sales Invoice", "Purchase Invoice"):
            # #952 Low 2: as the engine's opening tool (opening_invoice_creation_tool.py:289-291), no tax rule is
            # added on top of an opening amount.
            doc.flags.dont_auto_add_taxes = True
        return doc.insert()

    def submit(where, values):
        doc = backend._engine_call(where, lambda: make(values))
        backend._engine_call(where, doc._submit)
        vouchers.append([doc.doctype, doc.name])
        backend._saved.append((doc.doctype, doc.name))
        return doc

    for kind, party_target in (("AR", "Customer"), ("AP", "Supplier")):
        party_field = "customer" if kind == "AR" else "supplier"
        for index, row in pending.get(kind, []):
            where = {"list": kind, "rows": [index]}
            party = docname(row[party_field], party_target, {**where, "field": party_field})
            account = docname(row["account"], where={**where, "field": "account"})
            doc = submit(where, _invoice(kind, company, row, party, account, temporary, cost_center, uom, label))
            invoices.append((kind, index, doc.doctype, doc.name, party_target, party, account, row["amount"]))
            due.append((kind, index, doc.doctype, doc.name, row["due_date"]))
    if stock:
        doc = submit({"list": "Stock"}, {"doctype": "Stock Reconciliation", "company": company,
                                         "purpose": "Opening Stock", "posting_date": plan["posting_date"],
                                         "posting_time": OPENING_TIME, "set_posting_time": 1,
                                         "expense_account": temporary,
                                         "cost_center": cost_center, "items": items})
        check_item_reposts(f, (doc.doctype, doc.name), stock_rows)
        check_stock_ledger(f, company, (doc.doctype, doc.name), approved)  # #967 M3: per item and warehouse
    lines = journal_lines(tb_rows, docname, temporary)
    if lines:
        for line in lines:
            line["cost_center"] = cost_center
        submit({"list": "TrialBalance"}, {"doctype": "Journal Entry", "voucher_type": "Opening Entry",
                                          "is_opening": "Yes", "company": company,
                                          "posting_date": plan["posting_date"], "accounts": lines})
    _check_posted(backend, company, tb_rows, docname, temporary, vouchers)
    check_payment_ledger(f, company, invoices)
    check_due_dates(f, company, due)
    return vouchers


def _qty_places(field_places, float_precision):
    """The smaller of the field's precision and the stock ledger's (`cint(float_precision) or 2`); None refuses."""
    try:
        site = int(str(float_precision or 0).strip() or 0) or 2
    except ValueError:
        return None
    if field_places is None or site < 0:
        return None
    return min(int(field_places), site)


def _warehouse_account(f, warehouse):
    """The account the engine books this warehouse's stock on, read through frappe only (ADR-0080 point 2).

    Same order as the pinned erpnext 15.129.2 `get_warehouse_account` (erpnext/stock/__init__.py:78-106), with
    no stock account map passed: (1) the warehouse's own account (:79); (2) the nearest warehouse of the same
    company whose range holds it and that has an account, `lft <= lft and rgt >= rgt`, nearest first (:80-97);
    (3) the company's default inventory account (:99-100, :118-119). Its last guess, the company's only stock
    account (:102-107), is not certain and is not taken: None, and the caller refuses (IMP-RECONCILE).
    """
    rows = f.db.sql("SELECT account, parent_warehouse, lft, rgt, company FROM `tabWarehouse` WHERE name=%s",
                    (warehouse,), as_dict=True)
    if len(rows) != 1:
        return None
    wh = rows[0]
    if wh["account"]:
        return wh["account"]
    if wh["parent_warehouse"]:
        nearest = f.db.sql("""SELECT account FROM `tabWarehouse` WHERE lft <= %s AND rgt >= %s AND company = %s
            AND account IS NOT NULL AND IFNULL(account, '') != '' ORDER BY lft DESC LIMIT 1""",
                           (wh["lft"], wh["rgt"], wh["company"]))
        if nearest:
            return nearest[0][0]
    if wh["company"]:
        return f.db.get_value("Company", wh["company"], "default_inventory_account") or None
    return None


def _check_posted(backend, company, tb_rows, docname, temporary, vouchers):
    """Before the commit: ledger per account equals the approved trial balance; nothing waits for a job.

    Only this batch's vouchers count, by type, number and company (L1): another document's ledger rows never
    make up for a missing or wrong one.
    """
    f = backend.frappe
    pairs = vouchers or [["", ""]]
    match = " OR ".join(["(voucher_type=%s AND voucher_no=%s)"] * len(pairs))
    rows = f.db.sql(f"""SELECT account, CAST(SUM(debit) - SUM(credit) AS CHAR) AS net FROM `tabGL Entry`
        WHERE company=%s AND ({match}) AND is_cancelled=0 GROUP BY account""",
                    [company, *(v for pair in pairs for v in pair)], as_dict=True)
    actual = {r["account"]: Decimal(r["net"]) for r in rows}
    expected = expected_ledger(tb_rows, docname, temporary)
    with localcontext(WIDE):
        wrong = compare_ledger(expected, actual)
    if wrong:  # B2 item 3: the approved rows of the accounts that differ; none (e.g. the temporary one): said so
        found = sorted(index for index, row in tb_rows if docname(row["account"]) in wrong)
        raise ImportFailure("IMP-RECONCILE", where={"list": "TrialBalance", "rows": found, "not_named": ["field"]}
                            if found else {"list": "TrialBalance", "not_named": ["rows", "field"]})
    names = [name for _, name in vouchers] or [""]
    marks = ",".join(["%s"] * len(names))
    for doctype, field in (("Repost Item Valuation", "voucher_no"), ("Submission Queue", "ref_docname")):
        if f.db.sql(f"SELECT 1 FROM `tab{doctype}` WHERE `{field}` IN ({marks}) LIMIT 1", names):
            raise ImportFailure("IMP-RECOVERY")  # the engine would finish this later: not all or nothing
