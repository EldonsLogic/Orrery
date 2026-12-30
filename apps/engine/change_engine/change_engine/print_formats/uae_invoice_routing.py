"""Route a UAE company's installed invoice print to the UAE tax invoice layout (CMP-046, ADR-0125).

``render_frappe_sales_invoice_html`` calls this when the Company record's country is the UAE. It
builds the layout's payload from the posted invoice and refuses, in the words of the label
catalogue, whatever the layout needs and the record does not say. Nothing is assumed and no amount
is computed here (ADR-0031):

* the five special-case flags (the fifth: the profit margin scheme, ADR-0142 point 7), the recipient's registration and the supply date come only from the
  invoice fields of ``uae_invoice_facts``; a blank or unknown value is "not stated" and is refused;
* a line without VAT needs a treatment stated on the line: the engine can set its own zero-rated
  mark by itself, so that mark alone is not a statement;
* the supplier, the buyer and the per-row tax rounding setting come from the copy made when the
  invoice was posted (ADR-0142 point 8, ``uae_party_facts``); without one the invoice is refused (an
  invoice reaches this page without one only while its company's country is still the UAE; after a
  change it takes that country's page from the live records). The records are still read first, with
  the printing user's own rights, by the converter;
* the TRN pattern comes from the AE country pack. The standard VAT rate comes from the one UAE VAT
  file the pack's ``tax.taxCodesRef`` names (Q-945, ADR-0142 point 3; ``uae_vat_rates``), for the
  invoice's date of supply; the pack holds no rate (Q-657). Until that file is reviewed, an invoice
  with a standard-rated line is refused. A line's rate is read from the tax row on the company's VAT
  account, which the accountant names (``uae_vat_account``); no named and signed account, no VAT
  row on a taxed invoice, two VAT rows, or a VAT row that is not a percentage of the net amount are
  refused, and the message names the account number to look for;
* outside dev and test the pack's status must be one the pack loader accepts in production, and its
  ``templateRef`` must name this layout: that reference is the release switch of ADR-0125 item 6.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import functools
import html
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping

from .bilingual_tax_invoice import (
    _COUNTRY_KEYS,
    InvoiceBranding,
    InvoiceReadRefused,
    _doc_num_to_dec,
    _format_issue_date,
    _get_attr_or_key,
)
from .brand_tokens import BrandingError
from .branded_documents import (
    _HIDDEN_MARKS,
    _PLAIN_KIND,
    _PRINTED_ADDRESS_KEYS,
    _PRINTED_LINE_KEYS,
    _PRINTED_PARTY_KEYS,
    render_branded_uae_plain_invoice_html,
)
from .document_labels import DOCUMENT_LABELS, ENGINE_ENV_VAR, REVIEW_EXEMPT_ENVS
from .document_layout import DOCUMENT_KINDS, LockedLayoutViolation, only_forbidden_words
# Sales Invoice fields that state what Art. 59 needs and the engine does not hold, installed and
# defaulted by ``uae_invoice_facts`` (ADR-0142). Each answer is the text "Yes" or "No" with a blank
# option, never a tick box. The page reads the stored answer and never fills a default.
from .uae_invoice_facts import (
    BUYER_REGISTERED_FIELD,
    FLAG_FIELDS,
    SUPPLY_DATE_FIELD,
    carries_vat,
    plain_blockers,
    print_blockers,
)
from .uae_tax_invoice import (
    KIND,
    UaeTaxInvoiceRefused,
    _CATEGORIES,
    _ENGLISH_ADDRESS_KEYS,
    _is_exactly_uae,
    _refuse_unbuilt_cases,
    _seller_countries,
    render_branded_uae_tax_invoice_html,
)
from .uae_party_facts import MISSING as PARTIES_MISSING, stored_parties, stored_rounding, with_fixed_parties
from .uae_vat_account import NOT_IN_FORCE, NUMBERED, line_rates, named_number
from .uae_vat_rates import standard_rate

_ZERO = Decimal(0)
TEMPLATE_REF = f"apps/engine/change_engine/change_engine/print_formats/uae_tax_invoice.py#{KIND}"
# Card 32: the plain invoice has a release switch of its own, so releasing the tax invoice does not release
# it before a UAE tax adviser confirms it. The pack schema has no such template kind yet: outside dev and
# test it stays refused until the schema and the AE pack name it.
PLAIN_TEMPLATE_REF = "apps/engine/change_engine/change_engine/print_formats/branded_documents.py#plain_invoice_ae"
_AE_PACK = Path("components/compliance/country_pack/packs/ae/0.1.0/pack.json")
# The pack loader's PRODUCTION_STATUSES (CMP-034). Its module cannot be imported here: it needs the
# JSON Schema library, which the bench does not have. A test keeps the two sets equal.
_PRODUCTION_STATUSES = frozenset({"certified", "regulated"})
_COMPONENTS_ROOT_VAR = "PLATFORM_COMPONENTS_ROOT"  # as in change_engine.compliance

_ANSWERS = {"Yes": True, "No": False}
# Markup an editor leaves around words. Any other tag (an image, a table) is content of its own.
_TEXT_TAG_RE = re.compile(r"</?(?:div|p|br|span|b|strong|i|em|u)\b[^>]*>", re.IGNORECASE)


class UaeInvoiceNotPrintable(UaeTaxInvoiceRefused):
    """A UAE invoice the installed print refuses, with every reason in plain words.

    ``codes`` are keys of the label catalogue. The Arabic is unreviewed (ADR-0033), so it is kept
    on ``message_ar`` for a screen that may show it once a native speaker approves it, as in
    ``CompanyCountryMissing``. ``account_number``: the VAT account number named by the signed file,
    added to the words after an account code (``uae_vat_account.NUMBERED``); never a code.
    """

    def __init__(self, codes: list[str], account_number: str | None = None) -> None:
        self.codes = tuple(dict.fromkeys(codes))
        texts = [DOCUMENT_LABELS[code] for code in self.codes]
        if account_number and NUMBERED & set(self.codes):
            ar, en = DOCUMENT_LABELS["uae_vat_account_number"]
            texts.append((f"{ar} {account_number}", f"{en} {account_number}"))
        self.message_ar = " ".join(ar for ar, _ in texts)
        self.message_en = " ".join(en for _, en in texts)
        super().__init__(self.codes[0], self.message_en)

    def __str__(self) -> str:
        return self.message_en


@functools.lru_cache(maxsize=1)
def _load_ae_pack() -> dict[str, Any]:
    """The AE pack file as shipped; the pack loader's JSON Schema library is not on the bench."""
    env_root = os.environ.get(_COMPONENTS_ROOT_VAR)
    env_path = Path(env_root).expanduser().resolve() if env_root else None
    # The variable may name the components folder itself, as the i18n loader also accepts.
    roots = ([env_path, env_path.parent] if env_path else []) + list(
        Path(__file__).resolve().parents)
    path = next((root / _AE_PACK for root in roots if (root / _AE_PACK).is_file()), None)
    if path is None:
        raise OSError("the AE country pack is not installed")
    pack = json.loads(path.read_text(encoding="utf-8"))
    pattern, templates = pack["tax"]["vatNumberPattern"], pack["printFormats"]["templates"]
    if ((pack["countryCode"], pack["packId"], pack["version"]) != ("AE", "ae", _AE_PACK.parent.name)
            or not isinstance(pattern, str) or not pattern.strip()
            or not isinstance(templates, list)
            or not all(isinstance(template, dict) for template in templates)):
        raise ValueError("not a usable AE country pack")
    re.compile(pattern)
    return pack


