"""A UAE credit or debit note line by line against its original invoice (CMP-046, ADR-0179, Proposed).

Called only from ``uae_invoice_facts.check_before_posting``, for a UAE note, once the rate pin says
signed, its original and date of supply are found (ADR-0178) and its own VAT rows pass the
invoice's checks. Each rule is a strict reading that waits for the accountant (ADR-0179):

* **One note, one invoice.** Every line names the line it corrects (``sales_invoice_item``), for
  the same item, all on one invoice, and on ``return_against`` when that is set. The VAT row is
  one per document, so a note over two invoices cannot be held to each.
* **The same VAT (OPEN 1 of ADR-0178).** Each line's rate, read from the VAT account as at
  posting (``line_rates``, on the original's date of supply), equals its original line's rate,
  read the same way on the original. A note with no VAT row or at 0 % against a taxed line is
  refused, and the other way round. The same currency and exchange rate as the original.
* **No more than is left (OPEN 2).** A credit note (``is_return``; a record that ticks both boxes
  too) names its invoice in ``return_against`` (``uae_note_original_missing`` otherwise), and takes
  back, with every earlier posted credit note on the same invoice, no more quantity (``stock_qty``,
  no tolerance) and no more amount (``net_amount``, after the invoice discount, before VAT) than
  each original line carries, and no more net total, VAT on the VAT account and grand total than the
  invoice. On each account other than VAT on which it carries an amount (a fee, freight), it gives
  back, with those earlier credit notes, no more than the invoice charged on that account, and
  nothing on an account the invoice charged nothing on (``uae_note_charge_exceeds_original``, which
  names the account; a proposal for both founders, ADR-0179 point 3). Quantity is held on every
  original line, the amount on the lines the note names (with any amount, 0 too): a line it does
  not name is not changed by it and does not decide. Each line and
  total has the opposite sign to the original's, or is 0. A debit note
  raises: no line, VAT or total below 0, and no line with more quantity than its original line;
  there is no ceiling on its amount, and earlier debit notes are not added up. A posted debit note
  neither lowers nor raises what a credit note may take back.
* **The VAT amount.** Every note's VAT on the VAT account is its lines' net amounts times each line's
  rate (``line_rates``, already held to the signed file by ``_rate_refusals``), within half a unit
  however many lines: the engine rounds the row once (``round_off_totals``, with ``round_row_wise_tax``
  off, its default, which provisioning keeps) (``uae_note_vat_amount_differs``).
* **The grand total is its rows.** Every note's grand total is its net total plus every tax and
  charge row, within half a unit per figure that is not 0 (the net total and each tax account), in
  either direction (``uae_note_totals_differ``): a discount after VAT, which the engine takes off the
  grand total alone, would give back or charge money no line or row carries. A credit note on an
  original that does not add up the same way waits for the accountant
  (``uae_note_original_totals_differ``). A rounded total is refused with the invoice print's code
  (``uae_rounded_total_unsupported``): the ledger would credit it, and the invoice's limits read the
  grand total, so a rounding per note would grow them unseen.
* **Rounding.** Every number is read as the database stores it, in ``Decimal`` (``_num``). The
  engine rounds each money figure to the field's precision (``taxes_and_totals.py``, 15.129.2), so
  a sum may pass the original by half a unit of that precision per rounded figure that is not 0,
  counted per original line, never per note or note line. Per line: its amount and one unit, half
  for the original's figure and half once for all the notes on it, the same for every note. Per
  invoice: half per original line with an amount, half once per such line this note or an earlier
  credit note took an amount from, and the VAT rows (VAT) or the tax accounts (grand total) of the
  original and of this note. So all credit notes on one line together pass it by at most one unit,
  whatever their number, and the invoice by at most the sum of its lines' units (VAT and grand total:
  and half a unit more per VAT row, or tax account, of the original and of this note). The
  precision is the engine's own for the invoice's currency; a failed read refuses. Quantities have
  no tolerance.
* **Two notes at once.** The original's row is locked first, and that is the only lock this check
  waits for. Every later read that decides is a locking read that does not wait (``for_update``,
  ``wait=False``): a current read, which sees a note committed after this transaction's snapshot,
  where a plain read may not. Earlier notes are found by ``return_against`` (indexed), so no other
  invoice of the customer is locked. A lock that cannot be had at once, a deadlock or a snapshot
  conflict refuses with ``uae_note_try_again``; nothing is retried here. Credit notes posted before
  the signature that name another invoice or none are found by the customer with a plain read: none
  can be posted after it (above), so the snapshot holds them all.

Earlier notes that cannot be matched line by line (a line that names no original line, another
currency or exchange rate, or a line of this invoice on a note for another) refuse. Any other failed
read refuses with ``uae_note_original_unusable``; no refusal names another record. Nothing is
written and nothing is computed beyond adding stored figures and the VAT of each line (ADR-0031).
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from .bilingual_tax_invoice import _doc_num_to_dec, _get_attr_or_key
from .uae_vat_account import line_rates, typed_row_names

SUPPLY_DATE_FIELD = "custom_uae_supply_date"  # as in ``uae_invoice_facts``
UNUSABLE = "uae_note_original_unusable"  # as in ``uae_invoice_facts`` (a test keeps them equal)
ORIGINAL_MISSING = "uae_note_original_missing"  # as in ``uae_invoice_facts``: a credit note names no invoice
LINE_UNMATCHED = "uae_note_line_unmatched"  # a line names no original line, or one of another item
VAT_DIFFERS = "uae_note_vat_differs"
ORIGINALS_SEVERAL = "uae_note_originals_several"
CURRENCY_DIFFERS = "uae_note_currency_differs"
WRONG_DIRECTION = "uae_note_line_direction"  # a credit that adds, or a debit that lowers
EXCEEDS = "uae_note_exceeds_original"
EARLIER_UNUSABLE = "uae_note_earlier_notes_unusable"
VAT_AMOUNT_DIFFERS = "uae_note_vat_amount_differs"  # the VAT row is not net times rate
TRY_AGAIN = "uae_note_try_again"  # a lock not had at once, a deadlock: nothing posted, try again
CHARGE_EXCEEDS = "uae_note_charge_exceeds_original"  # a charge other than VAT beyond the invoice's on its account
TOTALS_DIFFER = "uae_note_totals_differ"  # the grand total is not the net total plus every tax and charge row
ORIGINAL_TOTALS_DIFFER = "uae_note_original_totals_differ"  # the same of the original, for a credit note
ROUNDED = "uae_rounded_total_unsupported"  # the invoice print's code: the ledger takes the rounded total
_SI, _SII, _STC = "Sales Invoice", "Sales Invoice Item", "Sales Taxes and Charges"
_HEAD = ["name", "docstatus", "company", "customer", "is_return", "is_debit_note", "return_against", "currency",
         "conversion_rate", "net_total", "grand_total"]
_LINE = ["name", "parent", "item_code", "item_tax_rate", "stock_qty", "net_amount", "sales_invoice_item"]
_TAX = ["parent", "account_head", "charge_type", "rate", "tax_amount", "tax_amount_after_discount_amount"]
_TOTALS = ("net_total", "vat", "grand_total")
_STORED = Decimal("1e-9")


def _raw(row: Any, field: str) -> str:
    value = _get_attr_or_key(row, field)
    return "" if value is None else str(value).strip()


def _num(row: Any, field: str) -> Decimal:
    """A number as the database stores it (``decimal(21,9)``, ``frappe/database/mariadb/database.py``
    lines 177-180, 15.131.0), so a value still in memory, such as the engine's unrounded quantity
    times conversion factor (``selling_controller.py`` line 396), equals what it will store. Blank or
    not finite raises (the caller refuses)."""
    value = _get_attr_or_key(row, field)
    if value in (None, ""):
        raise ValueError(f"{field}: blank")
    number = _doc_num_to_dec(value, field)
    if not number.is_finite():
        raise ValueError(f"{field}: not finite")
    return number.quantize(_STORED, rounding=ROUND_HALF_UP)


def _figures(rows: list[Any], field: str) -> int:
    """How many rounded figures a sum adds: the rows whose ``field`` is not 0."""
    return sum(1 for row in rows if _num(row, field) != 0)


def _ticked(row: Any, field: str) -> bool:
    return _raw(row, field) not in ("", "0", "False")


def _locked(fm: Any, doctype: str, filters: dict[str, Any], fields: list[str], *, wait: bool = False) -> list[Any]:
    """A locking read: the rows as committed now, not as this transaction first saw them. It does not
    wait for a lock another transaction holds (``wait=False``, ``NOWAIT``) unless ``wait``: only the
    original's own row is waited for, so this check never waits while it holds that lock."""
    return list(fm.db.get_values(doctype, filters, fields, as_dict=True, for_update=True, wait=wait,
                                 order_by=None) or [])


