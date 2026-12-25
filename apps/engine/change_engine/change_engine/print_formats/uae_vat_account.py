"""Which tax row of a UAE invoice is VAT: the row on the company's VAT output account (CMP-046).

The partner's answer "R. A" (2026-12-24): the accountant names the VAT account before the UAE VAT
file is signed, and the code reads the VAT from that account, never from "the first row with a
rate". Freight, fees and rows on other accounts are not read as VAT; the totals check judges them.
Eldon's question "R" (may a company name its own account, with a start date): his side recommends
"C", the partner's answer is pending, not built (ADR-0148).

* The account is named in one small file, ``apps/engine/compliance/uae/vat_output_account.json``:
  an account number with its account type and root type, signed by the accountant (ADR-0031
  condition 3), pinned by version and SHA-256 like the VAT file (``uae_vat_rates``), the pin saying
  whether it is signed. A draft, unpinned or not-signed-in-the-pin file names no account.
* A company's own account is found by that number inside the company, never by its name text (an
  engine account name carries the company's abbreviation and an owner may rename it). The engine
  refuses a second account with the same number in one company (``Account.validate_account_number``,
  ``erpnext/accounts/doctype/account/account.py``, version 15.129.2, the pinned one). Its UAE VAT
  Settings were not used: one untyped list of accounts per company, which the engine's VAT 201
  report matches against both sales and purchase tax rows (``uae_vat_201.py``, same version).
* A line's rate is the value under the VAT account's key in its ``item_tax_rate``, else the VAT row's
  rate, as the engine itself reads it (``_get_tax_rate``, ``erpnext/controllers/taxes_and_totals.py``
  lines 510-517, 15.129.2). The engine reads that number as a percentage of the line's net amount
  only for a row of type "On Net Total" (``(tax_rate / 100.0) * item.net_amount``, lines 719-725);
  "On Item Quantity" is an amount per piece (line 734) and "Actual" ignores it. So the VAT row must be
  "On Net Total", and every number is divided by 100 (Eldon's Medium 2 on #982). The engine's "N/A"
  mark (``NOT_APPLICABLE_TAX``, ``erpnext/stock/get_item_details.py`` line 59) means no tax from that
  row (``taxes_and_totals.py`` line 700): ignored under another account, refused under the VAT
  account's key. The engine's UAE set-up adds a read-only ``tax_rate`` to a line
  (``erpnext/regional/united_arab_emirates/setup.py``); it is filled from the rows and not read
  here. Nothing is computed or corrected (ADR-0031).
* A tax amount typed by hand (a row of type "Actual", or of a blank or unknown type) on an account
  of type Tax is never VAT this module can check (``typed_on_tax_account``, Eldon's item 3 on
  #1027); beside a right VAT row it gets its own code, ``TYPED_BESIDE_VAT``. On an account whose
  type is blank or cannot be read it is refused with ``UNTYPED`` ("set the type of the account",
  the partner's "OO: A" of 2026-12-24, which narrows "V: B"; ``typed_on_untyped_account``). Freight
  and fee accounts of another type ("Chargeable", ...) are left to the totals check ("V: B"). The
  message names each row by its description (``typed_row_names``); with no row on the VAT account
  at all it is ``ROW_MISSING`` (``typed_code``, Eldon's item 1 on #1049).
* While the VAT rate pin says unsigned, a draft gets at most one warning about its VAT rate
  (``draft_rate_warning``): its rate is not checked (the partner's "EE: A" of 2026-12-24, Eldon's
  "Q: C"), or, with no rate, its VAT typed by hand can never print (review M1 on #1059).

No rate and no account is written here. Standard library and the shared adapter only; this module
must not import the router or the facts module (both import it).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
import hashlib
import html
import json
from pathlib import Path
import re
from typing import Any, Iterable

from .bilingual_tax_invoice import _doc_num_to_dec, _get_attr_or_key
from . import uae_vat_rates as _rates  # its clock and search roots, read at call time
from .uae_vat_rates import VatFileRefused, _no_number, _object, _signoff, _text, _unique

ACCOUNT_FILE = "apps/engine/compliance/uae/vat_output_account.json"
# The pin: the version and SHA-256 of the exact bytes the reviewers saw. A hash, not an account.
# The last value: the pinned file is signed (a test keeps it equal to the file's status).
PINNED_ACCOUNT_FILE = ("0.1.0", "7f525fc25e28ed082b9940da7d2b120f8a81c9f96477fe1e3049a1bc275e41e0", False)
NOT_NAMED = "uae_vat_account_not_named"
NOT_IN_BOOKS = "uae_vat_account_not_in_books"
ROW_MISSING = "uae_vat_row_missing"
ROWS_SEVERAL = "uae_vat_rows_several"
UNREADABLE = "uae_vat_rate_unreadable"
NOT_PERCENTAGE = "uae_vat_row_not_percentage"
# A typed amount on another tax account beside a right VAT row (rows "3, 5" of the read of #1027).
TYPED_BESIDE_VAT = "uae_tax_row_typed_beside_vat"
UNTYPED = "uae_tax_row_account_type_blank"  # a typed amount on an account without a type ("OO: A")
RATE_UNCHECKED = "uae_vat_rate_not_checked_draft"  # the draft warning while the rate pin is unsigned
TYPED_UNCHECKED = "uae_vat_typed_not_printable_draft"  # the same, for VAT typed by hand without a rate
# The codes whose message names the account number to look for (Eldon's Low 7 on #982).
NUMBERED = frozenset({NOT_IN_BOOKS, ROW_MISSING, ROWS_SEVERAL, NOT_PERCENTAGE})
NOT_APPLICABLE = "N/A"  # the engine's mark, kept as None in a line's map
_ON_NET_TOTAL = "On Net Total"
# The engine computes a row's amount from its rate for these types; any other row's amount is typed.
_RATE_KINDS = frozenset({_ON_NET_TOTAL, "On Previous Row Amount", "On Previous Row Total", "On Item Quantity"})
_TAX_TYPE = "Tax"
_TAG_RE = re.compile(r"<[^>]*>")
_OPEN_TAG_RE = re.compile(r"<[^>]*$")  # a tag the cut left open
# Controls (C0 and C1 other than white space), the zero-width space, and direction overrides and
# isolates; Arabic letters and marks, and the joiners, stay.
_HIDDEN_RE = re.compile("[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f\u200b\u202a-\u202e\u2066-\u2069]")
_RAW_CHARS = 300  # the raw text is cut first, so the tag search stays short
_NAME_CHARS = 60
_MAX_BYTES = 16 * 1024
_NUMBER_RE = re.compile(r"[0-9][0-9.\-]{0,19}")
_SEMVER_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_TOP_KEYS = frozenset({"status", "version", "review", "country", "signoffs", "vat_output_account"})
_ACCOUNT_KEYS = frozenset({"account_number", "account_type", "root_type", "label", "note"})


def parse_account_file(text: str, today: date | None = None) -> dict[str, Any]:
    """The checked content: ``version``, ``reviewed`` and the account's ``number``, ``type`` and
    ``root``. Raises ``VatFileRefused`` on anything unknown, as the VAT file's reader does."""
    today = _rates._today() if today is None else today
    try:
        doc = json.loads(text, object_pairs_hook=_unique, parse_float=_no_number,
                         parse_int=_no_number, parse_constant=_no_number)
    except VatFileRefused:
        raise
    except (ValueError, RecursionError) as exc:
        raise VatFileRefused("not readable JSON") from exc
    doc = _object(doc, _TOP_KEYS, "file")
    if doc["country"] != "AE" or doc["status"] not in ("draft", "reviewed") \
            or doc["review"] not in ("unreviewed", "reviewed"):
        raise VatFileRefused("country, status or review: unknown value")
    if not isinstance(doc["version"], str) or not _SEMVER_RE.fullmatch(doc["version"]):
        raise VatFileRefused("version: not a semantic version")
    signed = _signoff(_object(doc["signoffs"], frozenset({"accountant"}), "signoffs")["accountant"],
                      "signoffs.accountant", today)
    reviewed = doc["status"] == "reviewed"
    if reviewed and not (signed and doc["review"] == "reviewed"):
        raise VatFileRefused("status: reviewed without the accountant's sign-off")
    account = _object(doc["vat_output_account"], _ACCOUNT_KEYS, "vat_output_account")
    number = account["account_number"]
    if not isinstance(number, str) or not _NUMBER_RE.fullmatch(number):
        raise VatFileRefused("vat_output_account.account_number: not an account number")
    label = _object(account["label"], frozenset({"ar", "en"}), "vat_output_account.label")
    for key, value in (("account_type", account["account_type"]), ("root_type", account["root_type"]),
                       ("note", account["note"]), ("label.ar", label["ar"]), ("label.en", label["en"])):
        _text(value, f"vat_output_account.{key}")
    return {"version": doc["version"], "reviewed": reviewed, "number": number,
            "type": account["account_type"], "root": account["root_type"]}