def _ae_pack() -> dict[str, Any]:
    try:
        return _load_ae_pack()
    except (OSError, ValueError, KeyError, TypeError, re.error) as exc:
        raise UaeInvoiceNotPrintable(["uae_country_pack_unavailable"]) from exc


def _released(pack: Mapping[str, Any], kind: str = "tax_invoice", ref: str = TEMPLATE_REF) -> bool:
    """Released outside dev and test only by a production status and a template naming ``ref``; a pack of
    any other shape is not released (refused with a code, PR 1186 review Low 6)."""
    if os.environ.get(ENGINE_ENV_VAR, "").strip().lower() in REVIEW_EXEMPT_ENVS:
        return True
    status = pack.get("status")
    if not isinstance(status, str) or status not in _PRODUCTION_STATUSES:
        return False
    formats = pack.get("printFormats")
    templates = formats.get("templates") if isinstance(formats, Mapping) else None
    return isinstance(templates, list) and any(
        isinstance(t, Mapping) and t.get("kind") == kind and t.get("templateRef") == ref for t in templates)


def _plain(value: Any) -> str:
    """A rich-text field's content; an empty editor's markup is blank, an image is not."""
    return html.unescape(_TEXT_TAG_RE.sub(" ", str(value or ""))).strip()


def _nonzero(source: Any, name: str) -> bool:
    raw = _get_attr_or_key(source, name)
    return raw not in (None, "") and _doc_num_to_dec(raw, name) != _ZERO