def _plain(fm: Any, doctype: str, filters: dict[str, Any], fields: list[str]) -> list[Any]:
    """A plain read, as this transaction's snapshot sees the rows: no lock, never waits."""
    return list(fm.db.get_values(doctype, filters, fields, as_dict=True, order_by=None) or [])


def _lock_errors(fm: Any) -> tuple[type, ...]:
    """The engine's errors for a lock it could not have: a deadlock (a snapshot conflict too) and a
    lock wait timeout, which MariaDB also gives at once for ``NOWAIT`` (error 1205)."""
    found = (getattr(fm, name, None) for name in ("QueryDeadlockError", "QueryTimeoutError"))
    return tuple(kind for kind in found if isinstance(kind, type) and issubclass(kind, Exception))


def _view(doc: Any, items: list[Any], taxes: list[Any], day: date) -> dict[str, Any]:
    return {"company": _get_attr_or_key(doc, "company"), "items": items, "taxes": taxes,
            SUPPLY_DATE_FIELD: day.isoformat()}


def _rates(fm: Any, doc: Any, items: list[Any], taxes: list[Any], day: date) -> tuple[list[Decimal], Any]:
    """Each line's rate on the VAT account and the VAT row, read as at posting; a code raises."""
    rates, code, row = line_rates(_view(doc, items, taxes, day), fm)
    if code or rates is None:
        raise LookupError("a VAT rate cannot be read")
    return rates, row


