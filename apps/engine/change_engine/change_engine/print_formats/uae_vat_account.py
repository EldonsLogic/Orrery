"""Which tax row of a UAE invoice is VAT: the row on the company's VAT output account (CMP-046).

The partner's answer "R. A" (2026-12-24): the accountant names the VAT account before the UAE VAT
file is signed, and the code reads the VAT from that account, never from "the first row with a
rate". Freight, fees and rows on other accounts are not read as VAT; the totals check judges them.
Eldon's question "R" (may a company name its own account, with a start date): the partner answered
"1: A" on 2026-12-25 (the card's option A: "yes, once an accountant has confirmed it, with a start
date; our number stays the default"; the sentence posted on #1027 has no start date); a company's
own account is not built yet (ADR-0148).

* The account is named in one small file, ``apps/engine/compliance/uae/vat_output_account.json``:
  an account number with its account type and root type, signed by the accountant (ADR-0031
  condition 3), pinned by version and SHA-256 like the VAT file (``uae_vat_rates``), the pin saying
  whether it is signed. A draft, unpinned or not-signed-in-the-pin file names no account. It may
  name a number per period, each from its start date to the day before the next start (Eldon's
  Medium 3 on #982); an invoice is judged by the number in force on its date of supply, the date
  that also picks its VAT rate (``custom_uae_supply_date``), so a later number leaves older invoices
  printable.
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
* A tax amount typed by hand (a row of type "Actual", "On Item Quantity" (an amount per piece), or of
  a blank or unknown type; with no rate anywhere also a row computed as a share, "On Net Total",
  "On Previous Row Total" or "On Previous Row Amount") on an account of type Tax is never VAT this
  module can check (``typed_on_tax_account``, Eldon's item 3 on #1027); beside a right VAT row it gets its own code, ``TYPED_BESIDE_VAT``. On an account whose
  type is blank or cannot be read it is refused with ``UNTYPED`` ("set the type of the account",
  the partner's "OO: A" of 2026-12-24, which narrows "V: B"; ``typed_on_untyped_account``). Freight
  and fee accounts of another type ("Chargeable", ...) are left to the totals check ("V: B"). The
  message names each row by its description (``typed_row_names``); with no row on the VAT account
  at all it is ``ROW_MISSING`` (``typed_code``, Eldon's item 1 on #1049).
* While the VAT rate pin says unsigned, a draft is warned about its VAT rate (``draft_rate_warning``):
  its rate is not checked (the partner's "EE: A" of 2026-12-24, Eldon's "Q: C"), and its VAT typed by
  hand usually cannot print (review M1 on #1059, confirmed by the partner for VAT typed only as an
  amount, "8 to 10 ok"; beside a rate, line 4 of Eldon's side's read of #1059 at b2122741).
* Once both files are signed, beside the VAT row only the VAT may carry tax worked out from a rate
  on an account of type Tax (card 15, option A, 2026-12-26), of a blank type (the partner's "A for all
  as recommended", 2026-12-26 14:11:33Z) or of a type that cannot be read (fail closed): ``OTHER_TAX``,
  the third list of ``tax_rows``. Unsigned rate pin: a draft with two such rows is warned (``OTHER_TAX_UNCHECKED``).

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

from .bilingual_tax_invoice import _doc_num_to_dec, _format_issue_date, _get_attr_or_key
from . import uae_vat_rates as _rates  # its clock and search roots, read at call time
from .rules_stamp import NOT_THE_PINNED_FILE, note
from .uae_vat_rates import VatFileRefused, _day, _no_number, _object, _signoff, _text, _unique

ACCOUNT_FILE = "apps/engine/compliance/uae/vat_output_account.json"
# The pin: the version and SHA-256 of the exact bytes the reviewers saw. A hash, not an account.
# The last value: the pinned file is signed (a test keeps it equal to the file's status).
PINNED_ACCOUNT_FILE = ("0.2.0", "e1fbb221a1eb505ef32f2f5684d0a48c66d3b1008cfc22887d9e0b21e03b4270", False)
SUPPLY_DATE_FIELD = "custom_uae_supply_date"  # as in ``uae_invoice_facts`` (a test keeps them equal)
NOT_NAMED = "uae_vat_account_not_named"
NOT_IN_FORCE = "uae_vat_account_not_in_force"  # signed file, but no number in force on the date of supply
NOT_APPLICABLE_LINE = "uae_vat_line_not_applicable"  # "N/A" under the VAT account beside a rate
NOT_IN_BOOKS = "uae_vat_account_not_in_books"
ROW_MISSING = "uae_vat_row_missing"
ROWS_SEVERAL = "uae_vat_rows_several"
UNREADABLE = "uae_vat_rate_unreadable"
NOT_PERCENTAGE = "uae_vat_row_not_percentage"
# A typed amount on another tax account beside a right VAT row (rows "3, 5" of the read of #1027).
TYPED_BESIDE_VAT = "uae_tax_row_typed_beside_vat"
UNTYPED = "uae_tax_row_account_type_blank"  # a typed amount on an account without a type ("OO: A")
RATE_UNCHECKED = "uae_vat_rate_not_checked_draft"  # the draft warning while the rate pin is unsigned
TYPED_UNCHECKED = "uae_vat_typed_not_printable_draft"  # the same, for a tax amount typed by hand
OTHER_TAX = "uae_tax_row_on_other_tax_account"  # tax beside the VAT row on another account of type Tax
OTHER_TAX_UNCHECKED = "uae_tax_rows_other_tax_account_draft"  # the same, warned on a draft while unsigned
# The codes whose message names the account number to look for (Eldon's Low 7 on #982).
NUMBERED = frozenset({NOT_IN_BOOKS, ROW_MISSING, ROWS_SEVERAL, NOT_PERCENTAGE})
NOT_APPLICABLE = "N/A"  # the engine's mark, kept as None in a line's map
_ON_NET_TOTAL = "On Net Total"
# The engine computes a row's amount as a share of an amount for these types; any other row's amount
# is typed. "On Item Quantity" (an amount per piece) is always judged as typed (Eldon's side's
# Medium on #1027 and #1059); these three only when the invoice carries no rate (``typed_rows``).
_RATE_KINDS = frozenset({_ON_NET_TOTAL, "On Previous Row Amount", "On Previous Row Total"})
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
_TOP_KEYS = frozenset({"status", "version", "review", "country", "signoffs", "vat_output_accounts"})
_ACCOUNT_KEYS = frozenset({"account_number", "account_type", "root_type", "valid_from", "label", "note"})


def parse_account_file(text: str, today: date | None = None) -> dict[str, Any]:
    """The checked content: ``version``, ``reviewed`` and ``accounts``, each with its start date
    ``from``, ``number``, ``type`` and ``root``, in the file's order. Each start must be later than the
    one before it: two entries for one date, or an earlier one after a later one, refuse the file, and
    an entry has no end of its own, so a gap cannot be written. Raises ``VatFileRefused`` on anything
    unknown, as the VAT file's reader does."""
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
    entries, accounts = doc["vat_output_accounts"], []
    if not isinstance(entries, list) or not entries:
        raise VatFileRefused("vat_output_accounts: no account")
    for index, raw in enumerate(entries):
        at = f"vat_output_accounts[{index}]"
        account = _object(raw, _ACCOUNT_KEYS, at)
        number = account["account_number"]
        if not isinstance(number, str) or not _NUMBER_RE.fullmatch(number):
            raise VatFileRefused(f"{at}.account_number: not an account number")
        label = _object(account["label"], frozenset({"ar", "en"}), f"{at}.label")
        for key, value in (("account_type", account["account_type"]), ("root_type", account["root_type"]),
                           ("note", account["note"]), ("label.ar", label["ar"]), ("label.en", label["en"])):
            _text(value, f"{at}.{key}")
        start = _day(account["valid_from"], f"{at}.valid_from")
        if accounts and start <= accounts[-1]["from"]:
            raise VatFileRefused(f"{at}.valid_from: not after the start before it")
        accounts.append({"from": start, "number": number, "type": account["account_type"],
                         "root": account["root_type"]})
    return {"version": doc["version"], "reviewed": reviewed, "accounts": accounts}