def _has_item_discount(item: Any) -> bool:
    """The engine's price is after its item discount, which Art. 59(1)(i) wants shown."""
    if _nonzero(item, "discount_amount") or _nonzero(item, "discount_percentage"):
        return True
    return _nonzero(item, "price_list_rate") and (
        _doc_num_to_dec(_get_attr_or_key(item, "price_list_rate"), "price_list_rate")
        > _doc_num_to_dec(_get_attr_or_key(item, "rate", 0), "item rate"))


def _rounds_tax_per_row(fm: Any) -> bool:
    """False only when the engine says per-row tax rounding is off; unreadable counts as on. Read at
    posting, with the system's rights, into the copy (``uae_party_facts``)."""
    try:
        value = fm.db.get_single_value("Accounts Settings", "round_row_wise_tax")
    except Exception:
        return True
    return value not in (0, "0")


def _line_category(item: Any, line: Mapping[str, Any]) -> str:
    """The line's stated VAT category. The engine's marks can only lead to a refusal: an exempt
    line is never shown as zero rated, and a taxed line marked zero rated contradicts itself."""
    category = line.get("vat_category") or ""
    if _nonzero(item, "is_exempt"):
        return "E"
    if _nonzero(item, "is_zero_rated") and Decimal(line.get("vat_rate") or 0) > _ZERO:
        return "Z"
    return category


def _supply_date(doc: Any) -> str | None:
    """The stated supply date; None when it is blank or is not a date (``_refusals`` says which)."""
    try:
        return _format_issue_date(_get_attr_or_key(doc, SUPPLY_DATE_FIELD))
    except InvoiceReadRefused:  # a hidden supply date is a refusal, not a blank one (ERP-025, #965 review)
        raise
    except ValueError:
        return None


def _party(party: Mapping[str, Any]) -> dict[str, Any]:
    """The party with its second address line once: without fields of their own, the converter
    sends that line as the building number and again as the district."""
    address = dict(party.get("address") or {})
    if address.get("building_no") and address["building_no"] == address.get("district"):
        del address["building_no"]
    return {**party, "address": address}


def _with_vat_rate(item: Any, line: Mapping[str, Any], rate: Decimal) -> dict[str, Any]:
    """The line with the rate read from the company's VAT account in place of the converter's
    first-row reading, and the converter's category rule applied to that rate: the line's stated
    category, else ``S`` for a rate above 0, else ``Z`` with an exemption reason."""
    stated = str(_get_attr_or_key(item, "custom_vat_category") or _get_attr_or_key(item, "vat_category")
                 or "").strip().upper()
    reason = line.get("exemption_reason_code") or line.get("exemption_reason_text")
    category = stated or ("S" if rate > _ZERO else "Z" if reason else "")
    return {**line, "vat_rate": format(rate, "f"), "vat_category": category}