def named_account(roots: Iterable[Path] | None = None) -> dict[str, Any] | None:
    """The account the signed, pinned file names; None when the file is missing, unreadable,
    unpinned or not reviewed."""
    for root in _rates.search_roots() if roots is None else roots:
        path = root / ACCOUNT_FILE
        if not path.is_file():
            continue
        try:
            if not path.resolve().is_relative_to(root.resolve()):
                return None
            data = path.read_bytes()
            if len(data) > _MAX_BYTES or hashlib.sha256(data).hexdigest() != PINNED_ACCOUNT_FILE[1]:
                return None
            content = parse_account_file(data.decode("utf-8"))
        except (VatFileRefused, OSError, UnicodeDecodeError):
            return None
        signed = len(PINNED_ACCOUNT_FILE) > 2 and PINNED_ACCOUNT_FILE[2] is True
        return content if signed and content["reviewed"] and content["version"] == PINNED_ACCOUNT_FILE[0] \
            else None
    return None


def named_number() -> str | None:
    """The account number the signed file names, for a message; None without one."""
    named = named_account()
    return named["number"] if named else None


def _find_company_account(fm: Any, company: Any, named: Mapping[str, Any]) -> str | None:
    """``company_account``, but a read that fails raises instead of giving None."""
    if not company or fm is None:
        return None
    rows = fm.db.get_all("Account", filters={"company": company, "account_number": named["number"]},
                         fields=["name", "company", "account_number", "account_type", "root_type", "is_group"])
    found = [_get_attr_or_key(row, "name") for row in rows
             if _get_attr_or_key(row, "company") == company
             and _get_attr_or_key(row, "account_number") == named["number"]
             and _get_attr_or_key(row, "account_type") == named["type"]
             and _get_attr_or_key(row, "root_type") == named["root"]
             and not _get_attr_or_key(row, "is_group")]
    return found[0] if len(found) == 1 and isinstance(found[0], str) and found[0] else None