def _on_vat(taxes: list[Any], head: str | None) -> list[Any]:
    return [row for row in taxes if head is not None and _raw(row, "account_head") == head]


def _vat(taxes: list[Any], head: str | None) -> Decimal:
    return sum((_num(row, "tax_amount_after_discount_amount") for row in _on_vat(taxes, head)), Decimal(0))


def _charges(taxes: list[Any], head: str | None) -> dict[str, Decimal]:
    """The amount on each account other than the VAT account (``head``; every account when None)."""
    out: dict[str, Decimal] = {}
    for row in taxes:
        account = _raw(row, "account_head")
        if head is None or account != head:
            out[account] = out.get(account, Decimal(0)) + _num(row, "tax_amount_after_discount_amount")
    return out


def _account_names(fm: Any, doc: Any, taxes: list[Any], accounts: list[str]) -> list[str]:
    """Each account in ``accounts`` as the note's own row names it, quoted and HTML-escaped."""
    rows = []
    for account in accounts:
        index = next(i for i, row in enumerate(taxes, 1) if _raw(row, "account_head") == account)
        rows.append((index, {"description": account}))
    return typed_row_names(doc, fm, rows=rows)


def _heads(taxes: list[Any]) -> int:
    """How many tax accounts carry an amount that is not 0: one rounded figure each in the grand total."""
    return len({_raw(row, "account_head") for row in taxes if _num(row, "tax_amount_after_discount_amount") != 0})


def _adds_up(row: Any, taxes: list[Any], half: Decimal) -> bool:
    """The grand total is the net total plus every tax and charge row (``tax_amount_after_discount_amount``,
    what the engine adds up, ``set_cumulative_total``), within half a unit per figure that is not 0: the
    net total and each tax account. A discount after VAT (``is_cash_or_non_trade_discount``) comes off
    the grand total alone, and so does not add up; the stored figures decide, never the discount fields."""
    net = _num(row, "net_total")
    rows = sum((_num(tax, "tax_amount_after_discount_amount") for tax in taxes), Decimal(0))
    return abs(_num(row, "grand_total") - net - rows) <= half * ((net != 0) + _heads(taxes))


def _rounded(doc: Any) -> bool:
    """A rounding adjustment that is not 0: the ledger then posts the rounded total, not the grand total
    (``sales_invoice.py`` lines 1672-1702, 15.129.2). Blank is none, as the engine reads it there."""
    return _get_attr_or_key(doc, "rounding_adjustment") not in (None, "") and _num(doc, "rounding_adjustment") != 0


def _sign(value: Decimal) -> int:
    return (value > 0) - (value < 0)


def _taken(value: Decimal, original: Decimal) -> Decimal:
    """How much ``value`` takes back of ``original``: positive when it has the opposite sign."""
    return -value * _sign(original) if original else abs(value)