def signed_accounts(roots: Iterable[Path] | None = None,
                    seen: dict[str, Any] | None = None) -> list[dict[str, Any]] | None:
    """The accounts the signed, pinned file names, by start date; None when the file is missing,
    unreadable, unpinned or not reviewed. ``seen``: the state of this read and the identity of the
    bytes read go there for the rules stamp (``rules_stamp``)."""
    for root in _rates.search_roots() if roots is None else roots:
        path = root / ACCOUNT_FILE
        if not path.is_file():
            continue
        read = note(seen, "accountFile", state="unreadable", sha256=None, version=None, signed=False)
        try:
            if not path.resolve().is_relative_to(root.resolve()):
                return None
            data = path.read_bytes()
            read.update(state="read", sha256=hashlib.sha256(data).hexdigest())
            if read["sha256"] != PINNED_ACCOUNT_FILE[1]:
                read.update(state=NOT_THE_PINNED_FILE)
                return None
            if len(data) > _MAX_BYTES:
                return None
            content = parse_account_file(data.decode("utf-8"))
        except (VatFileRefused, OSError, UnicodeDecodeError):
            return None
        signed = len(PINNED_ACCOUNT_FILE) > 2 and PINNED_ACCOUNT_FILE[2] is True
        usable = signed and content["reviewed"] and content["version"] == PINNED_ACCOUNT_FILE[0]
        read.update(version=content["version"], signed=usable)
        return content["accounts"] if usable else None
    note(seen, "accountFile", state="not_found", sha256=None, version=None, signed=False)
    return None