def company_account(fm: Any, company: Any, named: Mapping[str, Any]) -> str | None:
    """The name of the company's one account with the named number, type and root, not a group;
    None when there is none, more than one, or the records cannot be read. Read with the system's
    rights on purpose, as the Company country: an unreadable account must refuse, never skip."""
    try:
        return _find_company_account(fm, company, named)
    except Exception:
        return None


def fraction(value: Any) -> Decimal:
    """A posted rate as the engine reads it: a percentage, always divided by 100 (``0.05`` is
    0.05 %). Raises on anything that is not a finite number, an overflow included."""
    dec = _doc_num_to_dec(value, "rate")
    if not dec.is_finite():
        raise ValueError("rate: not finite")
    return (dec / Decimal(100)).normalize()


def item_tax_map(raw: Any) -> dict[str, Decimal | None]:
    """A line's ``item_tax_rate`` as account -> fraction, the engine's ``N/A`` as None. Blank is
    ``{}``. Raises ``ValueError`` (or an arithmetic error) on text that is not one JSON object, a
    repeated key or any other value that is not a finite number."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return {}
    if isinstance(raw, str):
        def no_repeat(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            if len({key for key, _ in pairs}) != len(pairs):
                raise ValueError("item_tax_rate: a repeated key")
            return dict(pairs)
        raw = json.loads(raw, object_pairs_hook=no_repeat)
    if not isinstance(raw, Mapping):
        raise ValueError("item_tax_rate: not an object")
    return {str(key): None if value == NOT_APPLICABLE else fraction(value) for key, value in raw.items()}


def _nonzero_rate(value: Any) -> bool:
    return value not in (None, "") and fraction(value) != 0


def _has_amount(row: Any) -> bool:
    try:
        return any(_get_attr_or_key(row, name) not in (None, "")
                   and _doc_num_to_dec(_get_attr_or_key(row, name), name) != 0
                   for name in ("tax_amount", "tax_amount_after_discount_amount"))
    except (ValueError, TypeError, ArithmeticError):
        return True


def carries_rate(doc: Any) -> bool:
    """True when a tax row or an ``item_tax_rate`` value carries a rate other than 0, or a value
    cannot be read (fail closed). ``N/A`` is no rate."""
    try:
        return any(_nonzero_rate(_get_attr_or_key(row, "rate")) for row in _get_attr_or_key(doc, "taxes") or []) \
            or any(value not in (None, Decimal(0)) for item in _get_attr_or_key(doc, "items") or []
                   for value in item_tax_map(_get_attr_or_key(item, "item_tax_rate")).values())
    except (ValueError, TypeError, ArithmeticError, RecursionError):
        return True


def _account_type(fm: Any, company: Any, head: Any) -> str | None:
    """The account type of ``head`` inside ``company`` ("" when blank); None when the account is
    not found once in that company or cannot be read. Read with the system's rights, as above."""
    if not company or not isinstance(head, str) or not head or fm is None:
        return None
    try:
        rows = fm.db.get_all("Account", filters={"name": head, "company": company},
                             fields=["name", "company", "account_type"])
        found = [row for row in rows
                 if _get_attr_or_key(row, "name") == head and _get_attr_or_key(row, "company") == company]
    except Exception:
        return None
    if len(found) != 1:
        return None
    kind = _get_attr_or_key(found[0], "account_type")
    return "" if kind is None else kind if isinstance(kind, str) else None


