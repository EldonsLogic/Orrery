"""Tenant-branded bilingual customer statement of account HTML (ERP-025 slice 5).

Coordinator's choice under the partner's overnight delegation (2026-12-24): option A, the statement
prints only what the engine's ledger report gives (opening, each entry, the period total, the
closing row and the engine's own closing balance figure, in the customer's account currency), no
running balance computed by us, and it is refused if the closing row disagrees with opening plus
entries. The partner confirms or changes it in the morning. Adding up to compare is a check, never
a printed amount.

The payload mirrors the engine's General Ledger report for one customer (read in a local copy of
erpnext 15.129.2, the pinned version; that the copy is the pinned commit is UNVERIFIED):
``accounts/report/general_ledger/general_ledger.py`` gives an ``Opening`` row, the period's
entries, a ``Total`` row and a ``Closing (Opening + Total)`` row (L410-461, L465-481), each with
``debit_in_account_currency`` and ``credit_in_account_currency``. Entries before the period are
netted into the opening (L561-575); period entries add to the total and the closing on each side
(L577-582); cancelled entries are left out unless asked for (L340-341). An ``is_opening`` entry
dated inside the period is netted into the opening by the engine (L561-575) while the entries list
omits it; such a statement is refused with ``statement_balance_disagrees`` (fails closed).

The closing row is two sums, not a balance, so it carries the engine's own wording "Closing
(Opening + Total)". The report's ``balance`` column (``get_result_as_list``, L627-638) is read on
the closing row only: that row has no ``posting_date``, so its ``balance`` is reset and equals its
own ``debit`` minus ``credit`` (``get_balance``, L657-660). Those two fields are in the report's
presentation currency, which equals the account currency only on the paths of L137-139 and
``report/utils.py`` L166-173, so the figure must equal closing debit minus credit in the printed
columns, else ``statement_closing_balance_disagrees``; the equality is also the currency guard. It
prints as "Closing balance" with its sign, and only that sign says who owes whom: above zero
"Balance due from the customer", below zero "Credit in the customer's favour", nothing at zero.
Each entry needs ``posting_date``,
``voucher_type``, ``voucher_subtype``, ``voucher_no``, the two amounts, ``account_currency``,
``account``, ``company``, ``party_type``, ``party`` and ``is_cancelled``; the wiring adds
``company`` and ``is_cancelled`` from each ledger entry, because the report rows do not carry them.
The header names the one receivable ``account`` the report was run for. The engine itself refuses
account-currency printing only when no account is given (L34-35) and allows several accounts in
one currency (L106-115); one account is required here so that no two accounts are ever added
together. The account is compared, never printed.

Nothing is filtered, sorted, netted or converted: an entry of another company, customer or
currency, a cancelled entry, a date outside the period or going backwards, an unknown document
type, or a total or closing that disagrees is refused with a stable ``StatementRefused.code``.
An entry with zero on both sides prints (the engine's exchange gain or loss journal posts the
customer row with 0 in account currency); an entry with both sides filled is refused (the engine
can merge two rows into one, general_ledger.py L311-324; coordinator's call). Amounts are never a
signed zero, and none may have more than ``MAX_AMOUNT_INTEGER_DIGITS`` integer digits
(``statement_amount_too_long``), the widest that fits its column on an A4 page.
Only allow-listed fields print: no remarks, ``against`` text, user names or contact details. The
engine's document type names are never printed; a closed set maps to catalogue labels. The caller
loads the report with the reader's own rights (wiring slice); this module loads nothing.

The locked layout spec is ``CUSTOMER_STATEMENT_SPEC`` here, like the receipt's. One table with one
``<thead>``, which print engines repeat on each page by their default table styles (not checked in
a print engine yet), and no ``<tfoot>``, so the balances print once. Its labels are UNREVIEWED
Arabic (ADR-0033, ADR-0140): outside dev and test every statement is refused.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import re
from typing import Any, Mapping

from .bilingual_tax_invoice import _esc, _ltr, _render_party_card
from .brand_tokens import resolve_document_branding
from .branded_documents import (
    _bi,
    _footer_region,
    _header_region,
    _lines_head,
    _meta_rows,
    _pair,
    _party_region,
    _title_rows,
)
from .document_layout import (
    LockedLayoutViolation,
    _ar,
    _Spec,
    _verify,
    render_document_shell,
    render_token_block,
)
from .document_reconciliation import (
    CURRENCY_PLACES,
    _number,
    format_amount,
    in_print_context,
    on_grid,
    snapshot_document,
)
from .document_text import MAX_TEXT, DocumentTextError, check_party, clean_text

_KIND = "customer_statement"
DR, CR = "debit_in_account_currency", "credit_in_account_currency"
MAX_ENTRIES = 5000
# The widest amount that fits one line of the 40 mm debit or credit column in the balance rows'
# type (measured in Chrome, A4: 999,999,999,999.999 fits, 13 integer digits wrap). A longer
# amount is refused, never printed cut or wrapped.
MAX_AMOUNT_INTEGER_DIGITS = 12
_AMOUNT_CEILING = Decimal(10) ** MAX_AMOUNT_INTEGER_DIGITS
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
# (voucher_type, voucher_subtype) -> label. The subtype is the engine's
# AccountsController.get_voucher_subtype (controllers/accounts_controller.py L1646-1673): a
# payment's payment_type, a journal's own voucher type, "Credit Note" or "Debit Note" on a sales
# invoice, else the doctype. Anything else is refused, never printed raw (ADR-0016).
_DOCUMENT_TYPES = {
    ("Sales Invoice", "Sales Invoice"): "stmt_invoice",
    ("Sales Invoice", "Credit Note"): "stmt_credit_note",
    ("Sales Invoice", "Debit Note"): "stmt_debit_note",
    ("Payment Entry", "Receive"): "stmt_payment",
    ("Payment Entry", "Pay"): "stmt_refund",
}
_JOURNAL = "Journal Entry"  # any journal subtype prints as an adjustment

CUSTOMER_STATEMENT_SPEC = _Spec(
    ("header", "seller", "buyer", "lines", "footer"),
    {
        "header": _ar("statement_from", "statement_to", "currency"),
        "seller": _ar("seller"),
        "buyer": _ar("customer"),
        "lines": _ar("entry_date", "document_type", "document_number", "debit", "credit",
                     "opening_balance", "period_total", "closing_totals", "closing_balance"),
    },
)


class StatementRefused(ValueError):
    """The ledger data cannot print as a correct statement; ``code`` is stable, the reason not."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(f"{code}: {reason}")
        self.code = code