def _uae_payload(doc: Any, invoice: Mapping[str, Any], rates: list[Decimal] | None = None
                 ) -> dict[str, Any]:
    """The converter's invoice plus the facts of the UAE layout; an unstated fact stays None.
    ``rates``: each line's rate on the company's VAT account (``uae_vat_account.line_rates``)."""
    def answer(field: str) -> bool | None:
        raw = _get_attr_or_key(doc, field)
        return _ANSWERS.get(raw.strip()) if isinstance(raw, str) else None

    items = _get_attr_or_key(doc, "items") or []
    lines = invoice["lines"] if rates is None else [
        _with_vat_rate(item, line, rate) for item, line, rate in zip(items, invoice["lines"], rates, strict=True)]
    kind = invoice["transaction_type"]
    payload = {
        **invoice,
        # The full tax invoice is valid wherever a tax invoice is required (Art. 59(4)); the
        # converter's own guess of "simplified" follows the Saudi rules.
        "invoice_type": "standard",
        "transaction_type": kind if kind in ("credit_note", "debit_note") else "invoice",
        "supply_date": _supply_date(doc),
        "seller": _party(invoice["seller"]),
        # Only a stated reason: the invoice remarks are not one (ADR-0125, routing items).
        "amendment_reason": _get_attr_or_key(doc, "custom_amendment_reason")
        or _get_attr_or_key(doc, "reason_for_issuance"),
        # Sent so that they are refused, not dropped from the page without a word.
        "terms": _plain(_get_attr_or_key(doc, "terms")),
        "lines": [{**line, "vat_category": _line_category(item, line)}
                  for item, line in zip(items, lines, strict=True)],
        **{flag: answer(field) for flag, field in FLAG_FIELDS.items()},
    }
    if isinstance(invoice.get("buyer"), Mapping):
        payload["buyer"] = _uae_buyer(doc, _party(invoice["buyer"]))
    return payload


def _uae_buyer(doc: Any, buyer: Mapping[str, Any]) -> dict[str, Any]:
    """The buyer with the TRN and registration the UAE page prints; also judged at posting
    (``uae_party_facts.print_refusals``)."""
    raw = _get_attr_or_key(doc, BUYER_REGISTERED_FIELD)
    registered = _ANSWERS.get(raw.strip()) if isinstance(raw, str) else None
    # Only the TRN the posted invoice carries: never the customer record's, read at print time
    # (ADR-0142 point 8). Posting checked it against the stated registration and its format.
    trn = str(_get_attr_or_key(doc, "tax_id") or "").strip() or None
    country = str((buyer.get("address") or {}).get("country_code") or "")
    if registered is False and country not in ("", "AE"):
        # A customer abroad answered not registered: a foreign VAT number is not a TRN. A missing or
        # blank country is not abroad, as at posting: the number stays and the page refuses it.
        trn = None
    return {**buyer, "vat_number": trn, "vat_registered": registered}


def _lacks_details(party: Mapping[str, Any]) -> bool:
    """No name, or no address beyond a country, by the layout's own rule."""
    words = "".join(str(party["address"].get(key) or "") for key in _ENGLISH_ADDRESS_KEYS)
    return not party.get("name") or not any(char.isalnum() for char in words)


