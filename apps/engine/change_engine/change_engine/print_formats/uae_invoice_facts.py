"""The facts of a UAE tax invoice on the Sales Invoice itself (CMP-046 slice 2, ADR-0142).

Six fields state what Art. 59 needs and the engine does not hold, and a seventh whether the sale is
under the profit margin scheme (ADR-0142 point 7); a hidden field records which answers code
suggested. This module:

* defines them, and installs them on every site (``install_fields``, from a patch that runs once per
  site at install or migration; run it again with ``run-patch --force`` after a failure);
* suggests defaults on a UAE company's draft invoice (``fill_defaults``, a ``validate`` hook that
  acts only on a draft save, never on the save that posts). A default is given only where the
  system knows the answer; every answer in doubt stays blank and must be given by a person. Only
  answers that code suggested are renewed; an answer a person gave or cleared is kept until a fact it
  rests on changes (``_RESTS_ON``; an address record edited after the invoice was last saved counts as
  changed), and is then cleared and asked again (ADR-0142 addendum 2); all
  six are asked again when the customer changes or the invoice is an amendment, also on a draft save
  that suggests nothing (another company's, or a note's). Who answered is
  worked out by the server on every save from the stored invoice, never taken from the save;
* checks them when the invoice is posted (``check_before_posting``, a ``before_submit`` hook). At
  posting nothing is filled: a blank or contradicting answer refuses posting, in the label
  catalogue's words. Once the UAE VAT file is reviewed, a taxed line whose rate on the company's
  VAT account is not the file's standard rate on the date of supply is refused too, and so is a
  taxed invoice while the VAT account file is not reviewed; once the pinned file is signed, also a
  taxed invoice whose rate cannot be used (``rate_refusals``, ADR-0142 point 3, ADR-0148). Once the
  rate pin says signed, a UAE credit or debit note gets the same VAT account, VAT row and rate checks,
  read on its original invoice's date of supply (``note_supply_day``, CMP-046 notes slice), and is then
  compared line by line with its original (``uae_note_compare``, ADR-0179, Proposed); the facts of a
  note (Art. 60) are not asked, and the print still refuses every note. When every check passed, the
  parties are copied onto the invoice for the page (``uae_party_facts``, ADR-0142 point 8).

After posting the engine itself refuses any change: none of the fields allows edits on a submitted
document. Nothing here computes an amount (ADR-0031). The page reads the stored answers only.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
import re
from typing import Any

from ..i18n.hijri import HijriDateError, canonical_date
from .bilingual_tax_invoice import _country_to_iso, _get_attr_or_key
from .uae_vat_account import (NUMBERED, OTHER_TAX, TYPED_BESIDE_VAT, UNTYPED, Rows, carries_rate, draft_rate_warning,
                              item_tax_map, line_rates, named_number, tax_rows, typed_code, typed_row_names)
from .uae_note_compare import CHARGE_EXCEEDS, compare_refusals
from . import uae_party_facts as party_facts
from .uae_vat_rates import UNAVAILABLE, pinned_signed, standard_rate

SUPPLY_DATE_FIELD = "custom_uae_supply_date"
BUYER_REGISTERED_FIELD = "custom_uae_buyer_vat_registered"
FLAG_FIELDS = {
    "reverse_charge": "custom_uae_reverse_charge",
    "raised_by_buyer": "custom_uae_raised_by_buyer",
    "agent_supply": "custom_uae_agent_supply",
    "implementing_state_supply": "custom_uae_implementing_state_supply",
    # ADR-0142 point 7: Executive Regulation Art. 29(7) asks for an invoice without the VAT amount, which
    # this layout always prints, so ``Yes`` is refused (``PROFIT_MARGIN_UNSUPPORTED``). The wording that
    # article asks for is still a question for the UAE tax lawyer (ADR-0142 "Still to answer"). Last, so
    # a record of who answered stored before it keeps its five letters in place (``_sources``).
    "profit_margin_scheme": "custom_uae_profit_margin_scheme",
}
PROFIT_MARGIN_UNSUPPORTED = "uae_profit_margin_scheme_unsupported"
ANSWER_FIELDS = (BUYER_REGISTERED_FIELD, *FLAG_FIELDS.values())
ALL_FIELDS = (SUPPLY_DATE_FIELD, *ANSWER_FIELDS)
# Hidden: one letter per answer, in ANSWER_FIELDS order. "c" code suggested the stored value,
# "p" a person gave or cleared it, "-" nobody answered. A record of one letter fewer was stored before
# the profit margin answer and reads with "-" for it; anything else reads as all "-". Read only
# from the stored invoice: the engine (15.131.0) keeps a value a client sends for a read-only field
# (it resets only fields on a permission level the user lacks), so the value a save carries is
# never read and is overwritten on every save (ADR-0142 point 1).
SOURCE_FIELD = "custom_uae_answer_source"
_CODE, _PERSON, _NOBODY = "c", "p", "-"
# Hidden, read only: the parties copied at posting (ADR-0142 point 8, ``uae_party_facts``).
PARTY_FACTS_FIELD = party_facts.PARTY_FACTS_FIELD
INSTALLED_FIELDS = (*ALL_FIELDS, SOURCE_FIELD, PARTY_FACTS_FIELD)
# The text answers. A blank option first: blank is "nobody answered", never "No".
ANSWER_OPTIONS = "\nYes\nNo"
# Each field's label key in the catalogue (Arabic unreviewed, ADR-0033).
LABEL_KEYS = {field: f"uae_field_{field.removeprefix('custom_uae_')}" for field in INSTALLED_FIELDS}
HELP_KEYS = {SUPPLY_DATE_FIELD: "uae_field_supply_date_help",
             BUYER_REGISTERED_FIELD: "uae_field_buyer_vat_registered_help"}
# Decree-Law Art. 67(1): the tax invoice is issued within 14 days of the date of supply. Past it, a
# warning on the draft and at posting, never a refusal (ADR-0142 point 1).
LATE_INVOICE_DAYS = 14


class _Words:
    """The catalogue's words for a person, in their own language: Arabic when the engine's language for the request
    (``local.lang``: the user's own language, else the site's) starts with ``ar``, English otherwise, as the app's
    other messages choose it (``i18n.hijri_fields``, ``guarded_apply.policy_enforcer``). The words are the catalogue's
    own; the engine's translation layer is not asked and leaves an Arabic text as it is. In Arabic a name or number
    put inside the words is isolated (U+2068 ... U+2069), so it reads in its own direction, and a list is joined with
    the Arabic comma. The Arabic waits for the native review (ADR-0033)."""

    def __init__(self, fm: Any) -> None:
        lang = getattr(getattr(fm, "local", None), "lang", None)
        self.arabic = isinstance(lang, str) and lang.strip().lower().startswith("ar")

    def __call__(self, key: str) -> str:
        from .document_labels import DOCUMENT_LABELS

        return DOCUMENT_LABELS[key][0 if self.arabic else 1]

    def value(self, text: Any) -> str:
        return f"\u2068{text}\u2069" if self.arabic else str(text)

    def join(self, texts: Any) -> str:
        return ("\u060c " if self.arabic else ", ").join(texts)

    def field(self, field: str) -> str:
        return self(LABEL_KEYS[field])


def _say(fm: Any, codes: list[str]) -> None:
    """One message of these catalogue codes' words in the person's language (``_Words``). The catalogue is loaded only
    when there is something to say, and a failure to load or show it never stops a save (item 2 of Eldon's side's
    read of #1059)."""
    if not codes or not hasattr(fm, "msgprint"):
        return
    try:
        words = _Words(fm)
        fm.msgprint(" ".join(words(code) for code in codes))
    except Exception:
        return


class InvoiceFactsError(Exception):
    """The fields could not be installed as defined; the message names the field, never data."""


def field_definitions() -> list[dict[str, Any]]:
    """The seven Custom Field rows for Sales Invoice, labelled in English from the catalogue."""
    from .document_labels import DOCUMENT_LABELS

    # "default": None, never "": an empty-text default makes the engine plan a MODIFY of the column
    # at the next added field, which the DDL gate refuses (storage_not_additive). None also corrects
    # a site that already holds "".
    common = {"no_copy": 1, "print_hide": 1, "allow_on_submit": 0, "reqd": 0, "default": None}
    rows, after = [], "posting_date"
    for field in INSTALLED_FIELDS:
        row = {**common, "fieldname": field, "label": DOCUMENT_LABELS[LABEL_KEYS[field]][1],
               "insert_after": after, "read_only": 0, "hidden": 0}
        if field == SUPPLY_DATE_FIELD:
            row["fieldtype"] = "Date"
        elif field == SOURCE_FIELD:
            row.update({"fieldtype": "Data", "read_only": 1, "hidden": 1})
        elif field == PARTY_FACTS_FIELD:
            row.update({"fieldtype": "Long Text", "read_only": 1, "hidden": 1})
        else:
            row.update({"fieldtype": "Select", "options": ANSWER_OPTIONS})
        if field in HELP_KEYS:
            row["description"] = DOCUMENT_LABELS[HELP_KEYS[field]][1]
        rows.append(row)
        after = field
    return rows


def install_fields(fm: Any) -> None:
    """Create or update the fields, sync the table, then check what the engine holds. Safe to run
    again; raises ``InvoiceFactsError`` when the accounting app is missing (before any write), or
    when a field or column is missing or differs after the write. The caller commits."""
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    if not fm.db.table_exists("Sales Invoice"):
        raise InvoiceFactsError("no table for Sales Invoice; the accounting app must be installed first")
    wanted = field_definitions()
    create_custom_fields({"Sales Invoice": wanted}, update=True)
    # Every time: the field records commit before the table change, so a run whose table change
    # failed leaves records that the next run would find and skip, with no columns.
    fm.db.updatedb("Sales Invoice")
    fm.clear_cache(doctype="Sales Invoice")
    meta = fm.get_meta("Sales Invoice")
    for row in wanted:
        held = meta.get_field(row["fieldname"])
        if held is None:
            raise InvoiceFactsError(f"Sales Invoice.{row['fieldname']} is missing after install")
        # create_custom_fields(update=True) writes print_hide and reqd from the row but leaves a property
        # the row does not name as it was: the ones that change who may set or see an answer, or fill it,
        # are checked too (#1160 review Low b). A difference on the field itself is corrected there; a
        # Customize Form change is stored as a Property Setter, which this call never removes, so the
        # migration stops until that Property Setter is removed.
        for key in ("fieldtype", "options", "no_copy", "allow_on_submit", "hidden", "read_only", "print_hide",
                    "reqd", "permlevel", "fetch_from", "depends_on", "read_only_depends_on", "set_only_once",
                    "ignore_user_permissions"):
            if (getattr(held, key, None) or 0) != (row.get(key) or 0):
                raise InvoiceFactsError(f"Sales Invoice.{row['fieldname']} has a different {key}")
        if getattr(held, "default", None) is not None:  # "" too: see field_definitions
            raise InvoiceFactsError(f"Sales Invoice.{row['fieldname']} has a default")
        if not fm.db.has_column("Sales Invoice", row["fieldname"]):
            raise InvoiceFactsError(f"Sales Invoice.{row['fieldname']} has no column")


def _frappe() -> Any:
    import frappe  # type: ignore[import-not-found]

    return frappe


def _is_uae_company(fm: Any, company: Any) -> bool:
    """The Company record's country resolves to exactly AE, the router's own rule."""
    return bool(company) and _country_to_iso(fm.db.get_value("Company", company, "country")) == "AE"


def _is_note(doc: Any) -> bool:
    """A credit note (``is_return``) or a debit note (``is_debit_note``), or a record that ticks both.
    Their facts are slice 6 and the page refuses them; at posting only the VAT checks run, once the
    rate pin says signed (``check_before_posting``)."""
    return bool(_get_attr_or_key(doc, "is_return")) or bool(_get_attr_or_key(doc, "is_debit_note"))


def _address_country(fm: Any, address: Any) -> str:
    """An Address's country, as an ISO code where the print knows one (``AE`` for the UAE), else the
    country's name; ``""`` when there is no address, no country, or no right to read it: read with
    the saving user's own rights (ADR-0142 point 8). Read only to choose a default or a check,
    never printed from here."""
    if not address or not fm.db.exists("Address", address):
        return ""  # checked first: the rights check loads the record and fails on a missing one
    if not fm.has_permission("Address", "read", doc=address):
        return ""
    return _country_to_iso(fm.db.get_value("Address", address, "country"))


def _address_in_uae(fm: Any, address: Any) -> bool:
    """Missing or unreadable is not the UAE."""
    return _address_country(fm, address) == "AE"


def registered_default(tax_id: Any, billing_in_uae: bool) -> str:
    """``Yes`` only with a TRN on file and a UAE billing address, otherwise blank (ADR-0142 point 1).

    Never ``No``: no TRN on file is not proof that the buyer is not registered, and a foreign VAT
    number can look like a TRN (a Saudi one is also 15 digits)."""
    return "Yes" if str(tax_id or "").strip() and billing_in_uae else ""


def flag_defaults(buyer_answer: str, billing_in_uae: bool, delivery_in_uae: bool) -> dict[str, str]:
    """The five special cases (ADR-0142 points 1 and 7). Every answer in doubt stays blank.

    * Reverse charge: ``No`` only when the buyer is answered not registered and both the billing
      and the delivery address are in the UAE. Between two UAE registrants it is ordinary trade for
      named goods (Decree-Law Art. 48(3), (8)); for a buyer abroad the place of supply decides.
    * Implementing State: ``No`` only when both addresses are in the UAE (Art. 27(3), Art. 66).
    * Raised by the buyer, agent: ``No``; a Sales Invoice is the supplier's own, and the engine has
      no agent record for a sale.
    * Profit margin scheme: ``No`` (point 7); a sale under it is the user's to state.
    """
    domestic = billing_in_uae and delivery_in_uae
    return {
        FLAG_FIELDS["reverse_charge"]: "No" if buyer_answer == "No" and domestic else "",
        FLAG_FIELDS["raised_by_buyer"]: "No",
        FLAG_FIELDS["agent_supply"]: "No",
        FLAG_FIELDS["implementing_state_supply"]: "No" if domestic else "",
        FLAG_FIELDS["profit_margin_scheme"]: "No",
    }


def _raw(doc: Any, field: str) -> str:
    """The stored text, stripped; any other value as its text. None is blank."""
    raw = _get_attr_or_key(doc, field) if doc is not None else None
    return "" if raw is None else str(raw).strip()


def _answer(doc: Any, field: str) -> str:
    """``Yes`` or ``No`` exactly; any other value (``yes``, ``1``, a word in Arabic) is not an answer."""
    raw = _raw(doc, field)
    return raw if raw in ("Yes", "No") else ""


def _set(doc: Any, field: str, value: str) -> None:
    if isinstance(doc, dict):
        doc[field] = value
    else:
        setattr(doc, field, value)


def _sources(doc: Any) -> dict[str, str]:
    """The record of the stored invoice ``doc`` (the before-copy), never of the save itself."""
    raw = _raw(doc, SOURCE_FIELD)
    if len(raw) == len(ANSWER_FIELDS) - 1:  # stored before the profit margin answer (ADR-0142 point 7)
        raw += _NOBODY
    if len(raw) != len(ANSWER_FIELDS) or set(raw) - {_CODE, _PERSON, _NOBODY}:
        raw = _NOBODY * len(ANSWER_FIELDS)
    return dict(zip(ANSWER_FIELDS, raw))


def _apply_defaults(fm: Any, doc: Any, fill: bool = True) -> list[str]:
    """Renew the answers code suggested; keep the ones a person gave or cleared while their facts stand. With
    ``fill`` off (the save that posts) a suggestion whose facts changed is only cleared, never replaced. Returns
    the answers cleared because a fact they rest on changed (``_warn_asked_again``); not code's own suggestions."""
    before = _before(doc)
    asked: list[str] = []
    # The stored record only; a new invoice has none, and the value the save carries is ignored.
    source = _sources(before) if before is not None else dict.fromkeys(ANSWER_FIELDS, _NOBODY)
    restart = _asks_again(before, doc)
    edited = _edited_since(fm, before, doc)
    tax_id = _get_attr_or_key(doc, "tax_id")
    billing = _address_in_uae(fm, _get_attr_or_key(doc, "customer_address"))
    delivery = _address_in_uae(fm, _get_attr_or_key(doc, "shipping_address_name"))
    for field in ANSWER_FIELDS:  # the buyer's answer first: the reverse-charge default rests on it
        if not _has_field(doc, field):
            continue  # not installed yet (its patch has not run): never read or set; its letter stays as stored
        current = _raw(doc, field)
        if restart:
            current, source[field] = "", _NOBODY
            _set(doc, field, "")
        elif source[field] == _CODE and before is not None and current != _raw(before, field):
            source[field] = _PERSON  # changed or cleared by a person since code wrote it
        new = (registered_default(tax_id, billing) if field == BUYER_REGISTERED_FIELD
               else flag_defaults(_answer(doc, BUYER_REGISTERED_FIELD), billing, delivery)[field])
        if before is None and current and source[field] == _NOBODY:
            # A new invoice that already carries an answer (a copy made by code, an API call): code's
            # own suggestion stays code's, renewed and cleared like one; any other value is a person's.
            source[field] = _CODE if current == new else _PERSON
        elif source[field] != _CODE and current:
            source[field] = _PERSON  # given by a person, in any spelling: left for the check
        if source[field] == _PERSON:
            if _stale(before, doc, field, current, edited):  # ADR-0142 addendum 2: cleared, asked of a person again
                _set(doc, field, "")
                asked.append(field)
            continue
        if (field in _RESTS_ON and source[field] == _CODE and before is not None
                and current != _CODE_VALUES[field]):
            # A person's value under code's letter: kept while its facts stand and its suggestion holds, else cleared.
            changed = _facts_changed(before, doc, field) or edited(field, current)
            if not (new and not changed and (fill or _uae_draft(fm, before))):
                _set(doc, field, "")
                source[field] = _PERSON
                if current and changed:
                    asked.append(field)
            continue
        if fill:
            _set(doc, field, new)
            source[field] = _CODE if new else _NOBODY
        elif source[field] == _CODE and new != current:
            _set(doc, field, "")
            source[field] = _NOBODY
    _set(doc, SOURCE_FIELD, "".join(source[field] for field in ANSWER_FIELDS))
    return asked


def _stale(before: Any, doc: Any, field: str, current: str, edited: Any) -> bool:
    """A person's answer this save leaves as stored while a fact it rests on changed, or (``edited``, from
    ``_edited_since``) while an address it rests on was edited after the invoice was last saved (ADR-0142 addendum 2).
    An answer typed in the same save as the fact, or as the edit is noticed, is a new answer and is kept."""
    return (before is not None and bool(current) and current == _raw(before, field)
            and (_facts_changed(before, doc, field) or edited(field, current)))


def _warn_asked_again(fm: Any, fields: list[str]) -> None:
    """One message naming the answers cleared because a fact they rest on changed, in the person's language
    (``_Words``, as the posting refusal). Never stops a save."""
    if not fields or not hasattr(fm, "msgprint"):
        return
    try:
        words = _Words(fm)
        fm.msgprint(words("uae_answers_asked_again") + " " + words.join(words.field(field) for field in fields))
    except Exception:
        return


def _before(doc: Any) -> Any:
    return doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None


def _asks_again(before: Any, doc: Any) -> bool:
    """ADR-0142 point 1: all six answers are asked again when the customer differs from the stored invoice's, and on
    an amendment's first save (the engine's Amend button copies the answers). Read on every save that may change
    them."""
    if before is None:
        return bool(_get_attr_or_key(doc, "amended_from"))
    return _raw(before, "customer") != _raw(doc, "customer")


# The facts each suggestion that depends on the invoice rests on (``registered_default``, ``flag_defaults``),
# read as stored (names, not countries); an address record edited after the invoice was last saved counts as changed
# too (``_address_edited``). A new customer asks every answer again (``_asks_again``).
_RESTS_ON = {
    BUYER_REGISTERED_FIELD: ("tax_id", "customer_address"),
    FLAG_FIELDS["reverse_charge"]: ("customer_address", "shipping_address_name"),
    FLAG_FIELDS["implementing_state_supply"]: ("customer_address", "shipping_address_name"),
}


# The one value code ever writes for each of them; a suggestion is otherwise blank.
_CODE_VALUES = {BUYER_REGISTERED_FIELD: "Yes", FLAG_FIELDS["reverse_charge"]: "No",
                FLAG_FIELDS["implementing_state_supply"]: "No"}


def _facts_changed(before: Any, doc: Any, field: str) -> bool:
    """True when a fact ``field``'s suggestion rests on differs between the stored invoice and this save; for
    reverse charge also the buyer's answer. False for an answer whose suggestion rests on no fact."""
    if field not in _RESTS_ON:
        return False
    if field == FLAG_FIELDS["reverse_charge"] and _answer(before, BUYER_REGISTERED_FIELD) != _answer(
            doc, BUYER_REGISTERED_FIELD):
        return True
    return any(_raw(before, fact) != _raw(doc, fact) for fact in _RESTS_ON[field])


# The address facts among them (ADR-0142 addendum 2).
_ADDRESS_FACTS = ("customer_address", "shipping_address_name")


def _as_time(value: Any) -> datetime | None:
    """A record's time as the engine gives it: a datetime read from the database, or the text ``now()`` sets on the
    save itself before the hooks run; ``None`` for anything else."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


# A read of an Address's time that failed on a save that skips the defaults (``_address_time``).
_FAILED = object()


def _address_time(fm: Any, address: str, quiet: bool) -> Any:
    """When the Address record was last saved, read with the saving user's own rights (ADR-0142 point 8, as
    ``_address_country``); ``None`` when it is missing, may not be read, or has no readable time. A read that fails
    stops the save (fail closed), except with ``quiet`` (a save that skips the defaults, which may be another
    market's draft): there it gives ``_FAILED`` (``_address_edited``, ADR-0142 addendum 3)."""
    try:
        if not fm.db.exists("Address", address) or not fm.has_permission("Address", "read", doc=address):
            return None
        return _as_time(fm.db.get_value("Address", address, "modified"))
    except Exception:
        if not quiet:
            raise
        return _FAILED


def _address_edited(fm: Any, before: Any, doc: Any, field: str, read: dict[str, Any], quiet: bool) -> bool:
    """ADR-0142 addendum 2: an address ``field`` rests on was saved after the stored invoice ``before`` was (strictly
    later) and not after this save's own time (a later time is used once it has passed). Asked only when
    ``_facts_changed`` is false, so the record is the one the stored invoice names. A time that is missing, may not be
    read or cannot be compared counts as not edited, so that no save asks again at every save (the engine itself
    refuses a save with the person's own rights when they may not read the customer's billing or delivery
    address). A read that failed (``_FAILED``, only with ``quiet``) counts as edited (ADR-0142 addendum 3).
    ``read``: the times read in this save, by address name."""
    if field not in _RESTS_ON:
        return False
    since, until = _as_time(_get_attr_or_key(before, "modified")), _as_time(_get_attr_or_key(doc, "modified"))
    if since is None or until is None:
        return False
    for fact in _ADDRESS_FACTS:
        name = _raw(doc, fact)
        if fact not in _RESTS_ON[field] or not name:
            continue
        if name not in read:
            read[name] = _address_time(fm, name, quiet)  # one read per address and save
        if read[name] is _FAILED:
            return True
        try:
            if read[name] is not None and since < read[name] <= until:
                return True
        except TypeError:  # one time with a zone and one without: they cannot be compared
            continue
    return False


def _edited_since(fm: Any, before: Any, doc: Any, quiet: bool = False) -> Any:
    """``edited(field, value, gate)``: the answer ``value`` is left as stored and is not blank, ``gate()`` (when
    given) holds, and an address it rests on was edited after the invoice was last saved. Reads nothing until it is
    asked, and each address at most once; ``quiet``: see ``_address_time``."""
    read: dict[str, Any] = {}

    def edited(field: str, value: str, gate: Any = None) -> bool:
        return (bool(value) and value == _raw(before, field) and (gate is None or gate())
                and _address_edited(fm, before, doc, field, read, quiet))

    return edited


def _uae_draft(fm: Any, doc: Any) -> bool:
    """The stored invoice was a UAE company's draft that is not a note, so its answers were shown as such."""
    return ((_get_attr_or_key(doc, "docstatus") or 0) == 0 and not _is_note(doc)
            and _is_uae_company(fm, _get_attr_or_key(doc, "company")))


# The answers whose suggestion is always ``No`` whatever the invoice says (``flag_defaults``).
_ALWAYS_NO = (FLAG_FIELDS["raised_by_buyer"], FLAG_FIELDS["agent_supply"], FLAG_FIELDS["profit_margin_scheme"])


def _keep_stored_source(doc: Any, fm: Any) -> None:
    """Every save that skips the defaults stores the record it found, never the one it carries; also
    while another field is not installed yet (#1160 review M1). For the answers in ``_ALWAYS_NO`` it also keeps
    a person's change, by the rule of ``_apply_defaults``. On a draft, an answer in ``_RESTS_ON`` given on such a
    save is recorded under code's letter, so it stays tied to its facts; an answer under code's letter that is not
    code's value is cleared when a fact it rests on changes, and is then asked at posting; code's value stays as
    stored and is renewed at the next UAE draft save, or cleared by the save that posts when the facts no longer
    support it. A person's answer to one of them left as stored while one of its facts changes, or while an address
    it rests on was edited after the invoice was last saved, is cleared too, and stays the person's to give again
    (``_stale``, ADR-0142 addendum 2), without a message. After such an edit an answer under code's letter that is
    not code's value is cleared too, when this save's company or the stored invoice's is a UAE company (a draft that
    was never a UAE company's keeps it). A failed read of an address's time counts as edited here, and never stops
    the save. A new customer or an amendment's first save (``_asks_again``) clears every
    answer and records that nobody gave it, as on a UAE draft; not on a save of a posted or cancelled invoice.
    Otherwise a record that cannot be read (``_sources``) and an answer field not installed stay as stored."""
    if not _has_field(doc, SOURCE_FIELD):
        return
    before = _before(doc)
    # Only while the stored invoice is a draft (or there is none): a posted or cancelled invoice is never changed.
    if _asks_again(before, doc) and (before is None or (_get_attr_or_key(before, "docstatus") or 0) == 0):
        source = _sources(before) if before is not None else dict.fromkeys(ANSWER_FIELDS, _NOBODY)
        for field in ANSWER_FIELDS:
            if _has_field(doc, field):  # not installed: never set; its letter stays as stored
                _set(doc, field, "")
                source[field] = _NOBODY
        _set(doc, SOURCE_FIELD, "".join(source[field] for field in ANSWER_FIELDS))
        return
    raw = _raw(before, SOURCE_FIELD) if before is not None else ""
    # No stored record (a new invoice, or one first saved for another company) reads as nobody's.
    source = _sources(before) if raw else dict.fromkeys(ANSWER_FIELDS, _NOBODY)
    changed = [field for field in _ALWAYS_NO if source[field] == _CODE and _has_field(doc, field)
               and _raw(doc, field) != _raw(before, field)]
    source.update(dict.fromkeys(changed, _PERSON))
    draft = (_get_attr_or_key(doc, "docstatus") or 0) == 0
    uae: list[bool] = []

    def in_uae() -> bool:  # read once, only for an answer under code's letter, not code's value, left as stored
        if not uae:
            try:
                uae.append(_is_uae_company(fm, _get_attr_or_key(doc, "company")) or (
                    before is not None and _is_uae_company(fm, _get_attr_or_key(before, "company"))))
            except Exception:
                uae.append(False)  # never stops a save of another market's draft
        return uae[0]

    edited = _edited_since(fm, before, doc, quiet=True)  # a failed read of an address's time asks again here

    for field in _RESTS_ON:  # the buyer's answer first: the reverse-charge facts include it
        if not (draft and _has_field(doc, field)):
            continue
        value = _raw(doc, field)
        if source[field] != _CODE and value and value != _raw(before, field):
            source[field] = _CODE  # given here: it stays tied to its facts, as code's suggestion is
            changed.append(field)
        elif source[field] == _PERSON and _stale(before, doc, field, value, edited):
            _set(doc, field, "")  # a person's answer from a UAE draft: asked again, the letter stays the person's
        if (source[field] == _CODE and before is not None and value != _CODE_VALUES[field]
                and (_facts_changed(before, doc, field) or edited(field, value, in_uae))):
            # Not code's value: cleared and asked at posting, never replaced by a suggestion (a person's blank).
            _set(doc, field, "")
            source[field] = _PERSON
            changed.append(field)
    if changed:
        raw = "".join(source[field] for field in ANSWER_FIELDS)
    _set(doc, SOURCE_FIELD, raw)


def _ticked(value: Any) -> bool:
    """A tick box as the engine stores it (1 or 0; a direct call may send ``True``, ``False``,
    ``"1"``, ``"0"`` or nothing, ``document.py`` lines 431-432, 15.131.0). Any other value counts as
    ticked: at print that refuses (fail closed)."""
    if value in (None, "", False, "0"):  # False == 0, True == 1
        return False
    if value in (True, "1"):
        return True
    try:
        return Decimal(str(value).strip()) != 0
    except (ArithmeticError, ValueError):
        return True


def print_blockers(doc: Any) -> list[str]:
    """Catalogue codes of what the UAE print refuses although posting allows it: one date of supply
    cannot state an advance and the balance (Executive Regulation Art. 19) or several deliveries
    (Art. 59(6), (13)), until the lawyer says which dates to show; a price with VAT inside (the
    engine's line amount is then before VAT and its unit price is not; Eldon's Low 12 on #982)."""
    from .uae_invoice_routing import _nonzero  # the router imports this module

    codes = []
    if any(_ticked(_get_attr_or_key(row, "included_in_print_rate")) for row in _get_attr_or_key(doc, "taxes") or []):
        codes.append("uae_tax_inclusive_prices_unsupported")
    if any(_nonzero(row, "allocated_amount") for row in _get_attr_or_key(doc, "advances") or []):
        codes.append("uae_advance_allocated_unsupported")
    notes = {str(note) for item in _get_attr_or_key(doc, "items") or []
             if (note := _get_attr_or_key(item, "delivery_note"))}
    if len(notes) > 1:
        codes.append("uae_several_deliveries_unsupported")
    return codes


# PR 1186 review M1, M2: what the plain invoice page (``plain_invoice_ae``, card 32) refuses although posting allows
# it, each in the plain page's own words, never the tax invoice's. One list: the draft of such an invoice is
# warned of it under the plain invoice's heading (``_warn_if_unprintable``) and the page refuses it
# (``uae_invoice_routing._plain_refusals``), so the two cannot drift apart. The draft of a note is not warned
# (notes skip the draft checks for every company, as ``fill_defaults`` did before), nor of what only the
# finished page shows (the tax invoice's title in a name or an item, totals that do not agree or are below zero, an
# invoice discount or a share of it below zero, an invoice discount the lines and rows do not carry exactly). A
# line's amount half a fils off, an exemption reason, a price or share with more than 2 decimals and a line below
# zero are warned (PR 1186 review Low 2, PR 1193 review Low 3). A warning, not a refusal at posting:
# whether posting should refuse such an invoice is a founders' question. A tax row (also one with VAT inside the
# price) makes the invoice carry VAT, so it never reaches this list.
_PLAIN_OF_TAX = {"uae_advance_allocated_unsupported": "uae_plain_invoice_advance_unsupported",
                 "uae_several_deliveries_unsupported": "uae_plain_invoice_deliveries_unsupported"}


def _line_discount_too_large(item: Any) -> bool:
    """The engine's share of an invoice discount on the line is above its quantity x price once rounded to
    the fils, as the page's amount check rounds it (``document_reconciliation.check_amounts``, half away from
    zero): 2.5 x 33.33 = 83.325, less a share of 83.33, is -0.01 (PR 1186 review Low 3). The page cannot show
    such a line adding up. An unreadable number is left to the page, which refuses it."""
    from .bilingual_tax_invoice import _doc_num_to_dec
    from .document_reconciliation import round_amount

    raw = _get_attr_or_key(item, "distributed_discount_amount")
    if raw in (None, ""):
        return False
    try:
        share = _doc_num_to_dec(raw, "distributed_discount_amount")
        if share <= 0:  # no share of an invoice discount on this line: not this case
            return False
        qty = _doc_num_to_dec(_get_attr_or_key(item, "qty", 0), "item qty")
        rate = _doc_num_to_dec(_get_attr_or_key(item, "rate", 0), "item rate")
        return round_amount(qty * rate - share, 2) < 0
    except (ValueError, ArithmeticError):
        return False


def _line_amount_disagrees(item: Any) -> bool:
    """The line's stored amount (``net_amount``, else ``amount``, as the converter sends it) is not quantity x price
    less the line's share of an invoice discount, rounded to the fils half away from zero, as the page's amount check
    rounds it (``document_reconciliation.check_amounts``). The engine can round half a fils the other way, for
    2.5 x 33.33 = 83.325 (PR 1186 review Low 2); the page then refuses the line. Compared, never corrected (ADR-0031).
    A share above the amount is ``_line_discount_too_large``; a missing or unreadable number is left to the page."""
    from .bilingual_tax_invoice import _doc_num_to_dec
    from .document_reconciliation import _CTX, round_amount

    stored = _get_attr_or_key(item, "net_amount")
    stored = _get_attr_or_key(item, "amount") if stored is None else stored
    if stored in (None, ""):
        return False
    try:
        share = _get_attr_or_key(item, "distributed_discount_amount")
        share = _doc_num_to_dec(share, "distributed_discount_amount") if share not in (None, "") else Decimal(0)
        qty = _doc_num_to_dec(_get_attr_or_key(item, "qty", 0), "item qty")
        rate = _doc_num_to_dec(_get_attr_or_key(item, "rate", 0), "item rate")
        expected = round_amount(_CTX.subtract(_CTX.multiply(qty, rate), share), 2)  # the page's 80 digits
        return expected >= 0 and _doc_num_to_dec(stored, "item net_amount") != expected
    except (ValueError, ArithmeticError):
        return False


def _line_off_the_fils(item: Any) -> bool:
    """The line's price, or its share of an invoice discount, has more than 2 decimals: the page prints neither
    rounded and refuses the line (``check_amounts`` on the tax invoice's path, PR 1193 review Low 3). A quantity may
    have more. An unreadable number is left to the page."""
    from .bilingual_tax_invoice import _doc_num_to_dec
    from .document_reconciliation import decimals_of, on_grid

    try:
        share = _get_attr_or_key(item, "distributed_discount_amount")
        share = _doc_num_to_dec(share, "distributed_discount_amount") if share not in (None, "") else Decimal(0)
        rate = _doc_num_to_dec(_get_attr_or_key(item, "rate", 0), "item rate")
        return decimals_of(rate) > 2 or (share > 0 and not on_grid(share, 2))
    except (ValueError, ArithmeticError):
        return False


def _line_below_zero(item: Any) -> bool:
    """Quantity x price is below zero once rounded to the fils, on a line without a share of an invoice discount
    (one with a share is ``_line_discount_too_large``): the page refuses the line (``check_amounts``, PR 1193 review
    Low 3). -1 x -5 is 5 and prints. An unreadable number is left to the page."""
    from .bilingual_tax_invoice import _doc_num_to_dec
    from .document_reconciliation import _CTX, round_amount

    try:
        share = _get_attr_or_key(item, "distributed_discount_amount")
        if share not in (None, "") and _doc_num_to_dec(share, "distributed_discount_amount") != 0:
            return False
        qty = _doc_num_to_dec(_get_attr_or_key(item, "qty", 0), "item qty")
        rate = _doc_num_to_dec(_get_attr_or_key(item, "rate", 0), "item rate")
        return round_amount(_CTX.multiply(qty, rate), 2) < 0
    except (ValueError, ArithmeticError):
        return False


# The line fields the converter reads an exemption reason from (``bilingual_tax_invoice``, its line loop), in pairs:
# it sends the first of a pair that is set, and the page refuses any value but None or "" (PR 1186 review Low 2,
# PR 1193 review Low 3: so a 0 in the second field is refused, and a 0 in the first alone prints). The page shows
# none. None of them is installed by this repository.
_EXEMPTION_REASON_PAIRS = (("custom_exemption_reason_code", "exemption_reason_code"),
                           ("custom_exemption_reason_text", "exemption_reason_text"))


def _line_exemption_reason(item: Any) -> bool:
    return any((_get_attr_or_key(item, first) or _get_attr_or_key(item, second)) not in (None, "")
               for first, second in _EXEMPTION_REASON_PAIRS)


def plain_blockers(doc: Any) -> list[str]:
    """Catalogue codes of what the plain invoice page refuses on the invoice's own fields (the list above),
    in the order the page names them. The same tests as the page's: the terms as the page reads them (an empty
    editor is no terms), the amendment reason, an item discount (``_has_item_discount``), a cash or non-trade
    discount with an amount (the converter's test), a line whose discount share is above its amount, a line whose
    stored amount is not its quantity x price as the page rounds it, a price or a share with more than 2 decimals,
    a line below zero, an exemption reason on a line, an advance or
    several deliveries (``print_blockers``), and a rounded total. Also the profit margin scheme
    answered Yes, in its own words (posting refuses it for every company)."""
    from .uae_invoice_routing import _has_item_discount, _nonzero, _plain  # the router imports this module

    codes = []
    currency = str(_get_attr_or_key(doc, "currency") or "").strip().upper()
    if currency and currency != "AED":
        codes.append("uae_plain_invoice_currency_unsupported")
    if _is_note(doc):
        codes.append("uae_plain_invoice_note_unsupported")
    if _raw(doc, FLAG_FIELDS["profit_margin_scheme"]) == "Yes":  # refused at posting too, for every company
        codes.append(PROFIT_MARGIN_UNSUPPORTED)
    if _plain(_get_attr_or_key(doc, "terms")):
        codes.append("uae_plain_invoice_terms_unsupported")
    if _get_attr_or_key(doc, "custom_amendment_reason") or _get_attr_or_key(doc, "reason_for_issuance"):
        codes.append("uae_plain_invoice_amendment_reason_unsupported")
    items = _get_attr_or_key(doc, "items") or []
    if any(_has_item_discount(item) for item in items):
        codes.append("uae_plain_invoice_item_discount_unsupported")
    if _get_attr_or_key(doc, "is_cash_or_non_trade_discount") and _nonzero(doc, "discount_amount"):
        codes.append("uae_plain_invoice_cash_discount_unsupported")
    if any(_line_discount_too_large(item) for item in items):
        codes.append("uae_plain_invoice_line_discount_too_large")
    fils = currency in ("", "AED")  # the fils of the AED; these three never name one line twice
    if fils and any(_line_amount_disagrees(item) and not _line_off_the_fils(item) for item in items):
        codes.append("uae_plain_invoice_line_amount_disagrees")
    if fils and not _is_note(doc) and any(_line_off_the_fils(item) for item in items):
        codes.append("uae_plain_invoice_line_decimals_unsupported")
    if fils and not _is_note(doc) and any(_line_below_zero(item) and not _line_off_the_fils(item) for item in items):
        codes.append("uae_plain_invoice_line_below_zero")
    if any(_line_exemption_reason(item) for item in items):
        codes.append("uae_plain_invoice_exemption_reason_unsupported")
    codes += [_PLAIN_OF_TAX.get(code, code) for code in print_blockers(doc)]  # one added later stays refused
    if _nonzero(doc, "rounding_adjustment"):
        codes.append("uae_plain_invoice_rounded_total_unsupported")
    return codes


# Card 32 (the partner's A, 2026-12-29, ADR-0183): a UAE company without a TRN may post an invoice that
# carries no VAT; one that carries VAT is refused (``SUPPLIER_TRN_NEEDED``, at posting by
# ``uae_party_facts._judged``). The UAE tax invoice page never prints such an invoice; it prints as a plain
# invoice (``uae_invoice_routing``, kind ``plain_invoice_ae``). To be confirmed by a UAE tax adviser before
# the first real customer (UNVERIFIED reading).
SUPPLIER_TRN_NEEDED = "uae_supplier_trn_needed_for_vat"


# Card 32: these answered ``Yes`` state a VAT treatment, so they carry VAT for a company without a TRN
# (the builder's strict reading, #1182 review Low 3, not part of the card; Q-1031 asks the tax adviser).
# The profit margin scheme is refused for every company (``PROFIT_MARGIN_UNSUPPORTED``).
_VAT_ANSWERS = ("reverse_charge", "raised_by_buyer", "agent_supply", "implementing_state_supply")


def _not_nil(value: Any) -> bool:
    """A stated amount other than 0; an unreadable one counts as stated (``Decimal`` raises)."""
    return value not in (None, "") and Decimal(str(value).strip()) != 0


def carries_vat(doc: Any) -> bool:
    """False only when nothing on the invoice states VAT, read strictly (card 32): no tax or charge row
    at all (a freight row too, and a row of nothing), no total of taxes and charges, no tax refund to
    tourists other than 0 (the engine's own ``tourist_tax_return``, which its UAE VAT return counts as
    VAT), no key in any line's ``item_tax_rate`` (a 0 or ``N/A`` too: a rate of 0 states a zero-rated
    supply), no zero-rated or exempt mark and no VAT category on a line, and none of ``_VAT_ANSWERS``
    answered ``Yes``. Anything that cannot be read carries VAT (fail closed). No amount is computed or
    changed (ADR-0031)."""
    return vat_mark(doc) is not None


def _row_number(row: Any, position: int) -> int:
    """The row's own number (the engine's ``idx``), else its place in the table, from 1."""
    idx = _get_attr_or_key(row, "idx")
    return idx if isinstance(idx, int) and not isinstance(idx, bool) and idx > 0 else position


# The words of each mark ``vat_mark`` finds; the ones with a number name a row or a line.
_MARK_KEYS = {"is_zero_rated": "uae_vat_mark_zero_rated", "is_exempt": "uae_vat_mark_exempt"}


def vat_mark(doc: Any) -> tuple[str, int | str | None] | None:
    """The first mark ``carries_vat`` finds, in its order, as ``(catalogue key, row or line number)``, or
    ``(key, answer's field)`` for an answer, or ``(key, None)``; None when the invoice carries no VAT
    (#1182 review Low 2). Something that cannot be read is a mark of its own (fail closed)."""
    line = None
    try:
        for position, row in enumerate(_get_attr_or_key(doc, "taxes") or [], start=1):
            return "uae_vat_mark_tax_row", _row_number(row, position)
        if _get_attr_or_key(doc, "taxes"):  # a value that is not a list of rows
            return "uae_vat_mark_tax_row", None
        if _not_nil(_get_attr_or_key(doc, "total_taxes_and_charges")):
            return "uae_vat_mark_tax_total", None
        if _not_nil(_get_attr_or_key(doc, "tourist_tax_return")):
            return "uae_vat_mark_tourist_refund", None
        for position, item in enumerate(_get_attr_or_key(doc, "items") or [], start=1):
            line = _row_number(item, position)
            if item_tax_map(_get_attr_or_key(item, "item_tax_rate")):
                return "uae_vat_mark_line_rate", line
            for mark in ("is_zero_rated", "is_exempt"):
                if _ticked(_get_attr_or_key(item, mark)):
                    return _MARK_KEYS[mark], line
            if any(_raw(item, field) for field in ("custom_vat_category", "vat_category")):
                return "uae_vat_mark_category", line
        line = None
    except Exception:
        return ("uae_vat_mark_unreadable_line", line) if line is not None else ("uae_vat_mark_unreadable", None)
    for answer in _VAT_ANSWERS:
        if _raw(doc, FLAG_FIELDS[answer]) == "Yes":
            return "uae_vat_mark_yes_to", FLAG_FIELDS[answer]
    return None


def vat_mark_words(doc: Any, fm: Any = None) -> str:
    """The refusal's sentence naming the first VAT mark (``vat_mark``) in the catalogue's words, in the language of
    the person ``fm`` serves (``_Words``; English without one); empty when there is none."""
    found = vat_mark(doc)
    if found is None:
        return ""
    words = _Words(fm)
    key, where = found
    text = words(key)
    if isinstance(where, int):
        text += " " + words.value(where)
    elif isinstance(where, str):
        text += " " + words.field(where)
    return words("uae_vat_mark_found") + " " + text + "."


# ADR-0188 (rows 1a to 1c of the question on #950): what the UAE page can never print because of its total, refused at
# posting with the reason and the way out. A total still rounded is refused by both pages (``uae_rounded_total_unsupported``
# and the plain list), so for every UAE company; an invoice discount taken off the total after VAT only by the tax
# invoice page (``uae_discount_after_vat_unsupported``): the plain page of a company without a TRN prints it (Eldon's
# answer on #1186). The same tests as the pages'. A note is not judged here: its own checks refuse a rounded note once
# the rate file is signed (ADR-0179), and until then a UAE note posts unchecked, as before.
ROUNDED_TOTAL_NOT_POSTABLE = "uae_rounded_total_not_postable"
DISCOUNT_AFTER_VAT_NOT_POSTABLE = "uae_discount_after_vat_not_postable"


def _nonzero_or_unreadable(doc: Any, field: str) -> bool:
    from .uae_invoice_routing import _nonzero  # the router imports this module

    try:
        return _nonzero(doc, field)
    except (ValueError, ArithmeticError):  # the page cannot read it either
        return True


def total_refusals(fm: Any, doc: Any) -> list[str]:
    """Codes of ``ROUNDED_TOTAL_NOT_POSTABLE`` and ``DISCOUNT_AFTER_VAT_NOT_POSTABLE`` for an invoice that is not a
    note; the company's record is read only for a discount after VAT (``party_facts.plain_sale``). Nothing is computed."""
    codes = [ROUNDED_TOTAL_NOT_POSTABLE] if _nonzero_or_unreadable(doc, "rounding_adjustment") else []
    basis = str(_get_attr_or_key(doc, "apply_discount_on") or "").strip()
    if basis == "Grand Total" and _nonzero_or_unreadable(doc, "discount_amount"):  # the converter's test
        try:
            plain = party_facts.plain_sale(fm, doc)
        except Exception:  # fail closed: the tax invoice page refuses it
            plain = False
        if not plain:
            codes.append(DISCOUNT_AFTER_VAT_NOT_POSTABLE)
    return codes


def _warn_if_unprintable(fm: Any, doc: Any) -> None:
    """Eldon's wish (2026-12-24): a warning on the draft, never a refusal, when the invoice could be
    posted but its UAE print would be refused for good (the fields lock after posting). In the same
    message, the supplier and buyer details and the rounding setting that posting refuses
    (``party_facts.print_refusals``; the partner's answer of 2026-12-29 on #1161 review M1), under
    their own heading. And, while the VAT rate pin is unsigned, the sentences about the VAT rate
    ("EE: A"; review M1 on #1059: VAT typed by hand). The words are loaded only when there is
    something to say, and never stop a save (``_say``, item 2 of Eldon's side's read of #1059)."""
    try:  # card 32: a company without a TRN and an invoice without VAT print the plain page (PR 1186 review M2)
        plain = party_facts.plain_sale(fm, doc)
    except Exception:  # never stops a save; the print refuses in its own words
        plain = False
    try:  # the plain page's list, under its own heading, or the tax invoice's
        codes: list[str] | None = plain_blockers(doc) if plain else print_blockers(doc)
    except Exception:  # a warning never stops a save (Eldon's item 9 on #1027); the print refuses
        codes = None  # warned without a reason
    try:  # refused at posting too (``uae_party_facts.copy_at_posting``)
        parties: list[str] | None = party_facts.print_refusals(fm, doc)
    except Exception:  # never stops a save; posting checks again
        parties = None
    try:
        rate_codes = draft_rate_warning(doc, fm)
    except Exception:  # never stops a save; posting decides
        rate_codes = []
    try:  # refused at posting too (ADR-0188), so said under that heading and not as a print blocker
        totals = total_refusals(fm, doc)
    except Exception:  # never stops a save; posting checks again
        totals = []
    if ROUNDED_TOTAL_NOT_POSTABLE in totals and codes:
        codes = [code for code in codes if code != "uae_plain_invoice_rounded_total_unsupported"]
    stopping = [*totals, *(parties or [])]
    # The list of what stops posting comes last, under its own heading; beside it the print blockers do
    # not say that the invoice can be posted.
    lead = (("uae_plain_invoice_will_not_print" if stopping else "uae_plain_invoice_posts_but_will_not_print")
            if plain else "uae_invoice_will_not_print" if stopping else "uae_invoice_posts_but_will_not_print")
    head = [lead, *(codes or [])] if codes or codes is None else []
    stops = ["uae_invoice_will_not_post", *stopping] if stopping else []
    failed = ["uae_invoice_checks_not_run"] if parties is None else []
    _say(fm, head + rate_codes + failed + stops)  # one message per save


def _warn_if_late(fm: Any, doc: Any) -> None:
    """Art. 67(1): a warning, never a refusal, when the invoice is dated more than 14 days after
    the date of supply. Nothing is changed, and a failure to show it never stops a save (``_say``)."""
    supplied = _as_date(_get_attr_or_key(doc, SUPPLY_DATE_FIELD))
    posted = _as_date(_get_attr_or_key(doc, "posting_date"))
    if supplied and posted and (posted - supplied).days > LATE_INVOICE_DAYS:
        _say(fm, ["uae_invoice_late_after_supply"])


def fill_defaults(doc: Any, method: str | None = None, *, frappe_module: Any = None) -> None:
    """``validate`` hook: suggest the defaults on a UAE company's draft. The save that posts runs
    ``validate`` with docstatus 1, and an invoice inserted already posted too: neither is filled,
    so posting refuses a blank instead of taking an answer nobody saw (ADR-0142 point 1). On that
    save a suggestion whose facts changed in the same call is cleared, and so is a person's answer whose facts
    changed (ADR-0142 addendum 2), so posting refuses it. The answers cleared because a fact changed are named in
    one message, on a draft save and on the save that posts."""
    fm = frappe_module or _frappe()
    docstatus = _get_attr_or_key(doc, "docstatus") or 0
    if docstatus in (0, 1) and _has_field(doc, PARTY_FACTS_FIELD):
        party_facts.clear(doc)  # any company: only the posting check writes the copy (ADR-0142 point 8)
    # The Company is read with the system's rights on purpose: an unreadable one would read as not
    # in the UAE, and the checks would then be skipped (fail open).
    if docstatus not in (0, 1) or _is_note(doc) or not _is_uae_company(fm, _get_attr_or_key(doc, "company")):
        _keep_stored_source(doc, fm)
        return
    if not _has_field(doc, SOURCE_FIELD):
        # No column for the record of who answered (the first patch not run, or failed half way): a
        # suggestion would later read as a person's answer, so nothing is filled. Refused at posting.
        return
    # Also while an answer field is not installed yet (a later patch not run): the installed answers
    # are handled as always and the record keeps who gave them (#1160 review M1); posting is refused.
    _warn_asked_again(fm, _apply_defaults(fm, doc, fill=docstatus == 0))
    if docstatus == 0:
        _warn_if_late(fm, doc)
        _warn_if_unprintable(fm, doc)


def _has_fields(doc: Any) -> bool:
    return all(_has_field(doc, field) for field in INSTALLED_FIELDS)


def _has_field(doc: Any, field: str) -> bool:
    meta = getattr(doc, "meta", None)
    return isinstance(doc, dict) and field in doc if meta is None else bool(meta.has_field(field))


def _as_date(value: Any) -> date | None:
    """A date or a canonical ISO date text, as the print reads it; a timestamp is not a date."""
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(canonical_date(value))
    except (HijriDateError, TypeError, ValueError):
        return None


def posting_refusals(doc: Any, billing_country: str = "") -> list[str]:
    """Catalogue codes of what the stored facts lack or contradict; empty when they may be posted.
    ``billing_country``: the billing address's country as ``_address_country`` reads it, ``""``
    when unknown. Only a customer abroad (a stated country other than ``AE``) may be
    answered ``No`` with a VAT number on file; the page does not print that number as a TRN. A
    missing billing address, or one without a country, is not abroad: posting is refused and the
    message asks for the address (ADR-0142 point 1). A sale stated as under the profit margin scheme
    is refused (point 7), here too: the stricter reading, as the fields lock after posting."""
    if not _has_fields(doc):
        return ["uae_invoice_facts_not_installed"]
    codes = []
    raw = _get_attr_or_key(doc, SUPPLY_DATE_FIELD)
    supplied, posted = _as_date(raw), _as_date(_get_attr_or_key(doc, "posting_date"))
    if raw in (None, ""):
        codes.append("uae_supply_date_missing")
    elif supplied is None:
        codes.append("uae_supply_date_invalid")
    elif posted is None or supplied > posted:
        # Decree-Law Art. 25(7): the invoice date is one of the dates the supply date is the earliest of.
        codes.append("uae_supply_date_after_issue")
    registered, trn = _answer(doc, BUYER_REGISTERED_FIELD), str(_get_attr_or_key(doc, "tax_id") or "").strip()
    if not registered:
        codes.append("uae_buyer_registration_missing")
    elif registered == "Yes" and not trn:
        codes.append("uae_buyer_trn_missing")
    elif registered == "No" and trn and billing_country == "AE":
        codes.append("uae_buyer_trn_unexpected")
    elif registered == "No" and trn and not billing_country:
        codes.append("uae_buyer_country_needed")
    if missing_special_cases(doc):
        codes.append("uae_special_cases_missing")
    if _answer(doc, FLAG_FIELDS["profit_margin_scheme"]) == "Yes":
        codes.append(PROFIT_MARGIN_UNSUPPORTED)
    return codes


def missing_special_cases(doc: Any) -> list[str]:
    """The special-case fields without a ``Yes`` or ``No``, in their order."""
    return [field for field in FLAG_FIELDS.values() if not _answer(doc, field)]


def unreadable_line_rates(doc: Any) -> bool:
    """True when a line has an ``item_tax_rate`` that cannot be read: text that is not one JSON
    object, a repeated key (``{"A": 15, "A": 5}``), or a value that is not a finite number, also
    after the divide by 100 (``"1e999999999"``); the engine's ``N/A`` is readable. The shared adapter
    would fall back to the document's rate or take the last value; the UAE checks refuse instead.
    Blank and ``{}`` are left alone, as there. Different rates under different accounts are read:
    only the VAT account's key counts (``uae_vat_account``)."""
    for item in _get_attr_or_key(doc, "items") or []:
        try:
            item_tax_map(_get_attr_or_key(item, "item_tax_rate"))
        except (ValueError, TypeError, ArithmeticError, RecursionError):
            return True
    return False


def rate_refusals(doc: Any, fm: Any = None) -> list[str]:
    """Codes when the invoice carries a VAT rate on the company's VAT account that is not the
    reviewed UAE VAT file's standard rate on the date of supply, or that rate cannot be used;
    otherwise empty. Each line's rate is read from the account the accountant named
    (``uae_vat_account``); nothing is computed or corrected (ADR-0031).

    * While the pinned VAT file is unsigned and gives no rate, posting is not refused here: the draft
      is warned and the print refuses (the partner's "EE: A" of 2026-12-24, Eldon's "Q: C"). A file
      whose pin says unsigned gives no rate (Eldon's item 1 on #1027), so "no rate in force" can
      only come from a signed pin.
    * Once the pin says signed (Eldon's Medium 1 on #982), an invoice that carries a VAT rate is
      refused when the rate cannot be used: the file missing, changed or unverified, a sign-off after
      the server's clock, the AE pack unreadable (``uae_standard_rate_unavailable``), or no rate in
      force on the date of supply (``uae_standard_rate_not_in_force``). So is VAT typed as an
      amount on an account of type Tax (Eldon's item 3 on #1027, ``typed_on_tax_account``).
    * With a rate, an invoice that carries a VAT rate is refused when the account file is not signed
      (out of the order of the partner's "R. A", fail closed), when the company's books lack the
      account, no row is on it, two are, or the row is not a percentage of the net amount; and any
      invoice with a tax amount typed on an account of type Tax (``typed_code``: beside a right VAT
      row its own words that name the row, rows "3, 5" of the read of #1027; with no row on the found
      VAT account ``uae_vat_row_missing``, Eldon's item 1 on #1049; else ``uae_vat_row_not_percentage``,
      item 3), next to a wrong rate when there is one. Beside the VAT row, a row worked out from a
      rate with an amount on another account of type Tax, or on one whose type is blank or cannot be
      read, is refused too (``uae_tax_row_on_other_tax_account``, next to a wrong rate and a typed
      row's code when there are any): Eldon's side's second read of #1027 (High); type Tax: card 15
      (2026-12-26, A); blank: "A for all as recommended" (2026-12-26 14:11:33Z); unreadable: fail closed.
    * Once the pin says signed, in both cases, a tax amount typed on an account whose type is blank
      or cannot be read is refused with its own code (``UNTYPED``, the partner's "OO: A").

    Only the account, the VAT row and the line rates are checked here; the line treatments, the VAT
    row's amount against the total tax and the lines against that total are checked at print only.
    No date of supply: refused by ``posting_refusals``, no rate is chosen."""
    return _rate_refusals(doc, fm)[0]


def _rate_refusals(doc: Any, fm: Any) -> tuple[list[str], tuple[Rows, Rows, Rows]]:
    """``rate_refusals`` and the rows it judged, from its one ``tax_rows`` call (each row's account
    type read once, item 1 of Eldon's side's read of #1059): typed on an account of type Tax, typed on
    one of a blank or unreadable type, and the rows beside the VAT row (card 15, A), so that the
    message names exactly the rows the check refused."""
    from .uae_invoice_routing import _load_ae_pack  # the router imports this module

    supplied = _as_date(_get_attr_or_key(doc, SUPPLY_DATE_FIELD))
    if supplied is None:
        return [], ([], [], [])
    try:
        standard, missing = standard_rate(_load_ae_pack()["tax"].get("taxCodesRef"), supplied)
    except (OSError, ValueError, KeyError, TypeError, re.error):
        standard, missing = None, UNAVAILABLE
    if standard is None and not pinned_signed():
        return [], ([], [], [])  # "EE: A": the draft is warned, posting goes on
    if standard is None:
        rows = tax_rows(doc, fm)
        # A VAT rate, or VAT typed as an amount on the VAT account or on any account of type Tax.
        codes = [missing] if carries_rate(doc) or line_rates(doc, fm)[1] or rows[0] else []
    else:
        rates, code, vat_row = line_rates(doc, fm)  # an unreadable line rate gives UNREADABLE here first
        # Beside the VAT row ``line_rates`` found, read in the same pass as the typed rows (card 15, A).
        rows = tax_rows(doc, fm, shares=vat_row is not None,
                        vat_head=_get_attr_or_key(vat_row, "account_head") if vat_row is not None else None)
        wrong = ["uae_vat_rate_not_standard"] if {r for r in rates or [] if r != 0} - {standard} else []
        # A wrong rate, a typed row and a row beside the VAT row: every reason at once (Eldon's item 1
        # on #1049).
        codes = [code] if code else wrong + ([typed_code(doc, fm)] if rows[0] else []) \
            + ([OTHER_TAX] if rows[2] else [])
    return codes + ([UNTYPED] if rows[1] else []), rows


# A note's date of supply (CMP-046 notes slice, UNVERIFIED reading for the accountant and the lawyer).
# No original named: no ``return_against`` and no line linked, or no ``return_against`` and a line unlinked.
NOTE_ORIGINAL_MISSING = "uae_note_original_missing"
# Not found, a draft or cancelled, another company or customer, itself a note (a return or a debit
# note), a line link that is not a Sales Invoice line or is not found, or any read that failed.
NOTE_ORIGINAL_UNUSABLE = "uae_note_original_unusable"
NOTE_ORIGINAL_NO_SUPPLY_DATE = "uae_note_original_supply_date_missing"
NOTE_ORIGINALS_DISAGREE = "uae_note_originals_disagree"  # several originals with different dates of supply
_ORIGINAL_FIELDS = ["name", "docstatus", "company", "customer", "is_return", "is_debit_note", SUPPLY_DATE_FIELD]


def _originals(fm: Any, doc: Any) -> set[str]:
    """The invoices a note names: ``return_against`` and the invoice of each line's
    ``sales_invoice_item`` (the original line, set when the engine makes a return). Read with the
    system's rights, as the Company country; a line link that does not resolve to a Sales Invoice
    line raises, so the caller refuses. Without ``return_against`` every line must name its
    original line, else none is named (empty): a line without one is never judged on another's date."""
    header = _raw(doc, "return_against")
    names = {header} - {""}
    for item in _get_attr_or_key(doc, "items") or []:
        link = _raw(item, "sales_invoice_item")
        if not link and not header:
            return set()
        if link:
            row = fm.db.get_value("Sales Invoice Item", link, ["parent", "parenttype"], as_dict=True)
            if not row or _get_attr_or_key(row, "parenttype") != "Sales Invoice" or not _raw(row, "parent"):
                raise LookupError("a line names no Sales Invoice line")
            names.add(_raw(row, "parent"))
    return names


def note_supply_day(fm: Any, doc: Any) -> tuple[date | None, str | None]:
    """``(day, None)``: the date of supply of the invoice(s) a note names, all equal; otherwise
    ``(None, code)``. Each original must exist, be posted, belong to the note's company and
    customer, not be a note itself, and hold a valid date of supply. A date typed on the note itself
    is never read: the original's date chooses the rate and the account, never the person posting.
    Any failed read refuses (fail closed). UNVERIFIED tax reading (ADR on notes at posting)."""
    try:
        names = _originals(fm, doc)
        if not names:
            return None, NOTE_ORIGINAL_MISSING
        rows = [fm.db.get_value("Sales Invoice", name, _ORIGINAL_FIELDS, as_dict=True) for name in sorted(names)]
    except Exception:
        return None, NOTE_ORIGINAL_UNUSABLE
    days = set()
    for row in rows:
        if (not row or str(_get_attr_or_key(row, "docstatus")) != "1" or _is_note(row)
                or _raw(row, "company") != _raw(doc, "company") or _raw(row, "customer") != _raw(doc, "customer")):
            return None, NOTE_ORIGINAL_UNUSABLE
        day = _as_date(_get_attr_or_key(row, SUPPLY_DATE_FIELD))
        if day is None:
            return None, NOTE_ORIGINAL_NO_SUPPLY_DATE
        days.add(day)
    return (days.pop(), None) if len(days) == 1 else (None, NOTE_ORIGINALS_DISAGREE)


class _OnSupplyDay:
    """A read-only view of a note whose date of supply is ``day``; every other field is the note's.
    Nothing is written to the note (a change in ``before_submit`` would be stored)."""

    def __init__(self, doc: Any, day: date) -> None:
        self._doc, self._day = doc, day.isoformat()

    def __getattr__(self, name: str) -> Any:
        return self._day if name == SUPPLY_DATE_FIELD else getattr(self._doc, name)


def _on_supply_day(doc: Any, day: date) -> Any:
    return {**doc, SUPPLY_DATE_FIELD: day.isoformat()} if isinstance(doc, dict) else _OnSupplyDay(doc, day)


def check_before_posting(doc: Any, method: str | None = None, *, frappe_module: Any = None) -> None:
    """``before_submit`` hook: refuse posting with every reason; the party details and the rounding
    setting only once the rest passes (``copy_at_posting``). Nothing is filled here. A note:
    nothing while the rate pin says unsigned, and no record is read (as before); once signed, the
    company is read to know its country (no Sales Invoice is read outside the UAE), and a UAE note
    gets only the posting VAT checks, on the original invoice's date of supply, and a refusal when
    that date cannot be found; when those pass, its lines against its original's (VAT rate and
    amount, currency, and for a credit note what is left of the original; ``compare_refusals``,
    ADR-0179)."""
    fm = frappe_module or _frappe()
    note = _is_note(doc)
    if (note and not pinned_signed()) or not _is_uae_company(fm, _get_attr_or_key(doc, "company")):
        return
    if note:
        day, code = note_supply_day(fm, doc)
        if code:
            _refuse(fm, doc, [code], ([], [], []))
            return
        view = _on_supply_day(doc, day)
        rate_codes, typed = _rate_refusals(view, fm)
        codes, accounts = (rate_codes, []) if rate_codes else compare_refusals(fm, doc, day)
        _refuse(fm, view, codes, typed, accounts)
        return
    codes = posting_refusals(doc, _address_country(fm, _get_attr_or_key(doc, "customer_address")))
    codes += total_refusals(fm, doc)  # ADR-0188
    rate_codes, typed = _rate_refusals(doc, fm)  # one read per row: the codes and the names
    codes += rate_codes
    if codes:
        _refuse(fm, doc, codes, typed)
    # Last, once nothing else refuses: the parties, read with the posting user's own rights (ADR-0142
    # point 8), refused with every reason the page would refuse them for (the partner's answer of 2026-12-29).
    party_facts.copy_at_posting(fm, doc, lambda refused: _refuse(fm, doc, refused, ([], [], [])))
    _warn_if_late(fm, doc)


def _refuse(fm: Any, doc: Any, codes: list[str], typed: tuple[Rows, Rows, Rows],
            accounts: list[str] | None = None) -> None:
    """Throw every reason in the catalogue's words, in the person's language (``_Words``), with the names each one
    needs (``accounts``: the note's own accounts named by ``compare_refusals``, quoted and escaped)."""
    if codes:
        words, said = _Words(fm), []
        for code in dict.fromkeys(codes):
            text = words(code)
            if code == "uae_special_cases_missing":  # name each blank field
                text += " (" + words.join(words.field(f) for f in missing_special_cases(doc)) + ")"
            elif code in NUMBERED and (number := named_number(doc)):
                # The account to look for: the number in force on the date of supply.
                text += " " + words("uae_vat_account_number") + " " + words.value(number)
            elif code == CHARGE_EXCEEDS and accounts:
                text += " " + words.join(words.value(account) for account in accounts)
            elif code == SUPPLIER_TRN_NEEDED and (mark := vat_mark_words(doc, fm)):  # #1182 review Low 2
                text += " " + mark
            elif code in (TYPED_BESIDE_VAT, UNTYPED, OTHER_TAX):  # which rows, as typed; no account number
                rows = typed[2 if code == OTHER_TAX else 1 if code == UNTYPED else 0]
                text += " " + words("uae_tax_row_typed_rows") + " " + words.join(
                    words.value(name) for name in typed_row_names(doc, fm, rows=rows))
            said.append(text)
        fm.throw(" ".join(said))


__all__ = ["ALL_FIELDS", "BUYER_REGISTERED_FIELD", "FLAG_FIELDS", "SUPPLIER_TRN_NEEDED",
           "carries_vat", "INSTALLED_FIELDS", "plain_blockers", "PARTY_FACTS_FIELD", "vat_mark", "vat_mark_words",
           "PROFIT_MARGIN_UNSUPPORTED", "SOURCE_FIELD", "total_refusals",
           "SUPPLY_DATE_FIELD", "check_before_posting", "field_definitions", "fill_defaults",
           "flag_defaults", "install_fields", "missing_special_cases", "note_supply_day", "posting_refusals",
           "print_blockers", "rate_refusals", "registered_default", "unreadable_line_rates"]