def verify_customer_statement_layout(document_html: str) -> list[str]:
    """Every deviation from the locked statement layout (empty means compliant)."""
    try:
        return _verify(document_html, _KIND, CUSTOMER_STATEMENT_SPEC)
    except RecursionError:  # hostile nesting depth: fail closed
        return ["document is nested too deeply to verify"]


def _text(where: str, value: Any) -> str:
    """Plain text as in the ERP-017 emails: no control, format, bidi or invisible characters."""
    try:
        return clean_text(where, value, MAX_TEXT)
    except DocumentTextError as exc:
        raise StatementRefused("statement_invalid", str(exc)) from None


def _date(where: str, value: Any) -> date:
    """A real date as YYYY-MM-DD after the text rule; the reason never repeats the value."""
    text = _text(where, value)
    try:
        if _DATE.fullmatch(text):
            return date.fromisoformat(text)
    except ValueError:
        pass
    raise StatementRefused("statement_invalid", f"{where} must be a real date as YYYY-MM-DD")


def _check_party(data: Mapping[str, Any], key: str) -> None:
    """Every text the shared card prints is checked here, so the card never sees bad text."""
    try:
        check_party(key, data.get(key))
    except DocumentTextError as exc:
        raise StatementRefused("statement_invalid", str(exc)) from None


def _amount(value: Any, label: str, places: int, *, signed: bool = False) -> Decimal:
    """One amount as given: valid, on the grid, never a signed zero, and narrow enough to print."""
    errors: list[str] = []  # these echo the raw value: never part of the reason
    number = _number(value, label, errors)
    if number is None:
        raise StatementRefused("statement_amount_invalid", f"{label} is not a valid amount")
    if (number.is_signed() and (number == 0 or not signed)) or not on_grid(number, places):
        raise StatementRefused("statement_amount_invalid",
                               f"{label} is negative, a signed zero or off grid")
    if abs(number) >= _AMOUNT_CEILING:
        raise StatementRefused("statement_amount_too_long",
                               f"{label} has more than {MAX_AMOUNT_INTEGER_DIGITS} integer digits "
                               "and would not fit its column")
    return number


def _sides(row: Any, where: str, places: int) -> tuple[Decimal, Decimal]:
    """The row's debit and credit as given: each present, non-negative and on the grid."""
    if not isinstance(row, Mapping):
        raise StatementRefused("statement_invalid", f"{where} must be a mapping")
    return (_amount(row.get(DR), f"{where} {DR}", places),
            _amount(row.get(CR), f"{where} {CR}", places))


