"""ERP-013 slice B2: what the live import reads from the engine's own ledgers before it writes or commits.

Reads only, never a write and never a figure of ours: the engine computed every row read here. Pinned engine
source (frappe 15.131.0, erpnext 15.129.2) is cited per check; importer/README.md says what is still open.
"""
from __future__ import annotations

from decimal import Context, Decimal, localcontext

from .errors import ImportFailure

WIDE = Context(prec=128)  # #952 Low 6: our own sums never round at 28 digits

# Opening documents that the engine itself marks as an opening, drafts included (docstatus 0 or 1).
HAND_OPENINGS = (
    ("Journal Entry", "(is_opening='Yes' OR voucher_type='Opening Entry')"),
    ("Sales Invoice", "is_opening='Yes'"),
    ("Purchase Invoice", "is_opening='Yes'"),
    ("Stock Reconciliation", "purpose='Opening Stock'"),
    # #967 Eldon M1: both carry "Is Opening" in erpnext 15.129.2 (a payment shows it only with advances booked apart).
    ("Stock Entry", "is_opening='Yes'"),
    ("Payment Entry", "is_opening='Yes'"),
)


def hand_opening(f, company, lock=False) -> bool:
    """Item 6: an opening the importer did not post, in the ledger or as a document (a draft too). Read only.

    #967 (the race): with `lock`, each read is a locking read (`FOR UPDATE`, as `journal()` reads our batch row),
    so it sees what others committed and, under the engine database's default repeatable read, holds the rows
    and gaps it read until our commit: an opening entered by hand meanwhile waits for us. Not proven on the
    engine yet (README). Invoices, stock reconciliations, stock entries and payment entries have no index on
    `company` (erpnext 15.129.2 doctype files): their whole tables wait.
    """
    tail = " LIMIT 1 FOR UPDATE" if lock else " LIMIT 1"
    for doctype, condition in HAND_OPENINGS:
        if f.db.sql(f"SELECT 1 FROM `tab{doctype}` WHERE company=%s AND docstatus<2 AND {condition}{tail}",
                    (company,)):
            return True
    return bool(f.db.sql("SELECT 1 FROM `tabGL Entry` WHERE company=%s AND is_opening='Yes' AND is_cancelled=0"
                         + tail, (company,)))


def check_balance_sheet_accounts(f, company, lines):
    """#952 M2: the engine refuses an income or expense account in an opening (`check_pl_account`,
    gl_entry.py:207-217). `lines` holds (1-based trial balance row, engine account) of every line that posts.
    Only accounts of this company read as balance sheet accounts pass; any other, or one not read, is refused."""
    if not lines:
        return
    names = sorted({account for _, account in lines})
    marks = ",".join(["%s"] * len(names))
    kept = {r["name"] for r in f.db.sql(f"""SELECT name FROM `tabAccount` WHERE company=%s
        AND report_type='Balance Sheet' AND name IN ({marks})""", [company, *names], as_dict=True)}
    wrong = sorted({index for index, account in lines if account not in kept})
    if wrong:
        raise ImportFailure("IMP-OPENING-PNL", where={"list": "TrialBalance", "rows": wrong, "field": "account"})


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
    with localcontext(WIDE):
        _sum_payment_rows(invoices, rows, expected, actual, rows_of)
    wrong = sorted((k for k in set(expected) | set(actual) if expected.get(k, Decimal(0)) != actual.get(k, Decimal(0))),
                   key=str)
    if wrong:
        found = sorted(set().union(*(rows_of.get(k, set()) for k in wrong)))
        if not found:
            raise ImportFailure("IMP-RECONCILE", where={"list": invoices[0][0], "not_named": ["rows", "field"]})
        kind = found[0][0]
        raise ImportFailure("IMP-RECONCILE", where={"list": kind, "rows": [i for k, i in found if k == kind],
                                                   "field": "amount"})


def _sum_payment_rows(invoices, rows, expected, actual, rows_of):
    for kind, index, doctype, name, party_type, party, account, amount in invoices:
        key = (party_type, party, account)
        expected[key] = expected.get(key, Decimal(0)) + Decimal(str(amount))
        rows_of.setdefault(key, set()).add((kind, index))
        rows_of[(doctype, name)] = {(kind, index)}
    for r in rows:
        key = (r["party_type"], r["party"], r["account"])
        actual[key] = actual.get(key, Decimal(0)) + Decimal(r["net"])
        rows_of.setdefault(key, set()).update(rows_of.get((r["voucher_type"], r["voucher_no"]), ()))


def check_stock_ledger(f, company, voucher, approved):
    """#967 M3: the stock ledger of this opening's stock document, per item and warehouse, equals the approved row.

    `approved` maps (item, warehouse) engine names to (1-based Stock row, qty, amount). For a reconciliation row
    without batch the engine sets the quantity after the row to the row's quantity (stock_reconciliation.py:978-979)
    and asserts quantity and value, value = quantity x rate rounded to the currency (stock_ledger.py:1415-1428,
    :1449-1452), then writes quantity, value and the difference to the entry before the submit returns
    (make_sl_entries -> repost_current_voucher, stock_ledger.py:186, :220-244; update_sle_valuation_fields,
    :1517-1531). The quantity moved (`actual_qty`) is 0 here, so it is not read. The difference is what reaches
    the general ledger, so stock already held there before the opening shows up in it.
    """
    rows = f.db.sql("""SELECT item_code, warehouse, CAST(qty_after_transaction AS CHAR) AS qty,
        CAST(stock_value AS CHAR) AS value, CAST(stock_value_difference AS CHAR) AS difference
        FROM `tabStock Ledger Entry` WHERE company=%s AND voucher_type=%s AND voucher_no=%s AND is_cancelled=0""",
                    (company, voucher[0], voucher[1]), as_dict=True)
    seen, wrong, stray, held = {}, {}, False, set()
    for r in rows:
        pair = (r["item_code"], r["warehouse"])
        seen[pair] = seen.get(pair, 0) + 1
        if pair not in approved:
            stray = True
            continue
        index, qty, amount = approved[pair]
        if seen[pair] > 1:
            wrong[index] = None
        elif Decimal(r["qty"]) != Decimal(str(qty)):
            wrong[index] = "qty"
        elif Decimal(r["value"]) != Decimal(str(amount)):
            wrong[index] = "amount"
        elif Decimal(r["difference"]) != Decimal(str(amount)):
            held.add(index)  # #967 Eldon M3: quantity and value right; the warehouse held this item before
    for pair, (index, _, _) in approved.items():
        if pair not in seen:
            wrong[index] = None
    if stray and not wrong:
        raise ImportFailure("IMP-RECONCILE", where={"list": "Stock", "not_named": ["rows", "field"]})
    if held and not wrong:
        raise ImportFailure("IMP-STOCK-HELD", where={"list": "Stock", "rows": sorted(held), "field": "warehouse"})
    if wrong:
        fields = set(wrong.values())
        where = {"list": "Stock", "rows": sorted(wrong)}
        where.update({"field": fields.pop()} if len(fields) == 1 and None not in fields else {"not_named": ["field"]})
        raise ImportFailure("IMP-RECONCILE", where=where)