def in_force(accounts: list[dict[str, Any]], day: Any) -> dict[str, Any] | None:
    """The entry in force on ``day``: the last one that starts on or before it (``accounts`` are in
    the order of their starts). None before the first start, or when ``day`` is not a ``date``."""
    if type(day) is not date:
        return None
    found = None
    for entry in accounts:
        if entry["from"] <= day:
            found = entry
    return found


def supply_day(doc: Any) -> date | None:
    """The invoice's date of supply, read as posting and the print read it (``canonical_date``);
    None when it is blank or not a date."""
    value = _get_attr_or_key(doc, SUPPLY_DATE_FIELD)
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(_format_issue_date(value))
    except (TypeError, ValueError):
        return None


def named_account(doc: Any, seen: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str | None]:
    """``(account, None)``: the account in force on the invoice's date of supply; otherwise
    ``(None, NOT_NAMED)`` without a signed file (checked first, so nothing changes while the file is
    unsigned), or ``(None, NOT_IN_FORCE)`` when the date is blank, not a date or before the first
    start. Never a guess. ``seen``: for the rules stamp (``signed_accounts``)."""
    accounts = signed_accounts(seen=seen)
    if accounts is None:
        return None, NOT_NAMED
    entry = in_force(accounts, supply_day(doc))
    return (entry, None) if entry else (None, NOT_IN_FORCE)


def named_number(doc: Any) -> str | None:
    """The account number in force for this invoice, for a message; None without one."""
    return (named_account(doc)[0] or {}).get("number")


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


def tax_rows(doc: Any, fm: Any, rated: bool | None = None, shares: bool = False,
             vat_head: Any = None) -> tuple[Rows, Rows, Rows]:
    """(position among all tax rows, row) of each tax row with an amount typed by hand (type
    "Actual", "On Item Quantity", blank or unknown): those on an account of type Tax, and those on an
    account whose type is blank or cannot be read (fail closed). Each row's account type is read once,
    so a read that fails puts the row in the second list, never in neither (item 1 of Eldon's side's
    read of #1059); one check takes every answer, its row names included, from one call. A row of a
    kind computed as a share (``_RATE_KINDS``) is skipped only when the invoice carries a rate
    (``carries_rate``, read once; ``rated`` gives it): with no rate anywhere its amount came from no
    rate, so it is judged as typed (line 1 of Eldon's side's read of #1059 at b2122741).

    With ``shares``, the third list: each such share row with an amount, when the invoice carries a
    rate, on an account of type Tax or of a blank or unreadable type, read in the same pass (a second
    read could fail where this one did not); a row on ``vat_head``, the VAT row's own account, is
    neither read nor listed. Beside the VAT row these are refused once signed (``OTHER_TAX``, card 15,
    A). Without ``shares`` the third list is empty and share rows are not read."""
    company, on_tax, untyped, beside = _get_attr_or_key(doc, "company"), [], [], []
    rated = carries_rate(doc) if rated is None else rated
    for index, row in enumerate(_get_attr_or_key(doc, "taxes") or [], start=1):
        share = rated and _get_attr_or_key(row, "charge_type") in _RATE_KINDS
        head = _get_attr_or_key(row, "account_head")
        if not _has_amount(row) or (share and (not shares or (vat_head is not None and head == vat_head))):
            continue
        kind = _account_type(fm, company, head)
        if kind not in (None, "", _TAX_TYPE):
            continue
        (beside if share else on_tax if kind == _TAX_TYPE else untyped).append((index, row))
    return on_tax, untyped, beside