Rows = list[tuple[int, Any]]


def typed_rows(doc: Any, fm: Any) -> tuple[Rows, Rows]:
    """(position among all tax rows, row) of each tax row with an amount typed by hand (type
    "Actual", blank or unknown): those on an account of type Tax, and those on an account whose type
    is blank or cannot be read (fail closed). Each row's account type is read once, so a read that
    fails puts the row in the second list, never in neither (item 1 of Eldon's side's read of #1059);
    one check takes every answer, its row names included, from one call."""
    company, on_tax, untyped = _get_attr_or_key(doc, "company"), [], []
    for index, row in enumerate(_get_attr_or_key(doc, "taxes") or [], start=1):
        if _get_attr_or_key(row, "charge_type") in _RATE_KINDS or not _has_amount(row):
            continue
        kind = _account_type(fm, company, _get_attr_or_key(row, "account_head"))
        if kind == _TAX_TYPE:
            on_tax.append((index, row))
        elif kind in (None, ""):
            untyped.append((index, row))
    return on_tax, untyped


def _typed_rows(doc: Any, fm: Any, untyped: bool = False) -> Rows:
    return typed_rows(doc, fm)[1 if untyped else 0]


def typed_on_tax_account(doc: Any, fm: Any) -> bool:
    """True when a tax row with an amount typed by hand (type "Actual", blank or unknown) is on an
    account of type Tax. Whether the VAT account file is signed, and whether the books hold its
    number, does not matter here (Eldon's item 3 on #1027)."""
    return bool(_typed_rows(doc, fm))


def typed_on_untyped_account(doc: Any, fm: Any) -> bool:
    """True when such a row is on an account whose type is blank or cannot be read ("OO: A"). A row
    on an account of another type (freight "Chargeable", "Expense Account") is not refused ("V: B")."""
    return bool(_typed_rows(doc, fm, untyped=True))


