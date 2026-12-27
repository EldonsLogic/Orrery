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
  too) takes back, with every earlier posted credit note on the same invoice, no more quantity
  (``stock_qty``, no tolerance) and no more amount (``net_amount``, after the invoice discount,
  before VAT) than each original line carries, and no more net total, VAT on the VAT account and
  grand total than the invoice. Each line and total has the opposite sign to the original's, or is
  0. With equal rates and the amounts held, each line's VAT is held too, so a line's VAT, which the
  engine does not store, is not compared. A debit note raises: no line, VAT or total below 0, and
  no line with more quantity than its original line; there is no ceiling on its amount. A posted
  debit note neither lowers nor raises what a credit note may take back.
* **Rounding.** Every number is read as the database stores it, in ``Decimal`` (``_num``). The
  engine rounds each money figure to the field's precision (``taxes_and_totals.py``, 15.129.2), so
  a sum may pass the original by half a unit of that precision per rounded figure added that is not
  0: per line, the original's and each note line's amount; per invoice, each document's lines and
  tax rows. The precision is the engine's own for the invoice's currency; a failed read refuses.
  Quantities have no tolerance.
* **Two notes at once.** The original's row is locked first, and the earlier notes are found with
  locking reads (``for_update``): a plain read can still see the rows as they were when the
  transaction began, before another note committed. Earlier notes are found by the customer (an
  indexed column), so while a note posts, the customer's other invoices wait for it.

Earlier notes that cannot be matched line by line (a line that names no original line, another
currency or exchange rate, or a line of this invoice on a note for another) refuse. Any failed
read refuses with ``uae_note_original_unusable``; no refusal names another record. Nothing is
written and nothing is computed beyond adding stored figures (ADR-0031).
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from .bilingual_tax_invoice import _doc_num_to_dec, _get_attr_or_key
from .uae_vat_account import line_rates

SUPPLY_DATE_FIELD = "custom_uae_supply_date"  # as in ``uae_invoice_facts``
UNUSABLE = "uae_note_original_unusable"  # as in ``uae_invoice_facts`` (a test keeps them equal)
LINE_UNMATCHED = "uae_note_line_unmatched"  # a line names no original line, or one of another item
VAT_DIFFERS = "uae_note_vat_differs"
ORIGINALS_SEVERAL = "uae_note_originals_several"
CURRENCY_DIFFERS = "uae_note_currency_differs"
WRONG_DIRECTION = "uae_note_line_direction"  # a credit that adds, or a debit that lowers
EXCEEDS = "uae_note_exceeds_original"
EARLIER_UNUSABLE = "uae_note_earlier_notes_unusable"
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


def _locked(fm: Any, doctype: str, filters: dict[str, Any], fields: list[str]) -> list[Any]:
    """A locking read: the rows as committed now, not as this transaction first saw them."""
    return list(fm.db.get_values(doctype, filters, fields, as_dict=True, for_update=True) or [])


def _view(doc: Any, items: list[Any], taxes: list[Any], day: date) -> dict[str, Any]:
    return {"company": _get_attr_or_key(doc, "company"), "items": items, "taxes": taxes,
            SUPPLY_DATE_FIELD: day.isoformat()}


def _rates(fm: Any, doc: Any, items: list[Any], taxes: list[Any], day: date) -> tuple[list[Decimal], Any]:
    """Each line's rate on the VAT account and the VAT row, read as at posting; a code raises."""
    rates, code, row = line_rates(_view(doc, items, taxes, day), fm)
    if code or rates is None:
        raise LookupError("a VAT rate cannot be read")
    return rates, row


def _vat(taxes: list[Any], head: str | None) -> Decimal:
    return sum((_num(row, "tax_amount_after_discount_amount") for row in taxes
                if head is not None and _raw(row, "account_head") == head), Decimal(0))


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


def compare_refusals(fm: Any, doc: Any, day: date) -> list[str]:
    """The codes of ADR-0179 for a note whose date of supply ``day`` was found; empty when it may
    post. Any failed read refuses (fail closed)."""
    try:
        return _compare(fm, doc, day)
    except Exception:
        return [UNUSABLE]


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