def _party_refusals(payload: Mapping[str, Any], trn_re: re.Pattern[str]) -> list[str]:
    codes = []
    seller, buyer = payload["seller"], payload.get("buyer")
    if _lacks_details(seller):
        codes.append("uae_supplier_details_missing")
    if not trn_re.fullmatch(seller.get("vat_number") or ""):
        codes.append("uae_supplier_trn_invalid")
    if any(c and not _is_exactly_uae(c) for c in _seller_countries(seller)):
        # A company address in another country: the layout refuses it too (its country check).
        codes.append("uae_supplier_address_not_in_uae")
    if not isinstance(buyer, Mapping):
        return [*codes, "uae_buyer_details_missing"]
    trn, registered = buyer.get("vat_number"), buyer["vat_registered"]
    if registered is None:
        codes.append("uae_buyer_registration_missing")
    elif registered and not trn:
        codes.append("uae_buyer_trn_missing")
    elif trn and not registered:
        codes.append("uae_buyer_trn_unexpected")
    if trn and not trn_re.fullmatch(trn):
        codes.append("uae_buyer_trn_invalid")
    if _lacks_details(buyer):
        codes.append("uae_buyer_details_missing")
    return codes


def _treatment_refusals(lines: list[Mapping[str, Any]]) -> list[str]:
    codes = []
    for line in lines:
        category, taxed = line["vat_category"], Decimal(line.get("vat_rate") or 0) > _ZERO
        if not category:
            codes.append("uae_vat_treatment_not_stated")
        elif (category not in _CATEGORIES or (category == "S") != taxed
              or line.get("exemption_reason_code") or line.get("exemption_reason_text")):
            codes.append("uae_vat_treatment_unsupported")
    return codes


def _refusals(doc: Any, payload: Mapping[str, Any], fm: Any, pack: Mapping[str, Any],
              account_code: str | None = None, vat_row: Any = None) -> list[str]:
    codes = []
    if payload["supply_date"] is None:
        blank = _get_attr_or_key(doc, SUPPLY_DATE_FIELD) in (None, "")
        codes.append("uae_supply_date_missing" if blank else "uae_supply_date_invalid")
    codes += _party_refusals(payload, re.compile(pack["tax"]["vatNumberPattern"]))
    if any(payload[flag] is None for flag in FLAG_FIELDS):
        codes.append("uae_special_cases_missing")
    if payload["terms"]:
        codes.append("uae_terms_unsupported")
    if payload["amendment_reason"]:
        codes.append("uae_amendment_reason_unsupported")
    if not account_code:  # otherwise the lines still carry the converter's first-row reading
        codes += _treatment_refusals(payload["lines"])
    if any(_has_item_discount(item) for item in _get_attr_or_key(doc, "items") or []):
        codes.append("uae_item_discount_unsupported")
    if payload["totals"].get("apply_discount_on") == "Grand Total":
        codes.append("uae_discount_after_vat_unsupported")
    # An advance, several deliveries or a price with VAT inside: refused; the draft is warned by the
    # same test (``uae_invoice_facts.print_blockers``).
    codes += print_blockers(doc)
    if _nonzero(doc, "rounding_adjustment"):
        # The customer is asked for the rounded total, not the grand total the page prints.
        codes.append("uae_rounded_total_unsupported")
    if stored_rounding(doc):  # the setting when the invoice was posted (ADR-0142 point 8)
        codes.append("uae_row_tax_rounding_unsupported")
    # An unreadable line rate comes as ``account_code`` (``line_rates``), also with no tax row.
    if account_code == NOT_IN_FORCE and payload["supply_date"] is None:
        pass  # no date of supply: refused above, no account is chosen (as no rate is)
    elif account_code:  # no named and signed VAT account, none in the books, no VAT row, or two
        codes.append(account_code)
    elif vat_row is not None:
        # The VAT row's posted amount must be the invoice's whole tax: a fee or freight row on
        # another account would otherwise print as VAT. Compared, never corrected.
        amount = _get_attr_or_key(vat_row, "tax_amount_after_discount_amount")
        amount = _get_attr_or_key(vat_row, "tax_amount") if amount in (None, "") else amount
        try:
            same = _doc_num_to_dec(amount, "tax_amount") == _doc_num_to_dec(
                _get_attr_or_key(doc, "total_taxes_and_charges", 0), "total_taxes_and_charges")
        except (ValueError, TypeError, ArithmeticError):
            same = False
        if not same:
            codes.append("uae_invoice_details_disagree")
    rates = {Decimal(line["vat_rate"]) for line in payload["lines"] if line.get("vat_rate")}
    taxed = {r for r in rates if r != _ZERO}
    if taxed and payload["supply_date"] is not None and not account_code:
        # The rate of the date of supply, so an invoice still prints after a later change. Compared
        # with the posted rate, never put in its place. No date: refused above, no rate is chosen.
        rate, missing = standard_rate(pack["tax"].get("taxCodesRef"),
                                      date.fromisoformat(payload["supply_date"]))
        if rate is None:
            codes.append(missing)
        elif taxed - {rate}:
            codes.append("uae_vat_rate_not_standard")
    return codes


