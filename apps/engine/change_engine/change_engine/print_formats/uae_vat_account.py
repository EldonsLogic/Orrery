"""Which tax row of a UAE invoice is VAT: the row on the company's VAT output account (CMP-046).

The partner decided on 2026-12-24 (R = A): the accountant names the VAT account before the UAE VAT
file is signed, and the code reads the VAT from that account, never from "the first row with a
rate". Freight, fees and rows on other accounts are not read as VAT; the totals check judges them.

* The account is named in one small file, ``apps/engine/compliance/uae/vat_output_account.json``:
  an account number with its account type and root type, signed by the accountant (ADR-0031
  condition 3), pinned by version and SHA-256 like the VAT file (``uae_vat_rates``). A draft or
  unpinned file names no account.
* A company's own account is found by that number inside the company, never by its name text (an
  engine account name carries the company's abbreviation and an owner may rename it). The engine
  refuses a second account with the same number in one company (``Account.validate_account_number``,
  ``erpnext/accounts/doctype/account/account.py``, version 15.129.2, the pinned one). Its UAE VAT
  Settings were not used: one untyped list of accounts per company, which the engine's VAT 201
  report matches against both sales and purchase tax rows (``uae_vat_201.py``, same version).
* A line's rate is the value under the VAT account's key in its ``item_tax_rate``, else the VAT row's
  rate, as the engine itself reads it (``_get_tax_rate``, ``erpnext/controllers/taxes_and_totals.py``,
  15.129.2). Nothing is computed or corrected (ADR-0031).

No rate and no account is written here. Standard library and the shared adapter only; this module
must not import the router or the facts module (both import it).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Iterable

from .bilingual_tax_invoice import _doc_num_to_dec, _get_attr_or_key
from . import uae_vat_rates as _rates  # its clock and search roots, read at call time
from .uae_vat_rates import VatFileRefused, _no_number, _object, _signoff, _text, _unique

ACCOUNT_FILE = "apps/engine/compliance/uae/vat_output_account.json"
# The pin: the version and SHA-256 of the exact bytes the reviewers saw. A hash, not an account.
PINNED_ACCOUNT_FILE = ("0.1.0", "7f525fc25e28ed082b9940da7d2b120f8a81c9f96477fe1e3049a1bc275e41e0")
NOT_NAMED = "uae_vat_account_not_named"
NOT_IN_BOOKS = "uae_vat_account_not_in_books"
ROW_MISSING = "uae_vat_row_missing"
ROWS_SEVERAL = "uae_vat_rows_several"
NOT_STANDARD = "uae_vat_rate_not_standard"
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
        return content if content["reviewed"] and content["version"] == PINNED_ACCOUNT_FILE[0] else None
    return None


def company_account(fm: Any, company: Any, named: Mapping[str, Any]) -> str | None:
    """The name of the company's one account with the named number, type and root, not a group;
    None when there is none, more than one, or the records cannot be read. Read with the system's
    rights on purpose, as the Company country: an unreadable account must refuse, never skip."""
    if not company or fm is None:
        return None
    try:
        rows = fm.db.get_all("Account", filters={"company": company, "account_number": named["number"]},
                             fields=["name", "company", "account_number", "account_type", "root_type",
                                     "is_group"])
        found = [_get_attr_or_key(row, "name") for row in rows
                 if _get_attr_or_key(row, "company") == company
                 and _get_attr_or_key(row, "account_number") == named["number"]
                 and _get_attr_or_key(row, "account_type") == named["type"]
                 and _get_attr_or_key(row, "root_type") == named["root"]
                 and not _get_attr_or_key(row, "is_group")]
    except Exception:
        return None
    return found[0] if len(found) == 1 and isinstance(found[0], str) and found[0] else None


def fraction(value: Any) -> Decimal:
    """A posted rate as the shared adapter reads it: above 1 is a percentage. Raises on anything
    that is not a finite number, an overflow included (fix round 1 of PR #976)."""
    dec = _doc_num_to_dec(value, "rate")
    if not dec.is_finite():
        raise ValueError("rate: not finite")
    return (dec / Decimal(100)).normalize() if dec > 1 else dec


def item_tax_map(raw: Any) -> dict[str, Decimal]:
    """A line's ``item_tax_rate`` as account -> fraction. Blank is ``{}``. Raises ``ValueError`` (or
    an arithmetic error) on text that is not one JSON object, a repeated key or a value that is not
    a finite number, the engine's ``N/A`` included."""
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
    return {str(key): fraction(value) for key, value in raw.items()}


def _nonzero_rate(value: Any) -> bool:
    return value not in (None, "") and fraction(value) != 0


def line_rates(doc: Any, fm: Any) -> tuple[list[Decimal] | None, str | None, Any]:
    """``(rates, None, vat_row)``: each line's VAT rate read from the company's VAT account, and the
    VAT row; otherwise ``(None, code, None)``. An invoice where no tax row, no line and no
    ``item_tax_rate`` value carries a rate above 0 needs no account: every line at 0 and no VAT row,
    as before this slice (a freight row with an amount and no rate included; the layout's totals
    check judges it)."""
    taxes, items = _get_attr_or_key(doc, "taxes") or [], _get_attr_or_key(doc, "items") or []
    try:
        # A line with its own rate is read by that rate, as the shared adapter reads it.
        maps = [{} if _get_attr_or_key(item, "vat_rate") not in (None, "")
                else item_tax_map(_get_attr_or_key(item, "item_tax_rate")) for item in items]
        if not any(_nonzero_rate(_get_attr_or_key(row, "rate")) for row in taxes) \
                and not any(_nonzero_rate(_get_attr_or_key(item, "vat_rate")) for item in items) \
                and not any(value != 0 for m in maps for value in m.values()):
            return [Decimal(0)] * len(items), None, None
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
        raw_row = _get_attr_or_key(rows[0], "rate")
        row_rate = fraction(raw_row) if raw_row not in (None, "") else Decimal(0)
        rates = []
        for item, line_map in zip(items, maps):
            own = _get_attr_or_key(item, "vat_rate")
            # The line's own rate first; then the value under the VAT account's key; then the row's.
            rates.append(fraction(own) if own not in (None, "") else line_map.get(account, row_rate))
    except (ValueError, TypeError, ArithmeticError, RecursionError):
        return None, NOT_STANDARD, None
    return rates, None, rows[0]


__all__ = ["ACCOUNT_FILE", "NOT_IN_BOOKS", "NOT_NAMED", "PINNED_ACCOUNT_FILE", "ROWS_SEVERAL", "ROW_MISSING",
           "company_account", "fraction", "item_tax_map", "line_rates", "named_account",
           "parse_account_file"]