def _wrong_way(value: Decimal, original: Decimal, credit: bool) -> bool:
    """A credit line or total of the original's own sign (or not 0 against 0), a debit one below 0."""
    if not credit:
        return value < 0
    return value != 0 and (original == 0 or _sign(value) == _sign(original))


def compare_refusals(fm: Any, doc: Any, day: date) -> tuple[list[str], list[str]]:
    """The codes of ADR-0179 for a note whose date of supply ``day`` was found, empty when it may
    post, and for ``CHARGE_EXCEEDS`` the accounts it names (the note's own rows only). Any failed
    read refuses (fail closed)."""
    try:
        return _compare(fm, doc, day)
    except Exception as exc:
        return ([TRY_AGAIN] if isinstance(exc, _lock_errors(fm)) else [UNUSABLE]), []


def _original_name(fm: Any, doc: Any, links: list[str]) -> tuple[str | None, str | None]:
    """``(name, None)``: the one invoice every line names; otherwise ``(None, code)``."""
    if not links or not all(links):
        return None, LINE_UNMATCHED
    names = set()
    for link in dict.fromkeys(links):
        row = fm.db.get_value(_SII, link, ["parent", "parenttype"], as_dict=True)
        if not row or _raw(row, "parenttype") != _SI or not _raw(row, "parent"):
            raise LookupError("a line names no invoice line")
        names.add(_raw(row, "parent"))
    header = _raw(doc, "return_against")
    if len(names) != 1 or (header and names != {header}):
        return None, ORIGINALS_SEVERAL
    return names.pop(), None