# Added last to a refusal of the plain page: a posted invoice cannot be changed, so the words of each case say
# only what is so, and this says what can still be done (PR 1186 review M1). Not for a note.
PLAIN_POSTED_WAY_OUT = "uae_plain_invoice_posted_way_out"
PLAIN_NOTE = "uae_plain_invoice_note_unsupported"


def _plain_refusals(doc: Any, payload: Mapping[str, Any]) -> list[str]:
    """What the plain page refuses (card 32), in its own words (PR 1186 review M1, M2). Kept from the tax invoice:
    the parties' names and addresses and a company in the UAE (also when no country is stated, as the tax
    invoice's own check, which the plain path does not run). Then the plain list (``plain_blockers``), which
    the draft is warned of: another currency, a note, terms, an amendment reason, an item discount, a cash or
    non-trade discount, a line whose discount share is above its amount, a line amount the page does not reach, a
    price or share with more than 2 decimals, a line below zero, an exemption reason, an advance, several deliveries
    and a rounded total. Not asked: the TRNs, the date of supply, the VAT account, rate and treatment (no VAT is
    printed), and the basis of an invoice discount (below)."""
    seller, buyer = payload["seller"], payload.get("buyer")
    codes = ["uae_supplier_details_missing"] if _lacks_details(seller) else []
    countries = _seller_countries(seller)
    if any(c and not _is_exactly_uae(c) for c in countries) or not any(_is_exactly_uae(c) for c in countries):
        codes.append("uae_supplier_address_not_in_uae")
    if not isinstance(buyer, Mapping) or _lacks_details(buyer):
        codes.append("uae_buyer_details_missing")
    # An invoice discount on the grand total is not refused here, unlike on the tax invoice: without any tax
    # row the engine spreads it over the net total on either basis (erpnext 15.129.2 taxes_and_totals.py,
    # get_total_for_discount_amount and apply_discount_amount, read, not run). ``check_amounts`` and the page
    # check it; a cash or non-trade discount, not spread, is refused in the list. Our reading, an open
    # question to Eldon's side.
    codes += plain_blockers(doc)
    if codes and PLAIN_NOTE not in codes:
        codes.append(PLAIN_POSTED_WAY_OUT)
    return codes


# PR 1186 review Low 1 and Nit, on the plain page only. The page leaves its hidden marks off the free texts it
# prints (``branded_documents._HIDDEN_MARKS``); here the same rule also takes U+061C (the Arabic letter mark) off
# those texts, and all of these marks off the parties' countries, which the page prints but does not clean. The
# supplier's country is judged before (``_plain_refusals``, whose check ignores such marks). A number, a date, a
# currency, a VAT field and the supplier's TRN are not cleaned: the page still refuses a mark in them.
_PLAIN_MARKS = {**_HIDDEN_MARKS, ord("\u061c"): None}
# U+200C (zero-width non-joiner) is kept in every printed text: Arabic and Persian names use it. It only stops a text
# from hiding the tax invoice's title from the page's own check, which reads it as a letter: "Tax<U+200C>Invoice".
_NON_JOINER = "\u200c"
_PARTY_TEXT_KEYS = (*_PRINTED_PARTY_KEYS, *_COUNTRY_KEYS)
_ADDRESS_TEXT_KEYS = (*_PRINTED_ADDRESS_KEYS, *_COUNTRY_KEYS)