def typed_rows(doc: Any, fm: Any, rated: bool | None = None) -> tuple[Rows, Rows]:
    """The first two lists of ``tax_rows``: rows typed by hand on an account of type Tax, and on one
    whose type is blank or cannot be read."""
    on_tax, untyped, _ = tax_rows(doc, fm, rated)
    return on_tax, untyped


def _typed_rows(doc: Any, fm: Any, untyped: bool = False) -> Rows:
    return typed_rows(doc, fm)[1 if untyped else 0]


def typed_on_tax_account(doc: Any, fm: Any) -> bool:
    """True when a tax row with an amount typed by hand (``typed_rows``) is on an
    account of type Tax. Whether the VAT account file is signed, and whether the books hold its
    number, does not matter here (Eldon's item 3 on #1027)."""
    return bool(_typed_rows(doc, fm))


def typed_on_untyped_account(doc: Any, fm: Any) -> bool:
    """True when such a row is on an account whose type is blank or cannot be read ("OO: A"). A row
    on an account of another type (freight "Chargeable", "Expense Account") is not refused ("V: B")."""
    return bool(_typed_rows(doc, fm, untyped=True))


def _amount(row: Any) -> Decimal:
    amount = _get_attr_or_key(row, "tax_amount_after_discount_amount")
    return _doc_num_to_dec(_get_attr_or_key(row, "tax_amount") if amount in (None, "") else amount, "tax_amount")


def draft_rate_warning(doc: Any, fm: Any) -> list[str]:
    """The draft warnings about the VAT rate while the rate pin says unsigned (so no rate is usable,
    Eldon's item 1 on #1027); once the pin says signed, posting decides. ``RATE_UNCHECKED`` when the
    invoice carries a rate, or a value that cannot be read: the print refuses it for that reason
    ("EE: A"). ``TYPED_UNCHECKED`` when a tax amount is typed by hand (type "Actual", blank or unknown)
    on an account of type Tax, or of a blank or unreadable type: with no rate when the total tax is
    not 0 or cannot be read, as the lines then carry no VAT; beside a rate (line 4 of Eldon's side's
    read of #1059) when those typed amounts do not add up to 0 or cannot be read, as the VAT row's
    amount then is not the whole tax (review M1 on #1059; the partner confirmed the warning, "8 to 10
    ok", 2026-12-25, for VAT typed only as an amount). A row on an account of another type is not warned ("V: B"), nor an amount per
    piece, whose words would be wrong. The typed sentence says the invoice usually cannot print: a row
    on an account of another type can cancel the typed amount, and the print compares only the
    totals (review F7 on the own-account slice). ``rated=True`` below: the rows computed as a share
    are never typed here; with no rate their amount is 0 by the time this ``validate`` hook runs
    (``taxes_and_totals.py`` lines 391-397, 587, 15.129.2). ``OTHER_TAX_UNCHECKED`` when two or more
    rows worked out from a rate carry tax on accounts of type Tax, or of a blank or unreadable type:
    the VAT row cannot be told apart before the account file is signed, so the words say "if one of
    them is not the VAT" (card 15, A)."""
    if _rates.pinned_signed():
        return []
    rated = carries_rate(doc)
    on_tax, untyped, beside = tax_rows(doc, fm, rated=True, shares=rated)  # one read per row
    typed = [row for _, row in on_tax + untyped if _get_attr_or_key(row, "charge_type") != "On Item Quantity"]
    try:  # read as the print reads it (``uae_invoice_routing._refusals``)
        total = sum(map(_amount, typed), Decimal(0)) if rated else _doc_num_to_dec(
            _get_attr_or_key(doc, "total_taxes_and_charges", 0), "total_taxes_and_charges")
    except (ValueError, TypeError, ArithmeticError):
        total = None
    # Two rows worked out from a rate on such accounts (card 15, A): whichever is the VAT row, once
    # signed the invoice is refused (the second row, two VAT rows, or no VAT row).
    return ([RATE_UNCHECKED] if rated else []) + ([TYPED_UNCHECKED] if typed and total != 0 else []) \
        + ([OTHER_TAX_UNCHECKED] if len(beside) > 1 else [])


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