def draft_rate_warning(doc: Any, fm: Any) -> str | None:
    """The one draft warning about the VAT rate while the rate pin says unsigned (so no rate is
    usable, Eldon's item 1 on #1027), else None; once the pin says signed, posting decides.
    ``RATE_UNCHECKED`` when the invoice carries a rate, or a value that cannot be read: the print
    refuses it for that reason ("EE: A"). Otherwise ``TYPED_UNCHECKED`` when a tax amount is typed on
    an account of type Tax, or of a blank or unreadable type, and the total tax is not 0 or cannot be
    read: with no rate the lines carry no VAT, so the print refuses it in every state of the files
    (review M1 on #1059, the coordinator's choice under the partner's delegation, 2026-12-25). A row
    on an account of another type is not warned ("V: B")."""
    if _rates.pinned_signed():
        return None
    if carries_rate(doc):
        return RATE_UNCHECKED
    try:  # read as the print reads it (``uae_invoice_routing._refusals``)
        total = _doc_num_to_dec(_get_attr_or_key(doc, "total_taxes_and_charges", 0), "total_taxes_and_charges")
    except (ValueError, TypeError, ArithmeticError):
        total = None
    return TYPED_UNCHECKED if total != 0 and any(typed_rows(doc, fm)) else None


def warn(fm: Any, codes: list[str]) -> None:
    """One message of these catalogue codes' English words. The catalogue is loaded only when there
    is something to say, and a failure to load or show it never stops a save (item 2 of Eldon's
    side's read of #1059)."""
    if not codes or not hasattr(fm, "msgprint"):
        return
    try:
        from .document_labels import DOCUMENT_LABELS

        fm.msgprint(" ".join(DOCUMENT_LABELS[code][1] for code in codes))
    except Exception:
        return


def typed_code(doc: Any, fm: Any) -> str:
    """The code for a tax amount typed on an account of type Tax, by the rows on the VAT account:
    ``TYPED_BESIDE_VAT`` beside exactly one row of type "On Net Total" (its rate, 0 included, is judged
    elsewhere); ``ROW_MISSING`` when the company holds the named account and no row is on it (its
    words fit a fee too, Eldon's item 1 on #1049); else ``NOT_PERCENTAGE``, also when the account is
    not named or not in the books."""
    named = named_account()
    account = company_account(fm, _get_attr_or_key(doc, "company"), named) if named else None
    if not account:
        return NOT_PERCENTAGE
    rows = [row for row in _get_attr_or_key(doc, "taxes") or [] if _get_attr_or_key(row, "account_head") == account]
    if not rows:
        return ROW_MISSING
    return TYPED_BESIDE_VAT if len(rows) == 1 and _get_attr_or_key(rows[0], "charge_type") == _ON_NET_TOTAL \
        else NOT_PERCENTAGE


def typed_row_names(doc: Any, fm: Any, untyped: bool = False, rows: Rows | None = None) -> list[str]:
    """Each typed row of ``typed_on_tax_account`` (with ``untyped``, of ``typed_on_untyped_account``;
    ``rows``: those the check itself judged, from its one ``typed_rows`` call) for a message: its
    description as the person typed it, as plain text, quoted and HTML-escaped (the engine shows a
    refusal as HTML); a blank one by its position ("#2"). The engine may fill
    the description from the account head with its number in front ("2300 - City Fee",
    ``accounts.js`` line 84 and ``accounts_controller.py`` line 1514, 15.129.2): that leading number
    of the row's own account is dropped, no other text, and a text that is only the start of
    "<number> - " is named by its position (fix-check N1 on #1049). The raw text is cut to 300
    characters before the tags are read; C0 and C1 controls other than white space, U+200B, and the
    direction embeddings, overrides and isolates (U+202A-202E, U+2066-2069) are dropped, while the
    marks U+200E, U+200F, U+061C and U+FEFF are kept (review L2, L3 on #1049)."""
    names = []
    for index, row in _typed_rows(doc, fm, untyped) if rows is None else rows:
        raw = str(_get_attr_or_key(row, "description") or "")
        raw = raw if len(raw) <= _RAW_CHARS else _OPEN_TAG_RE.sub("", raw[:_RAW_CHARS])
        text = " ".join(_HIDDEN_RE.sub("", _TAG_RE.sub(" ", raw)).split())
        number = str(_get_attr_or_key(row, "account_head") or "").split(" - ")[0].strip()
        if _NUMBER_RE.fullmatch(number) and (text + " ").startswith(number + " - "):
            text = text[len(number) + 3:].strip()
        elif _NUMBER_RE.fullmatch(number) and (number + " - ").startswith(text):
            text = ""  # only the start of the row's own number: never shown
        text = text if len(text) <= _NAME_CHARS else text[:_NAME_CHARS - 1] + "\u2026"
        names.append(f'"{html.escape(text)}"' if text else f"#{index}")
    return names


