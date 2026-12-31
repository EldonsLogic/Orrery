"""Tenant-branded bilingual customer statement of account HTML (ERP-025 slice 5).

Decision: option A, the coordinator's choice under the partner's overnight delegation
(2026-12-24), accepted by Eldon's line-by-line review of 3d4d7309 ("The rules are right"), with
his item 15 taken as he proposed it (coordinator's choice, the stricter option). The statement
prints only what the engine gives (the ledger report's opening, each entry, the period total and
the closing row, and the engine's balance on the end date, in the customer's account currency),
no running balance computed by us, and it is refused when any of these disagree. Adding up to
compare is a check, never a printed amount.

The payload mirrors the engine's General Ledger report for one customer (read in a local copy of
erpnext 15.129.2, the pinned version; that the copy is the pinned commit is UNVERIFIED):
``accounts/report/general_ledger/general_ledger.py`` gives an ``Opening`` row, the period's
entries, a ``Total`` row and a ``Closing (Opening + Total)`` row (L410-461, L465-481), each with
``debit_in_account_currency`` and ``credit_in_account_currency``. Entries before the period are
netted into the opening (L561-575); period entries add to the total and the closing on each side
(L577-582); cancelled entries are left out unless asked for (L340-341). An ``is_opening`` entry
is netted into the opening and the closing by the engine whatever its date (L561-575), never into
the entries or the total, so one dated inside the period is not listed. Nothing here can see that
case: the closing is netted again each time such an entry is added, so the sums disagree (and
the statement is refused with ``statement_balance_disagrees``) only when the running closing holds
amounts on both sides at that moment; otherwise the page prints the right closing and amount owed
with an opening that is not the balance on the first day and the entry left out. The route's
statement (``document_reader.read_member_statement``) therefore refuses any live opening entry in
the period before the report, always (``statement_opening_entry_in_period``, #1221 review,
Medium 2). The page's statement (``document_reader._statement``) does not count them and still
prints or refuses by these sums, as before. One dated after ``to_date`` enters the report's opening
too but not ``ledger_balance_on_to_date``, so the closing and that balance disagree and it is
refused (on the page and on the route). The closing row is two sums, not a balance, so it
carries the engine's own wording.

The last line is ``ledger_balance_on_to_date``: the sum of the ledger entries for ``account``,
``to_date``, ``party_type`` "Customer", ``party`` and ``company``, debit minus credit in account
currency (the entries the engine's ``get_balance_on``, erpnext ``accounts/utils.py`` L181-307,
counts; the wiring sums them in ``document_reader._ledger_balance``), so above zero the customer
owes. It is compared with the engine's closing row: it prints only when it equals the printed
closing debit minus closing credit, else ``statement_closing_balance_disagrees``. That catches a
report that puts the opening on the wrong side (Eldon: a foreign-currency customer whose true
opening 51.00 shows as 49.00). It prints unsigned beside "Amount you owe" above zero and "Credit
in your favour" below zero, and as 0.00 beside "Nothing owed" at zero; the label comes only from
the figure's sign. (Corrected in ERP-025 slice 6 after Eldon's review of #939, item 4: the last
figure is the sum of the ledger entries compared with the engine's closing row.)

Duties of the caller (wiring slice; nothing here can see them, so they are written down):
- The report gives floats and date objects, and this module refuses both. Convert each amount to
  an exact decimal string on the currency's grid and each date to YYYY-MM-DD, and refuse if that
  conversion moves an amount by more than rounding noise.
- Read ``account_currency`` (header and entries) from the ledger entry or the account, never from
  the report row: the report overwrites it with the currency asked for (general_ledger.py L137,
  L638), so the currency check would compare a value with itself.
- Run the report with ``ignore_err`` (general_ledger.py L254-264): it leaves the exchange gain and
  loss and revaluation journals out, whose customer row carries 0 in account currency (a row with
  zero on both sides still prints here if one comes through).
- Add ``company`` and ``is_cancelled`` to each entry from its ledger entry; the report rows do not
  carry them.
- Pass the seller and customer cards of the rows' own ``company`` and ``party``; nothing here can
  see a wrong one.
- Give as ``ledger_balance_on_to_date`` the sum of the ledger entries the engine's
  ``get_balance_on`` counts (never None arguments, a ledger, not group, account: a group account
  switches it to company currency, L251-262), converted as above. Any difference from the
  engine's closing row is refused (fails closed, never corrected).
- Load the report with the reader's own rights; this module loads nothing.

Each entry needs ``posting_date``, ``voucher_type``, ``voucher_subtype``, ``voucher_no``, the two
amounts, ``account_currency``, ``account``, ``company``, ``party_type``, ``party`` and
``is_cancelled``. The header names the one receivable ``account`` the report was run for. The
engine itself refuses account-currency printing only when no account is given (L34-35) and allows
several accounts in one currency (L106-115); one account is required here so that no two accounts
are ever added together. The account is compared, never printed.

Nothing is filtered, sorted, netted or converted: an entry of another company, customer or
currency, a cancelled entry, a date outside the period or going backwards, a document type that is
unknown or not text, or a total or closing that disagrees is refused with a stable
``StatementRefused.code``. An entry with both sides filled is refused (the engine can merge two
rows into one, general_ledger.py L311-324; coordinator's call). Amounts are never a signed zero,
and none may have more than ``MAX_AMOUNT_INTEGER_DIGITS`` integer digits
(``statement_amount_invalid``): Eldon's review reads the engine's own currency column as holding
no more, and it is the widest that fits its column on an A4 page. Only allow-listed fields print: no remarks, ``against``
text, user names or contact details. The engine's document type names are never printed; a closed
set maps to catalogue labels.

The locked layout spec is ``CUSTOMER_STATEMENT_SPEC`` here, like the receipt's, and
``verify_customer_statement_layout`` adds what a label search cannot see: the five column headings
in order in both languages, both words of the title, and exactly one last line. One table with one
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
    _TreeBuilder,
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
from .payment_receipt import _breakable

_KIND = "customer_statement"
DR, CR = "debit_in_account_currency", "credit_in_account_currency"
MAX_ENTRIES = 5000
# The widest amount that fits one line of the 40 mm debit or credit column in the balance rows'
# type (measured in Chrome, A4: 999,999,999,999.999 fits, 13 integer digits wrap). A longer
# amount is refused as invalid (Eldon's change 1), never printed cut or wrapped.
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
        "header": _ar("statement_title", "statement_from", "statement_to", "currency"),
        "seller": _ar("seller"),
        "buyer": _ar("customer"),
        "lines": _ar("entry_date", "document_type", "document_number", "debit", "credit",
                     "opening_balance", "period_total", "closing_totals"),
    },
)
_HEADINGS = ("entry_date", "document_type", "document_number", "debit", "credit")
# The one last line, chosen only by the sign of the engine's balance on the end date.
_OWED, _IN_FAVOUR, _NOTHING = "amount_you_owe", "credit_in_your_favour", "nothing_owed"
_LAST_LINES = (_OWED, _IN_FAVOUR, _NOTHING)


class StatementRefused(ValueError):
    """The ledger data cannot print as a correct statement; ``code`` is stable, the reason not."""

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(f"{code}: {reason}")
        self.code = code


def _statement_problems(document_html: str, last_line: str | None) -> list[str]:
    """What a label search cannot see: heading order, the whole title and one last line.

    ``last_line`` is the key render chose from the figure's sign (``_last_line``); with it the last
    line must carry exactly that pair, without it (a stored page) any of the three.
    """
    builder = _TreeBuilder()
    builder.feed(document_html)
    builder.close()
    nodes = list(builder.root.walk())
    problems = []
    heads = [[d.content() for d in th.children if d.tag == "div"]
             for n in nodes if n.tag == "thead" for th in n.walk() if th.tag == "th"]
    if heads != [list(_pair(k)) for k in _HEADINGS]:
        problems.append("the column headings are not the locked five in order")
    titles = [(n.attrs.get("class"), n.content()) for n in nodes
              if n.attrs.get("class") in ("doc-title-ar", "doc-title-en")]
    if titles != list(zip(("doc-title-ar", "doc-title-en"), _pair("statement_title"))):
        problems.append("the title is not the locked statement title in both languages")
    rows = [n for n in nodes if n.tag == "tr" and n.inside(lambda p: p.tag == "tbody")]
    last = [n for n in rows if "last-line" in n.attrs.get("class", "").split()]
    allowed = [list(_pair(k)) for k in (_LAST_LINES if last_line is None else (last_line,))
               if k in _LAST_LINES]
    cells = [c for c in last[0].children if c.tag == "td"] if last else []
    words = [s.content() for s in cells[0].children if s.tag == "span"] if cells else []
    if len(last) != 1 or last[0] is not rows[-1] or words not in allowed \
            or cells[0].content().strip() != "".join(words):
        problems.append("the statement must end with exactly one locked last line")
    return problems


def verify_customer_statement_layout(document_html: str, *,
                                     last_line: str | None = None) -> list[str]:
    """Every deviation from the locked statement layout (empty means compliant).

    ``last_line``, when given, is the expected last-line key; an unknown key matches nothing.
    """
    try:
        problems = _verify(document_html, _KIND, CUSTOMER_STATEMENT_SPEC)
        if isinstance(document_html, str) and not problems:
            problems = _statement_problems(document_html, last_line)
        return problems
    except RecursionError:  # hostile nesting depth: fail closed
        return ["document is nested too deeply to verify"]


def _text(where: str, value: Any) -> str:
    """Plain text under ``clean_text``: the ERP-017 emails' character rule plus its row limit."""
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
        raise StatementRefused("statement_amount_invalid",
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
    if not isinstance(vtype, str) or not isinstance(subtype, str):
        raise StatementRefused("statement_document_type_unsupported",
                               f"{where} document type is not text")
    if vtype == _JOURNAL and subtype.strip():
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


def _last_line(balance: Decimal, places: int) -> tuple[str, str]:
    """The ledger sum on the end date: the label from its sign alone, the figure unsigned.

    Returns the label's key (render passes it to the page check) and the row. The label carries
    the direction, so a minus beside "Credit in your favour" would read as a double negative;
    dropping the sign changes no digit of the figure.
    """
    key = _OWED if balance > 0 else _IN_FAVOUR if balance < 0 else _NOTHING
    ar, en = _pair(key)
    return key, (
        '<tr class="grand-row last-line">'
        f'<td class="desc-col" colspan="3"><span class="bi-ar">{_esc(ar)}</span> '
        f'<span class="bi-en">{_esc(en)}</span></td>'
        f'<td class="num-col" colspan="2">{_ltr(format_amount(abs(balance), places))}</td></tr>'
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
        f'<td class="code-col"><bdi dir="ltr">{_breakable(str(entry["voucher_no"]).strip())}'
        "</bdi></td>"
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
    balance = _amount(data.get("ledger_balance_on_to_date"), "ledger_balance_on_to_date", places,
                      signed=True)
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
    # The sum of the ledger entries for the end date (debit minus credit, account currency) must
    # equal the engine's closing row's difference. Anything else is refused, never corrected.
    if balance != closing[0] - closing[1]:
        raise StatementRefused("statement_closing_balance_disagrees",
                               "the closing balance figure disagrees with the closing row")

    last_key, last_row = _last_line(balance, places)
    rows = [_balance_row("opening_balance", opening, places)]
    rows += [_entry_row(e, c, places) for e, c in zip(entries, checked)]
    if not entries:
        rows.append(f'<tr><td class="desc-col muted" colspan="5">{_bi("no_entries")}</td></tr>')
    rows += [_balance_row("period_total", total, places),
             _balance_row("closing_totals", closing, places),
             last_row]
    head = _lines_head(list(_HEADINGS))
    # Print engines repeat the <thead> on every page: later pages carry the customer's name.
    running = _esc(str(data["customer"]["name"]).strip())
    lines = ('<table class="lines-table" data-locked-region="lines">'
             # Fixed layout takes widths from the first row; the name row spans all five, so the
             # widths sit on columns (Eldon's review of #939, item 2).
             f'<colgroup>{"<col/>" * 5}</colgroup><thead>'
             f'<tr class="running-party"><td colspan="5">{running}</td></tr>'
             f'<tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>')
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
    problems = verify_customer_statement_layout(document, last_line=last_key)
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