def typed_code(doc: Any, fm: Any, seen: dict[str, Any] | None = None) -> str:
    """The code for a tax amount typed on an account of type Tax, by the rows on the VAT account:
    ``TYPED_BESIDE_VAT`` beside exactly one row of type "On Net Total" (its rate, 0 included, is judged
    elsewhere); ``ROW_MISSING`` when the company holds the named account and no row is on it (its
    words fit a fee too, Eldon's item 1 on #1049); ``NOT_IN_BOOKS`` when the books lack the named
    account (line 3 of the read at b2122741); else ``NOT_PERCENTAGE``, also when no account is named.
    No account for the date (``NOT_IN_FORCE``) never reaches here: its one caller
    (``uae_invoice_facts.rate_refusals``) asks only when ``line_rates`` gave no code, and a typed row
    has an amount, so ``line_rates`` has already given ``NOT_IN_FORCE`` (review F8 on the own-account
    slice). ``seen``: for the rules stamp (``signed_accounts``)."""
    named, _ = named_account(doc, seen)
    account = company_account(fm, _get_attr_or_key(doc, "company"), named) if named else None
    if not account:  # the books lack the named account: say so (line 3 of the read at b2122741)
        return NOT_IN_BOOKS if named else NOT_PERCENTAGE
    rows = [row for row in _get_attr_or_key(doc, "taxes") or [] if _get_attr_or_key(row, "account_head") == account]
    if not rows:
        return ROW_MISSING
    # The VAT row itself with an amount and no rate anywhere is the typed row: not "beside" it.
    beside = not (_has_amount(rows[0]) and not carries_rate(doc))
    return TYPED_BESIDE_VAT if len(rows) == 1 and beside and _get_attr_or_key(rows[0], "charge_type") == _ON_NET_TOTAL \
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


def line_rates(doc: Any, fm: Any, seen: dict[str, Any] | None = None) -> tuple[list[Decimal] | None, str | None, Any]:
    """``(rates, None, vat_row)``: each line's VAT rate read from the company's VAT account, and the
    VAT row; otherwise ``(None, code, None)``. An invoice where no tax row and no ``item_tax_rate``
    value carries a rate other than 0 needs no account: every line at 0 and no VAT row, as before
    this slice (a freight row with an amount and no rate included; the layout's totals check judges
    it). Only a row with an amount on the named account that is not "On Net Total" (VAT typed as an
    amount) is refused there, when that account is found, and ``NOT_IN_BOOKS`` when the read of the
    account fails (item 1 of Eldon's side's read of #1059: a failed read never lets an amount
    through); at posting ``typed_rows`` also refuses such a row on any account of type Tax, and on
    one without a type. ``seen``: for the rules stamp (``signed_accounts``)."""
    taxes, items = _get_attr_or_key(doc, "taxes") or [], _get_attr_or_key(doc, "items") or []
    if not carries_rate(doc):
        named, code = named_account(doc, seen) if any(_has_amount(row) for row in taxes) else (None, None)
        if code == NOT_IN_FORCE:  # a signed file, but no account for that date: never let it through
            return None, code, None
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
    except (ValueError, TypeError, ArithmeticError, RecursionError):
        return None, UNREADABLE, None
    named, code = named_account(doc, seen)  # outside the reads of numbers: never turned into UNREADABLE
    if code:
        return None, code, None
    account = company_account(fm, _get_attr_or_key(doc, "company"), named)
    if account is None:
        return None, NOT_IN_BOOKS, None
    try:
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
    except (ValueError, TypeError, ArithmeticError, RecursionError):
        return None, UNREADABLE, None
    if None in rates:  # "N/A" under the VAT account beside a rate: the line needs 0 % (Eldon's side, #1027)
        return None, NOT_APPLICABLE_LINE, None
    return rates, None, rows[0]


__all__ = ["ACCOUNT_FILE", "NOT_APPLICABLE_LINE", "NOT_IN_BOOKS", "NOT_IN_FORCE", "NOT_NAMED", "NOT_PERCENTAGE",
           "NUMBERED", "OTHER_TAX", "OTHER_TAX_UNCHECKED", "PINNED_ACCOUNT_FILE", "RATE_UNCHECKED", "ROWS_SEVERAL",
           "ROW_MISSING", "SUPPLY_DATE_FIELD", "TYPED_BESIDE_VAT", "TYPED_UNCHECKED", "UNREADABLE", "UNTYPED", "carries_rate",
           "company_account", "draft_rate_warning", "fraction", "in_force", "item_tax_map", "line_rates",
           "named_account", "named_number", "parse_account_file", "signed_accounts", "supply_day", "tax_rows",
           "typed_code", "typed_on_tax_account", "typed_on_untyped_account", "typed_row_names",
           "typed_rows", "warn"]