def _compare(fm: Any, doc: Any, day: date) -> tuple[list[str], list[str]]:
    items = list(_get_attr_or_key(doc, "items") or [])
    links = [_raw(item, "sales_invoice_item") for item in items]
    name, code = _original_name(fm, doc, links)
    if code:
        return [code], []
    credit = _ticked(doc, "is_return")
    if credit and not _raw(doc, "return_against"):
        return [ORIGINAL_MISSING], []  # later notes find it by return_against only
    heads = _locked(fm, _SI, {"name": name}, _HEAD, wait=True)  # the lock: one note on this invoice at a time
    head = heads[0] if len(heads) == 1 else None
    if (head is None or _raw(head, "docstatus") != "1" or _ticked(head, "is_return") or _ticked(head, "is_debit_note")
            or _raw(head, "company") != _raw(doc, "company") or _raw(head, "customer") != _raw(doc, "customer")):
        return [UNUSABLE], []  # judged again under the lock
    same_money = lambda row: (_raw(row, "currency") == _raw(head, "currency")
                              and _num(row, "conversion_rate") == _num(head, "conversion_rate"))
    codes = [] if same_money(doc) else [CURRENCY_DIFFERS]
    lines = {_raw(row, "name"): row for row in _locked(fm, _SII, {"parent": name, "parenttype": _SI}, _LINE)}
    o_taxes = _locked(fm, _STC, {"parent": name, "parenttype": _SI}, _TAX)
    o_rates, o_row = _rates(fm, head, list(lines.values()), o_taxes, day)
    o_rate = dict(zip(lines, o_rates))
    taxes = list(_get_attr_or_key(doc, "taxes") or [])
    rates, row = _rates(fm, doc, items, taxes, day)
    if any(link not in lines for link in links):
        return [UNUSABLE], []
    if any(_raw(item, "item_code") != _raw(lines[link], "item_code") for item, link in zip(items, links)):
        codes.append(LINE_UNMATCHED)
    if any(rate != o_rate[link] for rate, link in zip(rates, links)):
        codes.append(VAT_DIFFERS)
    vat_head = next((_raw(r, "account_head") for r in (o_row, row) if r is not None), None)
    half = _half_unit(fm, head)
    totals = {"net_total": _num(doc, "net_total"), "vat": _vat(taxes, vat_head),
              "grand_total": _num(doc, "grand_total")}
    o_totals = {"net_total": _num(head, "net_total"), "vat": _vat(o_taxes, vat_head),
                "grand_total": _num(head, "grand_total")}
    # The VAT row is the lines' net amounts times their rates, for a credit and a debit note, within
    # half a unit: the engine rounds the row once (``round_row_wise_tax`` off, its default).
    expected = sum((_num(item, "net_amount") * rate for item, rate in zip(items, rates)), Decimal(0))
    if abs(totals["vat"] - expected) > half:
        codes.append(VAT_AMOUNT_DIFFERS)
    # The grand total is its rows, for a credit and a debit note (review 6529776478, N-A): a discount
    # after VAT would give back or charge money its lines and VAT rows do not carry. A credit note on
    # an original that does not add up waits for the accountant. A rounded total is refused (the ledger
    # credits it, and the limits below read the grand total), as the invoice print refuses it.
    if not _adds_up(doc, taxes, half):
        codes.append(TOTALS_DIFFER)
    if credit and not _adds_up(head, o_taxes, half):
        codes.append(ORIGINAL_TOTALS_DIFFER)
    if _rounded(doc):
        codes.append(ROUNDED)
    # Per original line: quantity and amount taken back (or added, on a debit note).
    took = {link: [Decimal(0), Decimal(0)] for link in lines}
    for item, link in zip(items, links):
        qty, amount = _num(item, "stock_qty"), _num(item, "net_amount")
        o_qty, o_amount = _num(lines[link], "stock_qty"), _num(lines[link], "net_amount")
        if _wrong_way(qty, o_qty, credit) or _wrong_way(amount, o_amount, credit):
            codes.append(WRONG_DIRECTION)
        took[link][0] += _taken(qty, o_qty) if credit else qty
        took[link][1] += _taken(amount, o_amount)
    if any(_wrong_way(totals[key], o_totals[key], credit) for key in _TOTALS):
        codes.append(WRONG_DIRECTION)
    if not credit:  # a debit note: no line with more quantity than its original line
        if any(took[link][0] > abs(_num(lines[link], "stock_qty")) for link in lines):
            codes.append(EXCEEDS)
        return list(dict.fromkeys(codes)), []
    taken = {key: _taken(totals[key], o_totals[key]) for key in _TOTALS}
    earlier = _earlier_credits(fm, doc, name, head, lines, vat_head, same_money)
    if earlier is None:
        return list(dict.fromkeys(codes + [EARLIER_UNUSABLE])), []
    for link, qty, amount in earlier["lines"]:
        took[link][0] += max(Decimal(0), _taken(qty, _num(lines[link], "stock_qty")))
        took[link][1] += max(Decimal(0), _taken(amount, _num(lines[link], "net_amount")))
    for key in _TOTALS:
        taken[key] += sum((max(Decimal(0), _taken(value, o_totals[key])) for value in earlier[key]), Decimal(0))
    # Quantity on every original line. The amount on the lines this note names (with any amount, 0
    # too): a line it does not name is not changed by it. Each line's own ceiling, the same for every
    # note: its amount and one unit (half for the original's rounding, half for the notes').
    ceiling = {link: abs(_num(row, "net_amount")) + (2 * half if _num(row, "net_amount") != 0 else 0)
               for link, row in lines.items()}
    over_line = (any(qty > abs(_num(lines[link], "stock_qty")) for link, (qty, _) in took.items())
                 or any(took[link][1] > ceiling[link] for link in set(links)))
    # Per invoice, what its lines may pass by: half a unit per original line with an amount, and half
    # once per such line that this note or an earlier credit note takes an amount from.
    figures = _figures(list(lines.values()), "net_amount") + sum(
        1 for link, (_, amount) in took.items() if amount > 0 and _num(lines[link], "net_amount") != 0)
    allowed = {"net_total": figures,
               "vat": figures + _figures(_on_vat(o_taxes, vat_head) + _on_vat(taxes, vat_head),
                                         "tax_amount_after_discount_amount"),
               "grand_total": figures + _heads(o_taxes) + _heads(taxes)}
    if over_line or any(taken[key] > abs(o_totals[key]) + half * allowed[key] for key in _TOTALS):
        codes.append(EXCEEDS)
    # Each account other than VAT that this note carries an amount on (a fee, freight; ADR-0179
    # point 3, a proposal for both founders): with the earlier credit notes, no more given back than
    # the invoice charged on it, and its one unit as a line's; nothing where the invoice charged
    # nothing, in either direction; and nothing more where the invoice's own amount is below 0 (a
    # discount row): a note below 0 there gives money back too. An account this note does not carry
    # does not decide.
    o_charges, mine = _charges(o_taxes, vat_head), _charges(taxes, vat_head)
    given = {account: _taken(value, o_charges.get(account, Decimal(0)))
             for account, value in mine.items() if value != 0}
    for charges in earlier["charges"]:
        for account in given:
            given[account] += max(Decimal(0), _taken(charges.get(account, Decimal(0)),
                                                     o_charges.get(account, Decimal(0))))
    over = [account for account, value in given.items()
            if value > (abs(o_charges[account]) + 2 * half if o_charges.get(account, Decimal(0)) != 0 else 0)
            or (mine[account] < 0 and o_charges.get(account, Decimal(0)) < 0)]
    if over:
        codes.append(CHARGE_EXCEEDS)
    return list(dict.fromkeys(codes)), _account_names(fm, doc, taxes, over)