def _header(data: Mapping[str, Any]) -> tuple[date, date, str, int]:
    if data.get("party_type") != "Customer":
        raise StatementRefused("statement_party_not_customer", "the party must be a customer")
    for key in ("company", "party", "account"):
        _text(key, data.get(key))
    start, end = _date("from_date", data.get("from_date")), _date("to_date", data.get("to_date"))
    if end < start:
        raise StatementRefused("statement_invalid", "to_date is before from_date")
    for party in ("seller", "customer"):
        _check_party(data, party)
    errors = [f"{key} must be a mapping" for key in ("opening", "total", "closing")
              if not isinstance(data.get(key), Mapping)]
    if not isinstance(data.get("entries"), list):
        errors.append("entries must be a list")
    if errors:
        raise StatementRefused("statement_invalid", "; ".join(errors))
    currency = data.get("account_currency")
    if not isinstance(currency, str) or currency not in CURRENCY_PLACES:
        raise StatementRefused("statement_currency_unsupported", "the currency is not supported")
    return start, end, currency, CURRENCY_PLACES[currency]


def _document_type(entry: Mapping[str, Any], where: str) -> str:
    vtype, subtype = entry.get("voucher_type"), entry.get("voucher_subtype")
    if vtype == _JOURNAL and isinstance(subtype, str) and subtype.strip():
        return "stmt_adjustment"
    key = _DOCUMENT_TYPES.get((vtype, subtype))
    if key is None:
        raise StatementRefused("statement_document_type_unsupported",
                               f"{where} document type cannot print")
    return key


def _check_entry(idx: int, entry: Any, data: Mapping[str, Any], period: tuple[date, date],
                 previous: date | None, places: int) -> tuple[date, Decimal, Decimal, str]:
    where = f"entry {idx}"
    if not isinstance(entry, Mapping):
        raise StatementRefused("statement_invalid", f"{where} must be a mapping")
    for key in ("company", "party_type", "party", "account"):
        if entry.get(key) != data.get(key):
            raise StatementRefused("statement_foreign_entry",
                                   f"{where} belongs to another {key.replace('_', ' ')}")
    flag = entry.get("is_cancelled")
    if type(flag) is not int or flag != 0:
        raise StatementRefused("statement_cancelled_entry",
                               f"{where} is not marked as not cancelled")
    if entry.get("account_currency") != data.get("account_currency"):
        raise StatementRefused("statement_mixed_currency", f"{where} is in another currency")
    _text(f"{where} voucher_no", entry.get("voucher_no"))
    posted = _date(f"{where} posting_date", entry.get("posting_date"))
    if not period[0] <= posted <= period[1]:
        raise StatementRefused("statement_entry_outside_period", f"{where} is outside the period")
    if previous is not None and posted < previous:
        raise StatementRefused("statement_entries_out_of_order", f"{where} goes back in time")
    debit, credit = _sides(entry, where, places)
    # Zero on both sides is allowed: the engine's exchange gain or loss journal posts the customer
    # row with 0 in account currency (erpnext/accounts/utils.py about L2563-2571); the sums below
    # still hold. Both sides filled is refused (coordinator's call, fix round 1).
    if debit and credit:
        raise StatementRefused("statement_amount_invalid", f"{where} has both a debit and a credit")
    return posted, debit, credit, _document_type(entry, where)


def _num(value: Decimal, places: int) -> str:
    return f'<td class="num-col">{_ltr(format_amount(value, places))}</td>'


def _balance_row(key: str, sides: tuple[Decimal, Decimal], places: int) -> str:
    ar, en = _pair(key)
    return (
        '<tr class="grand-row">'
        f'<td class="desc-col" colspan="3"><span class="bi-ar">{_esc(ar)}</span> '
        f'<span class="bi-en">{_esc(en)}</span></td>'
        f"{_num(sides[0], places)}{_num(sides[1], places)}</tr>"
    )


def _closing_balance_row(balance: Decimal, places: int) -> str:
    """The engine's own closing figure, sign as given; who owes whom only from that sign."""
    ar, en = _pair("closing_balance")
    side = ""
    if balance:
        key = "balance_due_from_customer" if balance > 0 else "balance_in_customer_favour"
        side = f'<div class="bi-row">{_bi(key)}</div>'
    return (
        '<tr class="grand-row">'
        f'<td class="desc-col" colspan="3"><span class="bi-ar">{_esc(ar)}</span> '
        f'<span class="bi-en">{_esc(en)}</span>{side}</td>'
        f'<td class="num-col" colspan="2">{_ltr(format_amount(balance, places))}</td></tr>'
    )