def _compare(fm: Any, doc: Any, day: date) -> list[str]:
    items = list(_get_attr_or_key(doc, "items") or [])
    links = [_raw(item, "sales_invoice_item") for item in items]
    name, code = _original_name(fm, doc, links)
    if code:
        return [code]
    heads = _locked(fm, _SI, {"name": name}, _HEAD)  # the lock: one note on this invoice at a time
    head = heads[0] if len(heads) == 1 else None
    if (head is None or _raw(head, "docstatus") != "1" or _ticked(head, "is_return") or _ticked(head, "is_debit_note")
            or _raw(head, "company") != _raw(doc, "company") or _raw(head, "customer") != _raw(doc, "customer")):
        return [UNUSABLE]  # judged again under the lock
    same_money = lambda row: (_raw(row, "currency") == _raw(head, "currency")
                              and _num(row, "conversion_rate") == _num(head, "conversion_rate"))
    codes = [] if same_money(doc) else [CURRENCY_DIFFERS]
    lines = {_raw(row, "name"): row for row in _locked(fm, _SII, {"parent": name, "parenttype": _SI}, _LINE)}
    o_taxes = _locked(fm, _STC, {"parent": name, "parenttype": _SI}, _TAX)
    o_rates, o_row = _rates(fm, head, list(lines.values()), o_taxes, day)
    o_rate = dict(zip(lines, o_rates))
    rates, row = _rates(fm, doc, items, list(_get_attr_or_key(doc, "taxes") or []), day)
    if any(link not in lines for link in links):
        return [UNUSABLE]
    if any(_raw(item, "item_code") != _raw(lines[link], "item_code") for item, link in zip(items, links)):
        codes.append(LINE_UNMATCHED)
    if any(rate != o_rate[link] for rate, link in zip(rates, links)):
        codes.append(VAT_DIFFERS)
    vat_head = next((_raw(r, "account_head") for r in (o_row, row) if r is not None), None)
    credit = _ticked(doc, "is_return")
    half = _half_unit(fm, head)
    # Per original line: quantity and amount taken back (or added, on a debit note), and how many
    # rounded amounts were added.
    took = {link: [Decimal(0), Decimal(0), int(_num(row, "net_amount") != 0)] for link, row in lines.items()}
    for item, link in zip(items, links):
        qty, amount = _num(item, "stock_qty"), _num(item, "net_amount")
        o_qty, o_amount = _num(lines[link], "stock_qty"), _num(lines[link], "net_amount")
        if _wrong_way(qty, o_qty, credit) or _wrong_way(amount, o_amount, credit):
            codes.append(WRONG_DIRECTION)
        took[link][0] += _taken(qty, o_qty) if credit else qty
        took[link][1] += _taken(amount, o_amount)
        took[link][2] += amount != 0
    totals = {"net_total": _num(doc, "net_total"), "vat": _vat(list(_get_attr_or_key(doc, "taxes") or []), vat_head),
              "grand_total": _num(doc, "grand_total")}
    o_totals = {"net_total": _num(head, "net_total"), "vat": _vat(o_taxes, vat_head),
                "grand_total": _num(head, "grand_total")}
    if any(_wrong_way(totals[key], o_totals[key], credit) for key in _TOTALS):
        codes.append(WRONG_DIRECTION)
    if not credit:  # a debit note: no line with more quantity than its original line
        if any(took[link][0] > abs(_num(lines[link], "stock_qty")) for link in lines):
            codes.append(EXCEEDS)
        return list(dict.fromkeys(codes))
    taken = {key: _taken(totals[key], o_totals[key]) for key in _TOTALS}
    figures = (_figures(list(lines.values()), "net_amount") + _figures(o_taxes, "tax_amount_after_discount_amount")
               + _figures(items, "net_amount") + _figures(list(_get_attr_or_key(doc, "taxes") or []),
                                                         "tax_amount_after_discount_amount"))
    earlier = _earlier_credits(fm, doc, name, head, lines, vat_head, same_money)
    if earlier is None:
        return list(dict.fromkeys(codes + [EARLIER_UNUSABLE]))
    for link, qty, amount in earlier["lines"]:
        took[link][0] += max(Decimal(0), _taken(qty, _num(lines[link], "stock_qty")))
        took[link][1] += max(Decimal(0), _taken(amount, _num(lines[link], "net_amount")))
        took[link][2] += amount != 0
    for key in _TOTALS:
        taken[key] += sum((max(Decimal(0), _taken(value, o_totals[key])) for value in earlier[key]), Decimal(0))
    figures += earlier["figures"]
    over_line = any(qty > abs(_num(lines[link], "stock_qty"))
                    or amount > abs(_num(lines[link], "net_amount")) + half * count
                    for link, (qty, amount, count) in took.items())
    if over_line or any(taken[key] > abs(o_totals[key]) + half * figures for key in _TOTALS):
        codes.append(EXCEEDS)
    return list(dict.fromkeys(codes))