def _cleaned(container: Mapping[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: value.translate(_PLAIN_MARKS) if key in keys and isinstance(value, str) else value
            for key, value in container.items()}


def _plain_print_view(payload: Mapping[str, Any]) -> dict[str, Any]:
    """The payload with the plain page's free texts and the parties' countries cleaned of ``_PLAIN_MARKS``."""
    data = _cleaned(payload, ("invoice_id",))
    for key in ("seller", "buyer"):
        party = data.get(key)
        if isinstance(party, Mapping):
            party = _cleaned(party, _PARTY_TEXT_KEYS)
            if isinstance(party.get("address"), Mapping):
                party["address"] = _cleaned(party["address"], _ADDRESS_TEXT_KEYS)
            data[key] = party
    if isinstance(data.get("lines"), list):
        data["lines"] = [_cleaned(line, _PRINTED_LINE_KEYS) if isinstance(line, Mapping) else line
                         for line in data["lines"]]
    return data


def _printed_texts(data: Mapping[str, Any]) -> list[str]:
    texts = [data.get("invoice_id")]
    for key in ("seller", "buyer"):
        party = data.get(key)
        if isinstance(party, Mapping):
            texts += [party.get(k) for k in _PARTY_TEXT_KEYS]
            address = party.get("address")
            texts += [address.get(k) for k in _ADDRESS_TEXT_KEYS] if isinstance(address, Mapping) else []
    for line in data.get("lines") if isinstance(data.get("lines"), list) else []:
        texts += [line.get(k) for k in _PRINTED_LINE_KEYS] if isinstance(line, Mapping) else []
    return [text for text in texts if isinstance(text, str)]


def _squeezed(text: str) -> str:
    return "".join(text.split()).replace(_NON_JOINER, "").casefold()


def _title_behind_non_joiner(data: Mapping[str, Any]) -> bool:
    """True when a printed text that holds U+200C holds a forbidden phrase of the plain page once U+200C and all
    spaces are taken out of both (the page's own comparison ignores case and spacing, ``document_layout._flat``);
    the text itself prints unchanged. One field at a time: a title split across two fields, or in the brand name,
    is not read here (PR 1193 review Low 2, Q-1031)."""
    phrases = [_squeezed(phrase) for phrase in DOCUMENT_KINDS[_PLAIN_KIND].forbidden]
    return any(phrase in _squeezed(text) for text in _printed_texts(data) if _NON_JOINER in text for phrase in phrases)


def _plain_invoice(doc: Any, payload: Mapping[str, Any], pack: Mapping[str, Any],
                   branding: InvoiceBranding | Mapping[str, Any] | None) -> str:
    if not _released(pack, "plain_invoice", PLAIN_TEMPLATE_REF):
        raise UaeInvoiceNotPrintable(["uae_plain_invoice_not_released"])
    codes = _plain_refusals(doc, payload)
    if codes:
        raise UaeInvoiceNotPrintable(codes)
    payload = _plain_print_view(payload)
    if _title_behind_non_joiner(payload):
        raise UaeInvoiceNotPrintable(["uae_plain_invoice_title_words", PLAIN_POSTED_WAY_OUT])
    try:
        return render_branded_uae_plain_invoice_html(payload, branding=_branding(branding))
    except BrandingError:
        raise
    except LockedLayoutViolation as exc:
        if only_forbidden_words(exc.problems):  # a name or an item holds the tax invoice's title (Low 4)
            raise UaeInvoiceNotPrintable(["uae_plain_invoice_title_words", PLAIN_POSTED_WAY_OUT]) from exc
        raise UaeInvoiceNotPrintable(["uae_plain_invoice_details_disagree"]) from exc
    except ValueError as exc:  # the page's own checks, whose words are for developers
        raise UaeInvoiceNotPrintable(["uae_plain_invoice_details_disagree"]) from exc


def _branding(branding: InvoiceBranding | Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    if isinstance(branding, InvoiceBranding):
        return {"display_name": branding.display_name, "primary_color": branding.primary_color,
                "logo": branding.logo_data_uri, "mono_logo": branding.mono_logo,
                "remove_powered_by": branding.remove_powered_by}
    return branding


def render_uae_sales_invoice_html(
    doc: Any,
    invoice: Mapping[str, Any],
    *,
    frappe_module: Any,
    branding: InvoiceBranding | Mapping[str, Any] | None = None,
) -> str:
    """The UAE full tax invoice of a posted engine invoice, or a refusal that says why. A company without
    a TRN at posting gets the plain invoice of an invoice without VAT (card 32).

    ``invoice`` is what ``sales_invoice_to_zatca_dict`` made of ``doc``.
    """
    if _get_attr_or_key(doc, "docstatus") != 1:
        raise UaeInvoiceNotPrintable(["uae_invoice_not_posted"])
    invoice = with_fixed_parties(doc, invoice)  # as ``render_frappe_sales_invoice_html`` already did
    payload = _uae_payload(doc, invoice)
    stored = stored_parties(doc)
    # Card 32: a company without a TRN posted an invoice without VAT; it is not a tax invoice and prints as
    # a plain invoice, behind its own release switch. The copy decides, so it stays so after a TRN is added.
    # With VAT (a copy posting never writes) the TRN is refused below, as before. Decided first, so that the
    # plain page refuses in its own words, never the tax invoice's (PR 1186 review M1).
    plain = stored is not None and not str(stored[0].get("vat_number") or "").strip() and not carries_vat(doc)
    if not plain:
        try:  # first: a credit note is not a list of missing answers
            _refuse_unbuilt_cases(payload)
        except UaeTaxInvoiceRefused as exc:
            code = exc.code
            if code == "uae_tax_note_unsupported" and not str(
                    payload["seller"].get("vat_number") or "").strip() and not carries_vat(doc):
                # A note holds no copy (posting writes none), so its words follow its own company TRN; it is
                # refused either way.
                code = PLAIN_NOTE
            raise UaeInvoiceNotPrintable([code]) from exc
    pack = _ae_pack()
    if not plain and not _released(pack):
        raise UaeInvoiceNotPrintable(["uae_tax_invoice_not_released"])
    if stored is None:  # posted before the copy existed: the UAE page is never read from the records
        raise UaeInvoiceNotPrintable([PARTIES_MISSING])
    if plain:
        return _plain_invoice(doc, payload, pack, branding)
    rates, account_code, vat_row = line_rates(doc, frappe_module)
    if rates is not None:
        payload = _uae_payload(doc, invoice, rates)
    codes = _refusals(doc, payload, frappe_module, pack, account_code, vat_row)
    if codes:
        raise UaeInvoiceNotPrintable(codes, named_number(doc) if account_code in NUMBERED else None)
    try:
        return render_branded_uae_tax_invoice_html(
            payload, vat_number_pattern=pack["tax"]["vatNumberPattern"], branding=_branding(branding))
    except BrandingError:
        raise  # not about the invoice; worded by the branding check every layout shares
    except ValueError as exc:  # the layout's own checks, whose words are for developers
        raise UaeInvoiceNotPrintable(["uae_invoice_details_disagree"]) from exc


__all__ = ["BUYER_REGISTERED_FIELD", "FLAG_FIELDS", "PLAIN_TEMPLATE_REF", "SUPPLY_DATE_FIELD", "TEMPLATE_REF",
           "UaeInvoiceNotPrintable", "render_uae_sales_invoice_html"]