def _entry_row(entry: Mapping[str, Any], checked: tuple[date, Decimal, Decimal, str],
               places: int) -> str:
    posted, debit, credit, type_key = checked
    ar, en = _pair(type_key)
    return (
        "<tr>"
        f'<td class="num-col">{_ltr(posted.isoformat())}</td>'
        f'<td class="desc-col"><span class="bi-ar">{_esc(ar)}</span> '
        f'<span class="bi-en">{_esc(en)}</span></td>'
        f'<td class="code-col">{_ltr(str(entry["voucher_no"]).strip())}</td>'
        f"{_num(debit, places)}{_num(credit, places)}</tr>"
    )


@in_print_context
def render_customer_statement_html(
    statement_data: Mapping[str, Any],
    *,
    branding: Any = None,
    entitlements: Mapping[str, Any] | None = None,
) -> str:
    """Tenant-branded bilingual statement of account for one customer, or a refusal.

    Raises ``StatementRefused`` (a ``ValueError``) with a stable code.
    """
    brand = resolve_document_branding(branding, entitlements=entitlements)
    try:
        data = snapshot_document(statement_data)
    except ValueError as exc:
        raise StatementRefused("statement_invalid", str(exc)) from None
    start, end, currency, places = _header(data)
    entries = data["entries"]
    if len(entries) > MAX_ENTRIES:
        raise StatementRefused("statement_too_long", f"more than {MAX_ENTRIES} entries")
    opening = _sides(data["opening"], "opening", places)
    total = _sides(data["total"], "total", places)
    closing = _sides(data["closing"], "closing", places)
    balance = _amount(data["closing"].get("balance"), "closing balance", places, signed=True)
    checked, previous = [], None
    for idx, entry in enumerate(entries, start=1):
        row = _check_entry(idx, entry, data, (start, end), previous, places)
        checked.append(row)
        previous = row[0]
    # Checks only: these sums are compared with the report's own rows and never printed.
    if (sum((r[1] for r in checked), Decimal(0)), sum((r[2] for r in checked), Decimal(0))) \
            != total:
        raise StatementRefused("statement_total_disagrees", "the total disagrees with the entries")
    if (opening[0] + total[0], opening[1] + total[1]) != closing:
        raise StatementRefused("statement_balance_disagrees",
                               "the closing balance is not the opening plus the entries")
    # The engine's closing ``balance`` is its closing ``debit`` minus ``credit`` (get_balance),
    # in the report's presentation currency. Equal to the printed columns' difference means it is
    # in the same currency and agrees; anything else is refused, never corrected.
    if balance != closing[0] - closing[1]:
        raise StatementRefused("statement_closing_balance_disagrees",
                               "the closing balance figure disagrees with the closing row")

    rows = [_balance_row("opening_balance", opening, places)]
    rows += [_entry_row(e, c, places) for e, c in zip(entries, checked)]
    if not entries:
        rows.append(f'<tr><td class="desc-col muted" colspan="5">{_bi("no_entries")}</td></tr>')
    rows += [_balance_row("period_total", total, places),
             _balance_row("closing_totals", closing, places),
             _closing_balance_row(balance, places)]
    head = _lines_head(["entry_date", "document_type", "document_number", "debit", "credit"])
    lines = ('<table class="lines-table" data-locked-region="lines">'
             f'<thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>')
    title = _pair("statement_title")
    meta = [(_pair("statement_from"), _ltr(start.isoformat())),
            (_pair("statement_to"), _ltr(end.isoformat())),
            (_pair("currency"), _ltr(currency))]
    party = str(data["party"]).strip()
    body = (
        _header_region(brand, _title_rows(title, ""), _meta_rows(meta))
        + '<div class="parties-grid">'
        + _party_region("seller", _render_party_card(*_pair("seller"), data["seller"]))
        + _party_region("buyer", _render_party_card(*_pair("customer"), data["customer"]))
        + "</div>" + lines + _footer_region(brand, party)
    )
    document = render_document_shell(
        kind=_KIND,
        title_html=f"{_esc(title[0])} / {_esc(title[1])} — {_esc(party)}",
        token_block=render_token_block(brand.primary_color, brand.accent_color),
        body_html=body,
    )
    problems = verify_customer_statement_layout(document)
    if problems:
        raise LockedLayoutViolation(problems)
    return document


__all__ = [
    "CUSTOMER_STATEMENT_SPEC",
    "MAX_AMOUNT_INTEGER_DIGITS",
    "MAX_ENTRIES",
    "StatementRefused",
    "render_customer_statement_html",
    "verify_customer_statement_layout",
]