def _half_unit(fm: Any, head: Any) -> Decimal:
    """Half a unit of the engine's precision for money in the invoice's currency."""
    places = fm.get_precision(_SI, "grand_total", currency=_raw(head, "currency") or None)
    if type(places) is not int or not 0 <= places <= 9:
        raise ValueError("precision: not a number of places")
    return Decimal(5).scaleb(-(places + 1))


def _earlier_credits(fm: Any, doc: Any, name: str, head: Any, lines: dict[str, Any], vat_head: str | None,
                     same_money: Any) -> dict[str, Any] | None:
    """The posted credit notes on invoice ``name`` other than ``doc``: each line as (original line,
    quantity, amount), and each note's totals; None when one cannot be matched line by line."""
    found = [row for row in _locked(fm, _SI, {"customer": _raw(head, "customer"), "docstatus": 1}, _HEAD)
             if _raw(row, "name") != _raw(doc, "name") and (_ticked(row, "is_return") or _ticked(row, "is_debit_note"))]
    out: dict[str, Any] = {"lines": [], "net_total": [], "vat": [], "grand_total": [], "figures": 0}
    if not found:
        return out
    by_note: dict[str, list[Any]] = {}
    for row in _locked(fm, _SII, {"parent": ["in", sorted(_raw(r, "name") for r in found)], "parenttype": _SI}, _LINE):
        by_note.setdefault(_raw(row, "parent"), []).append(row)
    counted = [row for row in found if _raw(row, "return_against") == name
               or any(_raw(line, "sales_invoice_item") in lines for line in by_note.get(_raw(row, "name"), []))]
    credits = [row for row in counted if _ticked(row, "is_return")]  # a debit note is not counted
    if not credits:
        return out
    taxes: dict[str, list[Any]] = {}
    for row in _locked(fm, _STC, {"parent": ["in", sorted(_raw(r, "name") for r in credits)], "parenttype": _SI}, _TAX):
        taxes.setdefault(_raw(row, "parent"), []).append(row)
    for note in credits:
        note_lines, note_taxes = by_note.get(_raw(note, "name"), []), taxes.get(_raw(note, "name"), [])
        if (not same_money(note) or _raw(note, "return_against") not in ("", name)
                or any(_raw(line, "sales_invoice_item") not in lines for line in note_lines)):
            return None
        out["lines"] += [(_raw(line, "sales_invoice_item"), _num(line, "stock_qty"), _num(line, "net_amount"))
                         for line in note_lines]
        out["net_total"].append(_num(note, "net_total"))
        out["vat"].append(_vat(note_taxes, vat_head))
        out["grand_total"].append(_num(note, "grand_total"))
        out["figures"] += _figures(note_lines, "net_amount") + _figures(note_taxes, "tax_amount_after_discount_amount")
    return out


__all__ = ["CURRENCY_DIFFERS", "EARLIER_UNUSABLE", "EXCEEDS", "LINE_UNMATCHED", "ORIGINALS_SEVERAL", "UNUSABLE",
           "VAT_DIFFERS", "WRONG_DIRECTION", "compare_refusals"]