def _half_unit(fm: Any, head: Any) -> Decimal:
    """Half a unit of the engine's precision for money in the invoice's currency."""
    places = fm.get_precision(_SI, "grand_total", currency=_raw(head, "currency") or None)
    if type(places) is not int or not 0 <= places <= 9:
        raise ValueError("precision: not a number of places")
    return Decimal(5).scaleb(-(places + 1))


def _earlier_credits(fm: Any, doc: Any, name: str, head: Any, lines: dict[str, Any], vat_head: str | None,
                     same_money: Any) -> dict[str, Any] | None:
    """The posted credit notes on invoice ``name`` other than ``doc``: each line as (original line,
    quantity, amount), each note's totals, and its amount on each account other than VAT; None when
    one cannot be matched line by line.

    Those that name the invoice in ``return_against`` (all since the signature) are found by that
    indexed column with locking reads that do not wait, so a note committed after this
    transaction's snapshot is seen. Those that name another invoice or none can only be from before
    the signature, so a plain read by the customer finds them all, and locks nothing."""
    me = _raw(doc, "name")
    named = [row for row in _locked(fm, _SI, {"return_against": name, "docstatus": 1}, _HEAD)
             if _raw(row, "name") != me and _ticked(row, "is_return")]  # a debit note is not counted
    older = [row for row in _plain(fm, _SI, {"customer": _raw(head, "customer"), "docstatus": 1, "is_return": 1}, _HEAD)
             if _raw(row, "name") != me and _raw(row, "return_against") != name]
    out: dict[str, Any] = {"lines": [], "net_total": [], "vat": [], "grand_total": [], "charges": []}
    by_note: dict[str, list[Any]] = {}
    for read, notes in ((_locked, named), (_plain, older)):
        if notes:
            for row in read(fm, _SII, {"parent": ["in", sorted(_raw(r, "name") for r in notes)], "parenttype": _SI},
                            _LINE):
                by_note.setdefault(_raw(row, "parent"), []).append(row)
    older = [row for row in older
             if any(_raw(line, "sales_invoice_item") in lines for line in by_note.get(_raw(row, "name"), []))]
    taxes: dict[str, list[Any]] = {}
    for read, notes in ((_locked, named), (_plain, older)):
        if notes:
            for row in read(fm, _STC, {"parent": ["in", sorted(_raw(r, "name") for r in notes)], "parenttype": _SI},
                            _TAX):
                taxes.setdefault(_raw(row, "parent"), []).append(row)
    for note in named + older:
        note_lines, note_taxes = by_note.get(_raw(note, "name"), []), taxes.get(_raw(note, "name"), [])
        if (not same_money(note) or _raw(note, "return_against") not in ("", name)
                or any(_raw(line, "sales_invoice_item") not in lines for line in note_lines)):
            return None
        out["lines"] += [(_raw(line, "sales_invoice_item"), _num(line, "stock_qty"), _num(line, "net_amount"))
                         for line in note_lines]
        out["net_total"].append(_num(note, "net_total"))
        out["vat"].append(_vat(note_taxes, vat_head))
        out["grand_total"].append(_num(note, "grand_total"))
        out["charges"].append(_charges(note_taxes, vat_head))
    return out


__all__ = ["CHARGE_EXCEEDS", "CURRENCY_DIFFERS", "EARLIER_UNUSABLE", "EXCEEDS", "LINE_UNMATCHED", "ORIGINAL_MISSING",
           "ORIGINAL_TOTALS_DIFFER", "ORIGINALS_SEVERAL", "ROUNDED", "TOTALS_DIFFER", "TRY_AGAIN", "UNUSABLE",
           "VAT_AMOUNT_DIFFERS", "VAT_DIFFERS", "WRONG_DIRECTION", "compare_refusals"]