def line_rates(doc: Any, fm: Any) -> tuple[list[Decimal] | None, str | None, Any]:
    """``(rates, None, vat_row)``: each line's VAT rate read from the company's VAT account, and the
    VAT row; otherwise ``(None, code, None)``. An invoice where no tax row and no ``item_tax_rate``
    value carries a rate other than 0 needs no account: every line at 0 and no VAT row, as before
    this slice (a freight row with an amount and no rate included; the layout's totals check judges
    it). Only a row with an amount on the named account that is not "On Net Total" (VAT typed as an
    amount) is refused there, when that account is found, and ``NOT_IN_BOOKS`` when the read of the
    account fails (item 1 of Eldon's side's read of #1059: a failed read never lets an amount
    through); at posting ``typed_rows`` also refuses such a row on any account of type Tax, and on
    one without a type."""
    taxes, items = _get_attr_or_key(doc, "taxes") or [], _get_attr_or_key(doc, "items") or []
    if not carries_rate(doc):
        named = named_account() if any(_has_amount(row) for row in taxes) else None
        try:
            account = _find_company_account(fm, _get_attr_or_key(doc, "company"), named) if named else None
        except Exception:
            return None, NOT_IN_BOOKS, None
        if account and any(_get_attr_or_key(row, "account_head") == account and _has_amount(row)
                           and _get_attr_or_key(row, "charge_type") != _ON_NET_TOTAL for row in taxes):
            return None, NOT_PERCENTAGE, None
        return [Decimal(0)] * len(items), None, None
    try:
        maps = [item_tax_map(_get_attr_or_key(item, "item_tax_rate")) for item in items]
        named = named_account()
        if named is None:
            return None, NOT_NAMED, None
        account = company_account(fm, _get_attr_or_key(doc, "company"), named)
        if account is None:
            return None, NOT_IN_BOOKS, None
        rows = [row for row in taxes if _get_attr_or_key(row, "account_head") == account]
        if len(rows) > 1:
            return None, ROWS_SEVERAL, None
        if not rows:
            # Tax on other accounts only, or a line that says it is taxed: none of it is VAT here.
            return None, ROW_MISSING, None
        if _get_attr_or_key(rows[0], "charge_type") != _ON_NET_TOTAL:
            return None, NOT_PERCENTAGE, None  # its number is not a percentage of the net amount
        raw_row = _get_attr_or_key(rows[0], "rate")
        row_rate = fraction(raw_row) if raw_row not in (None, "") else Decimal(0)
        # The value under the VAT account's key, else the row's; "N/A" there is refused.
        rates = [line_map.get(account, row_rate) for line_map in maps]
        if None in rates:
            raise ValueError("item_tax_rate: N/A under the VAT account")
    except (ValueError, TypeError, ArithmeticError, RecursionError):
        return None, UNREADABLE, None
    return rates, None, rows[0]


__all__ = ["ACCOUNT_FILE", "NOT_IN_BOOKS", "NOT_NAMED", "NOT_PERCENTAGE", "NUMBERED", "PINNED_ACCOUNT_FILE",
           "RATE_UNCHECKED", "ROWS_SEVERAL", "ROW_MISSING", "TYPED_BESIDE_VAT", "TYPED_UNCHECKED", "UNREADABLE",
           "UNTYPED", "carries_rate", "company_account", "draft_rate_warning", "fraction", "item_tax_map",
           "line_rates", "named_account", "named_number", "parse_account_file", "typed_code",
           "typed_on_tax_account", "typed_on_untyped_account", "typed_row_names", "typed_rows", "warn"]
