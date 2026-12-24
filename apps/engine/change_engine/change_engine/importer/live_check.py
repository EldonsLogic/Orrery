"""ERP-013 slice B2: what the live import reads from the engine's own ledgers before it writes or commits.

Reads only, never a write and never a figure of ours: the engine computed every row read here. Pinned engine
source (frappe 15.131.0, erpnext 15.129.2) is cited per check; importer/README.md says what is still open.
"""
from __future__ import annotations

from decimal import Decimal

from .errors import ImportFailure

# Opening documents that the engine itself marks as an opening, drafts included (docstatus 0 or 1).
HAND_OPENINGS = (
    ("Journal Entry", "(is_opening='Yes' OR voucher_type='Opening Entry')"),
    ("Sales Invoice", "is_opening='Yes'"),
    ("Purchase Invoice", "is_opening='Yes'"),
    ("Stock Reconciliation", "purpose='Opening Stock'"),
)


def hand_opening(f, company) -> bool:
    """Item 6: an opening the importer did not post, in the ledger or as a document (a draft too). Read only."""
    for doctype, condition in HAND_OPENINGS:
        if f.db.sql(f"SELECT 1 FROM `tab{doctype}` WHERE company=%s AND docstatus<2 AND {condition} LIMIT 1",
                    (company,)):
            return True
    return bool(f.db.sql("SELECT 1 FROM `tabGL Entry` WHERE company=%s AND is_opening='Yes' AND is_cancelled=0 "
                         "LIMIT 1", (company,)))


def check_item_reposts(f, voucher, stock_rows):
    """Item 1: item-and-warehouse repost rows for the pairs of this opening's stock document.

    With later stock movements (`future_sle_exists`, stock_controller.py:2057), the engine's default
    `item_based_reposting` makes one repost row per item and warehouse with no voucher number
    (`create_item_wise_repost_entries`, stock_controller.py:2063-2068 and :2569-2601). A background job would
    then change later movements after our commit, so the whole opening is refused. `stock_rows` maps
    (item, warehouse) engine names to the 1-based Stock row.
    """
    hits = f.db.sql("""SELECT DISTINCT riv.item_code, riv.warehouse FROM `tabRepost Item Valuation` riv
        JOIN `tabStock Ledger Entry` sle ON sle.item_code = riv.item_code AND sle.warehouse = riv.warehouse
        WHERE sle.voucher_type=%s AND sle.voucher_no=%s AND sle.is_cancelled=0 AND riv.docstatus<2
        AND riv.based_on='Item and Warehouse' AND riv.status IN ('Queued', 'In Progress', 'Failed')""",
                    (voucher[0], voucher[1]), as_dict=True)
    if hits:
        rows = sorted({stock_rows.get((h["item_code"], h["warehouse"])) for h in hits} - {None})
        where = {"list": "Stock", "rows": rows} if rows else {"list": "Stock", "not_named": ["rows", "field"]}
        raise ImportFailure("IMP-STOCK-LATER", where=where)


def check_payment_ledger(f, company, invoices):
    """Item 2: open amounts per party and account in the engine's payment ledger equal the approved rows.

    `invoices` holds, per opening invoice: (list, row, voucher type, voucher number, party type, party,
    account, approved amount). The payment ledger books receivables as debit minus credit and payables as
    credit minus debit (erpnext accounts/utils.py:2004-2011), so both approved amounts compare as given.
    Only this batch's vouchers count, by type and number, and nothing delinked.
    """
    if not invoices:
        return
    match = " OR ".join(["(voucher_type=%s AND voucher_no=%s)"] * len(invoices))
    rows = f.db.sql(f"""SELECT voucher_type, voucher_no, party_type, party, account,
        CAST(SUM(amount) AS CHAR) AS net FROM `tabPayment Ledger Entry` WHERE company=%s AND delinked=0
        AND ({match}) GROUP BY voucher_type, voucher_no, party_type, party, account""",
                    [company, *(v for inv in invoices for v in inv[2:4])], as_dict=True)
    expected, actual, rows_of = {}, {}, {}
    for kind, index, doctype, name, party_type, party, account, amount in invoices:
        key = (party_type, party, account)
        expected[key] = expected.get(key, Decimal(0)) + Decimal(str(amount))
        rows_of.setdefault(key, set()).add((kind, index))
        rows_of[(doctype, name)] = {(kind, index)}
    for r in rows:
        key = (r["party_type"], r["party"], r["account"])
        actual[key] = actual.get(key, Decimal(0)) + Decimal(r["net"])
        rows_of.setdefault(key, set()).update(rows_of.get((r["voucher_type"], r["voucher_no"]), ()))
    wrong = sorted((k for k in set(expected) | set(actual) if expected.get(k, Decimal(0)) != actual.get(k, Decimal(0))),
                   key=str)
    if wrong:
        found = sorted(set().union(*(rows_of.get(k, set()) for k in wrong)))
        if not found:
            raise ImportFailure("IMP-RECONCILE", where={"list": invoices[0][0], "not_named": ["rows", "field"]})
        kind = found[0][0]
        raise ImportFailure("IMP-RECONCILE", where={"list": kind, "rows": [i for k, i in found if k == kind],
                                                   "field": "amount"})
