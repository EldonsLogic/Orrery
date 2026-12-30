"""Bilingual (Arabic/English, RTL) tax invoice HTML and PDF print format (ERP-007).

Supports two explicit modes:
- ``zatca_sa``: Saudi ZATCA Phase 1 tax invoice / simplified invoice / credit & debit notes.
  Validates strictly via ``change_engine.compliance.generate_phase1_invoice`` (CMP-003),
  fails closed on missing fields or engine total mismatches (ADR-0031), and embeds the
  5-tag TLV QR code inside a mandatory white clear zone (>= 4 mm).
- ``neutral``: Country-neutral bilingual invoice (Phase 1A golden path / Qatar / non-ZATCA).
  Has zero runtime dependency on country-specific compliance modules while still enforcing
  engine total consistency (ADR-0031) and full Arabic/English RTL layout parity.
"""

from __future__ import annotations

import base64
import contextlib
from dataclasses import dataclass
from datetime import time, timedelta
from decimal import Decimal, InvalidOperation
import html
import json
import logging
import re
from typing import Any, Mapping
import unicodedata

from change_engine.i18n import document_label_catalogue
from change_engine.i18n.hijri import (
    HijriDateError, canonical_date, display_enabled, format_hijri, localise_digits, to_hijri,
)

from .document_tokens import document_tokens
from .qr_svg import render_qr_svg

_log = logging.getLogger(__name__)


def __getattr__(name: str):  # PEP 562: the default primary is the token, read on first access
    if name == "DEFAULT_BRANDING_PRIMARY":
        return document_tokens().primary
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_DATA_IMAGE_URI_RE = re.compile(
    r"^data:image/(png|jpeg|jpg);base64,([A-Za-z0-9+/=\s]+)$",
    re.IGNORECASE,
)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_KSA_VAT_RE = re.compile(r"^3\d{13}3$")
_MAX_LOGO_BYTES = 2 * 1024 * 1024
_TWO_DECIMALS = Decimal("0.01")
_ZERO = Decimal("0.00")
# Q-145: no Hijri date before 1365 AH until the pinned table is confirmed (the holiday calendar's
# floor too). The converter itself refuses dates past the end of its table (1500 AH).
_HIJRI_MIN_YEAR = 1365

_COUNTRY_CODES: dict[str, str] = {
    "sa": "SA",
    "saudi arabia": "SA",
    "kingdom of saudi arabia": "SA",
    "qa": "QA",
    "qatar": "QA",
    "ae": "AE",
    "uae": "AE",
    "united arab emirates": "AE",
    "eg": "EG",
    "egypt": "EG",
}

# Bilingual labels aligned with components/core/trading_ar/translations.json (ERP-006)
# and docs/brand/05-bilingual-rtl.md (equal size and weight, Arabic right, English left).
# ERP-030: read from the i18n catalogue (i18n/document_labels.json), not written here.
BILINGUAL_LABELS: dict[str, tuple[str, str]] = document_label_catalogue.labels("invoice")

# (mode, transaction type) -> title; the catalogue keys them "mode.transaction_type".
_DOC_TITLES: dict[tuple[str, str], tuple[str, str]] = {
    tuple(key.split(".", 1)): pair  # type: ignore[misc]
    for key, pair in document_label_catalogue.labels("invoice_titles").items()
}
_FALLBACK_LABELS = document_label_catalogue.labels("invoice_fallbacks")

_VAT_CATEGORY_LABELS: dict[str, tuple[str, str]] = document_label_catalogue.labels("vat_categories")

# Supplier country values and the currency that make an invoice a UAE one (ERP-016 round 6).
# Compared after ``_country_key``: Unicode format characters (such as an invisible RTL mark),
# brackets and dots dropped, upper case, runs of spaces collapsed. Covers the ISO 3166-1 alpha-2,
# alpha-3 and numeric codes, the English and Arabic names, and any ISO 3166-2 emirate code "AE-xx"
# (PR 759 round 1, M3).
_UAE_COUNTRIES = frozenset({
    "AE", "ARE", "784", "UAE", "U A E", "UNITED ARAB EMIRATES", "THE UNITED ARAB EMIRATES",
    "EMIRATES",
    "الإمارات العربية المتحدة", "الامارات العربية المتحدة", "دولة الإمارات العربية المتحدة",
    "دولة الامارات العربية المتحدة", "الإمارات", "الامارات",
})
_UAE_SUBDIVISION_RE = re.compile(r"AE-[A-Z]{2}")
# A longer country value also names the UAE when it contains "UAE", "EMIRATES" or "امارات"
# (Eldon's line-by-line of PR 759, item 6): "UAE - Dubai", "Dubai, UAE", "United Arab Emirates
# (UAE)", "الإمارات" (Arabic attaches the article). No other country's name contains them;
# "ARAB" alone, "Saudi Arabia" or "Arab Republic of Egypt" never match.
_UAE_PARTS = ("UAE", "EMIRATES", "امارات")
# ... or an emirate's name, compared as whole words after any character that is not a letter or
# digit becomes a space, so a short name such as "دبي" never matches inside another word.
_UAE_EMIRATE_NAMES = (
    "ABU DHABI", "ABUDHABI", "DUBAI", "SHARJAH", "AJMAN", "UMM AL QUWAIN", "UMM AL QAIWAIN",
    "RAS AL KHAIMAH", "FUJAIRAH",
    # Arabic, in the folded form of ``_arabic_folded``.
    "ابوظبي", "ابو ظبي", "دبي", "الشارقه", "عجمان", "ام القيوين", "راس الخيمه", "الفجيره",
)
_ARABIC_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي"})
_NOT_A_WORD_RE = re.compile(r"[\W_]+")
_BRACKETS = str.maketrans({c: " " for c in "()[]{}"})
_UAE_CURRENCY = "AED"
# Every supplier field that can carry a country, at the top level and in the address.
_COUNTRY_KEYS = ("country_code", "country", "country_name")


class UaeTaxInvoiceModeUnavailable(ValueError):
    """Neutral mode never prints a UAE invoice, in ERP-007 or the branded print (Q-553, CMP-046).

    Cabinet Decision 52/2017 Art. 59(1) (MoF consolidated text, docs/compliance/uae-tax-invoice.md,
    accessed 2026-12-16) asks for the words "Tax Invoice", the supplier TRN, the recipient's when
    registered and the tax in AED; the neutral layout guarantees none of them.
    """

    code = "uae_tax_invoice_mode_unavailable"

    def __init__(self, reason: str = "a UAE supplier cannot print in neutral mode; it needs the "
                                      "UAE tax invoice layout") -> None:
        super().__init__(f"{self.code}: {reason}")


class InvoiceReadRefused(ValueError):
    """The signed-in user may not read a record the invoice prints (ERP-025 slice 8).

    ``code`` is stable: ``invoice_not_available`` (no signed-in user; or the invoice, the company,
    the customer or one of their addresses is missing or not readable, one answer for both) or
    ``invoice_field_not_readable`` (one of those records holds a filled field the user's
    field-level rights hide). The reason names no record and no engine type.
    """

    def __init__(self, code: str, reason: str) -> None:
        super().__init__(f"{code}: {reason}")
        self.code = code


class CompanyCountryMissing(ValueError):
    """The installed print refuses a Company with no country (PR 759 round 1, M3).

    The English text is Eldon's wording (PR 759 line-by-line, item 7). Both texts live in the
    label catalogue under ``company_country_missing``; the Arabic is unreviewed (ADR-0033), so it
    is kept on ``message_ar`` for a screen that may show it once a native speaker approves it.
    """

    code = "company_country_missing"

    def __init__(self) -> None:
        from .document_labels import DOCUMENT_LABELS  # imports this module; read lazily

        self.message_ar, self.message_en = DOCUMENT_LABELS[self.code]
        super().__init__(self.message_en)


def _country(value: Any) -> str:
    return value.strip().upper() if isinstance(value, str) else ""


def _country_key(value: Any) -> str:
    """A country value as compared with ``_UAE_COUNTRIES``; a bare number counts as its text.

    Unicode format characters (category Cf, for example an RTL mark) and brackets are dropped
    (PR 759, Eldon's item 6), so a value made only of them is blank.
    """
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return ""
    value = "".join(c for c in value if unicodedata.category(c) != "Cf").translate(_BRACKETS)
    return " ".join(value.replace(".", "").split()).upper()


def _arabic_folded(key: str) -> str:
    """For matching only: Arabic marks (shadda, vowels) and tatweel dropped, letters folded."""
    kept = (c for c in key if not ("\u064b" <= c <= "\u065f" or c in "\u0670\u0640"))
    return "".join(kept).translate(_ARABIC_FOLD)


def _names_uae(value: Any) -> bool:
    """True when a country value names the UAE: a known spelling, an "AE-xx" emirate code, or a
    value with "UAE", "EMIRATES", "امارات" or an emirate's name in it (item 6). Idempotent on a
    key."""
    key = _country_key(value)
    if key in _UAE_COUNTRIES or _UAE_SUBDIVISION_RE.fullmatch(key):
        return True
    folded = _arabic_folded(key)
    words = f" {' '.join(_NOT_A_WORD_RE.sub(' ', folded).split())} "
    return (any(part in folded for part in _UAE_PARTS)
            or any(f" {name} " in words for name in _UAE_EMIRATE_NAMES))


def _seller_countries(seller: Any) -> list[Any]:
    """Every country value the supplier carries, top level then address (blank ones included)."""
    if not isinstance(seller, Mapping):
        return []
    countries = [seller.get(k) for k in _COUNTRY_KEYS]
    address = seller.get("address")
    if isinstance(address, Mapping):
        countries += [address.get(k) for k in _COUNTRY_KEYS]
    return countries


def _is_uae_seller(seller: Any) -> bool:
    """True when any country field of the supplier names the UAE (any spelling we accept)."""
    return any(_names_uae(value) for value in _seller_countries(seller))


def _is_uae_invoice(data: Mapping[str, Any]) -> bool:
    """True when the supplier is in the UAE or the invoice is in AED (the branded neutral rule)."""
    return _country(data.get("currency")) == _UAE_CURRENCY or _is_uae_seller(data.get("seller"))


@dataclass(frozen=True)
class InvoiceBranding:
    """Tenant branding overrides constrained by docs/brand/12-tenant-theming.md."""

    display_name: dict[str, str] | str | None = None
    primary_color: str | None = None  # None: the primary token
    logo_data_uri: str | None = None
    mono_logo: bool = False
    remove_powered_by: bool = False


@dataclass(frozen=True)
class ResolvedBranding:
    display_name_ar: str | None
    display_name_en: str | None
    primary_color: str
    logo_data_uri: str | None
    mono_logo: bool
    remove_powered_by: bool


def _srgb_channel_to_linear(channel: int) -> float:
    s = channel / 255.0
    return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4


def contrast_ratio_on_white(hex_color: str) -> float:
    """Compute WCAG 2.x contrast ratio of a ``#RRGGBB`` colour against white."""
    if not isinstance(hex_color, str) or not _HEX_COLOR_RE.fullmatch(hex_color.strip()):
        raise ValueError(f"Invalid hex color '{hex_color}'; expected '#RRGGBB'")
    cleaned = hex_color.strip()
    r = int(cleaned[1:3], 16)
    g = int(cleaned[3:5], 16)
    b = int(cleaned[5:7], 16)
    lum = (
        0.2126 * _srgb_channel_to_linear(r)
        + 0.7152 * _srgb_channel_to_linear(g)
        + 0.0722 * _srgb_channel_to_linear(b)
    )
    return (1.0 + 0.05) / (lum + 0.05)


def _sanitize_logo_data_uri(uri: str | None) -> str | None:
    if uri is None or uri == "":
        return None
    if not isinstance(uri, str):
        raise ValueError("logo_data_uri must be a string")
    stripped = uri.strip()
    match = _DATA_IMAGE_URI_RE.fullmatch(stripped)
    if not match:
        raise ValueError(
            "logo_data_uri must be a base64 PNG or JPEG data URI (SVG/external URLs are forbidden)"
        )
    mime_sub = match.group(1).lower()
    b64_body = re.sub(r"\s+", "", match.group(2))
    try:
        raw = base64.b64decode(b64_body, validate=True)
    except Exception as exc:
        raise ValueError(f"Invalid base64 payload in logo_data_uri: {exc}") from exc
    if not raw:
        raise ValueError("logo_data_uri payload cannot be empty")
    if len(raw) > _MAX_LOGO_BYTES:
        raise ValueError(f"logo_data_uri exceeds 2 MB limit ({len(raw)} bytes)")
    canonical_sub = "jpeg" if mime_sub == "jpg" else mime_sub
    return f"data:image/{canonical_sub};base64,{base64.b64encode(raw).decode('ascii')}"


def resolve_invoice_branding(
    branding: InvoiceBranding | Mapping[str, Any] | None,
) -> ResolvedBranding:
    """Validate and normalize tenant branding for white-paper invoices."""
    if branding is None:
        return ResolvedBranding(
            display_name_ar=None,
            display_name_en=None,
            primary_color=document_tokens().primary,
            logo_data_uri=None,
            mono_logo=False,
            remove_powered_by=False,
        )

    if isinstance(branding, InvoiceBranding):
        raw_display = branding.display_name
        raw_primary = branding.primary_color
        raw_logo = branding.logo_data_uri
        mono_logo = bool(branding.mono_logo)
        remove_powered_by = bool(branding.remove_powered_by)
    elif isinstance(branding, Mapping):
        raw_display = branding.get("display_name", branding.get("displayName"))
        raw_primary = branding.get("primary_color", branding.get("primary"))
        raw_logo = branding.get("logo_data_uri", branding.get("logoDataUri"))
        mono_logo = bool(branding.get("mono_logo", branding.get("monoLogo", False)))
        remove_powered_by = bool(
            branding.get("remove_powered_by", branding.get("removePoweredBy", False))
        )
    else:
        raise TypeError("branding must be an InvoiceBranding, mapping, or None")

    tokens = document_tokens()
    primary = (raw_primary or tokens.primary).strip()
    contrast_ratio_on_white(primary)  # validates the '#RRGGBB' shape with the existing message
    # The primary is drawn on the page surface and on the panel background (labels, table
    # headers, totals row), so it must reach WCAG AA on both, not only on white.
    from change_engine.print_formats.brand_tokens import contrast_ratio

    ratio = min(contrast_ratio(primary, tokens.surface), contrast_ratio(primary, tokens.background))
    if ratio < 4.5:
        raise ValueError(
            f"Branding primary color '{primary}' fails WCAG AA contrast on the invoice surfaces "
            f"({ratio:.2f}:1 < 4.50:1)"
        )

    name_ar: str | None = None
    name_en: str | None = None
    if isinstance(raw_display, str):
        cleaned = raw_display.strip()
        if len(cleaned) > 40:
            raise ValueError("display_name must be 40 characters or fewer")
        if cleaned:
            name_ar = cleaned
            name_en = cleaned
    elif isinstance(raw_display, Mapping):
        ar_val = raw_display.get("ar")
        en_val = raw_display.get("en")
        if ar_val is not None:
            name_ar = str(ar_val).strip() or None
            if name_ar and len(name_ar) > 40:
                raise ValueError("display_name['ar'] must be 40 characters or fewer")
        if en_val is not None:
            name_en = str(en_val).strip() or None
            if name_en and len(name_en) > 40:
                raise ValueError("display_name['en'] must be 40 characters or fewer")
    elif raw_display is not None:
        raise ValueError("display_name must be a string, {'ar': ..., 'en': ...} mapping, or None")

    logo_uri = _sanitize_logo_data_uri(raw_logo)
    return ResolvedBranding(
        display_name_ar=name_ar,
        display_name_en=name_en,
        primary_color=primary,
        logo_data_uri=logo_uri,
        mono_logo=mono_logo,
        remove_powered_by=remove_powered_by,
    )


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _ltr(value: Any) -> str:
    return f'<bdi dir="ltr">{_esc(value)}</bdi>'


def _printable_hijri(gregorian: str) -> str:
    """The Hijri ISO date of a Gregorian one, refused as out of range before the Q-145 floor.

    The one range rule for every document that prints a Hijri row (ERP-019).
    """
    hijri = to_hijri(gregorian)
    if int(hijri[:4]) < _HIJRI_MIN_YEAR:
        raise HijriDateError("calendar_range")
    return hijri


def _ltr_hijri(hijri: str, number_system: str) -> str:
    """A numeric Hijri date (ISO, Western digits) as printed: year, month, day in both digit systems.

    The one direction handling for every document that prints a Hijri row (ERP-019).
    """
    value = localise_digits(hijri, number_system)
    if number_system == "eastern_arabic":
        # A hyphen between Arabic-Indic digits runs right to left, which prints the year last;
        # left-to-right marks keep year-month-day, the order of the Gregorian date above it.
        value = value.replace("-", "\u200e-\u200e")
    return _ltr(value)


def _to_dec(val: Any, field_name: str) -> Decimal:
    if isinstance(val, Decimal):
        dec = val
    elif isinstance(val, (int, str)) and not isinstance(val, bool):
        try:
            dec = Decimal(str(val).strip())
        except InvalidOperation as exc:
            raise ValueError(f"{field_name} '{val}' is not a valid decimal number") from exc
    else:
        raise ValueError(f"{field_name} must be Decimal, int, or numeric string")
    if not dec.is_finite():
        raise ValueError(f"{field_name} must be finite")
    return dec


def _fmt_money(val: Any, field_name: str = "amount") -> str:
    dec = _to_dec(val, field_name)
    return f"{dec.quantize(_TWO_DECIMALS):,.2f}"


_LINE_ALLOCATION_FIELD = "distributed_discount_amount"


def _held_line_allocation(line: Mapping[str, Any], idx: int) -> Decimal | None:
    """The line's share of a document discount as the engine holds it; None when absent or zero.

    Display only (ERP-030): never computed, rounded or subtracted here. A negative share or one
    off the two-decimal grid the invoice prints is refused, never corrected.
    """
    raw = line.get(_LINE_ALLOCATION_FIELD)
    if raw in (None, ""):
        return None
    value = _to_dec(raw, f"line {idx} {_LINE_ALLOCATION_FIELD}")
    if value < _ZERO:
        raise ValueError(f"line {idx}: {_LINE_ALLOCATION_FIELD} {value} cannot be negative")
    if value != value.quantize(_TWO_DECIMALS):
        raise ValueError(f"line {idx}: {_LINE_ALLOCATION_FIELD} {value} must already be "
                         "rounded to 2 decimals")
    return value if value > _ZERO else None


def _line_allocation_html(allocation: Decimal) -> str:
    """The allocation under the line discount, labelled through ``label_pair`` (ADR-0033)."""
    from .document_labels import label_pair  # imports this module; read lazily

    ar, en = label_pair("invoice_discount_included")
    return (
        '<div class="line-alloc">'
        f'<span class="line-alloc-ar">{_esc(ar)}</span>'
        f'<span class="line-alloc-en">{_esc(en)}</span>'
        f"{_ltr(f'{allocation:,.2f}')}"
        "</div>"
    )


def _names_a_discount(raw: Any) -> bool:
    """A discount field carries a discount unless blank or an explicit numeric zero."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return False
    try:
        return _to_dec(raw, "discount") != _ZERO
    except ValueError:
        return True  # not a number: still a discount the print must not ignore


def _carries_document_discount(invoice_data: Mapping[str, Any]) -> bool:
    """True when a document discount field, or a line's share of one, carries a value (ERP-030).

    Also True for a shape this cannot read (the invoice, its totals or a line not a mapping), so
    the check refuses it instead of the print going ahead unchecked. A line's own ``discount``
    alone is deliberately not a trigger (see the lines loop below).
    """
    from .document_reconciliation import (  # imports this module; read lazily
        CASH_DISCOUNT_FIELD, DOCUMENT_DISCOUNT_FIELD, LINE_ALLOCATION_FIELD,
        OTHER_DOCUMENT_DISCOUNT_FIELDS, OTHER_LINE_ALLOCATION_FIELDS, PERCENTAGE_FIELD, _blank,
    )

    if not isinstance(invoice_data, Mapping):
        return True  # cannot be read; the snapshot refuses it
    totals = invoice_data.get("totals")
    if not isinstance(totals, Mapping):
        if totals not in (None, ""):
            return True  # cannot be read; the snapshot or the check refuses it
        totals = {}
    for container in (invoice_data, totals):
        for name in (DOCUMENT_DISCOUNT_FIELD, *OTHER_DOCUMENT_DISCOUNT_FIELDS, PERCENTAGE_FIELD):
            if _names_a_discount(container.get(name)):
                return True
        # Exactly the check's rule (``_refuse_cash_discount``): blank, including whitespace-only
        # text, is no flag; 0, False and "0" are off; anything else goes to the check.
        cash = container.get(CASH_DISCOUNT_FIELD)
        if not _blank(cash) and cash not in (0, False, "0"):
            return True
    lines = invoice_data.get("lines")
    if lines in (None, ""):
        return False
    if not isinstance(lines, (list, tuple)):
        return True  # cannot be read without consuming it; the check refuses it
    # A line's own ``discount`` is intentionally not a trigger: it is no share of a document
    # discount, so there is nothing of one to check, and the engine path never sets it (it posts
    # the net rate and passes "0.00"). It prints as before ERP-030, not cross-checked (ZATCA mode
    # only bounds it to the line gross); the check is stricter (currency, unit price decimals)
    # and would refuse invoices that print today.
    return any(
        not isinstance(line, Mapping)  # cannot be read; the snapshot or the check refuses it
        or any(_names_a_discount(line.get(name))
               for name in (LINE_ALLOCATION_FIELD, *OTHER_LINE_ALLOCATION_FIELDS))
        for line in lines
    )


def _check_document_discount(invoice_data: Mapping[str, Any], mode: str
                             ) -> tuple[dict[str, Any], Decimal, tuple[tuple[str, str], Decimal] | None]:
    """Cross-check a discounted invoice exactly as the branded invoice does; refuse on a mismatch.

    ERP-030: ``check_amounts(..., tax_invoice=True)`` (ERP-016) compares every line with quantity
    x unit price - discount - its share of the document discount, the shares with the document
    discount and the lines with the totals; nothing is computed for printing here. Returns the
    snapshot it checked (printed instead of the caller's data, so nothing can change between check
    and print), the Discount row (the part the lines do not carry) and, in ZATCA mode, the
    informational row for the part they do (Q-552), as the branded invoice prints them. The
    snapshot, not the check's own copy, is printed: that copy folds each share into the line's
    Discount column, which this print shows as a note under it instead.
    """
    from .document_labels import label_pair
    from .document_reconciliation import check_amounts, snapshot_document

    snapshot = snapshot_document(invoice_data)
    errors: list[str] = []
    checked = check_amounts(snapshot, errors, tax_invoice=True)
    if errors or checked is None:
        raise ValueError("; ".join(errors))
    included = (
        (label_pair("invoice_discount_included"), checked.allocated)
        if mode == "zatca_sa" and checked.allocated > _ZERO else None
    )
    return snapshot, checked.discount, included


def _fmt_qty(val: Any) -> str:
    dec = _to_dec(val, "quantity")
    normalized = dec.normalize()
    text = format(normalized, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _fmt_pct(vat_rate: Any) -> str:
    dec = _to_dec(vat_rate, "vat_rate")
    pct = dec * Decimal("100")
    normalized = pct.normalize()
    text = format(normalized, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return f"{text or '0'}%"


def _validate_neutral_invoice(invoice_data: Mapping[str, Any]) -> dict[str, Any]:
    """Validate minimal country-neutral invoice structure & ADR-0031 totals consistency."""
    errors: list[str] = []
    for key in ("invoice_id", "issue_date", "currency", "seller", "lines", "totals"):
        if invoice_data.get(key) in (None, "", [], {}):
            errors.append(f"Missing invoice: {key}")

    issue_date = str(invoice_data.get("issue_date") or "").strip()
    if issue_date and not _DATE_RE.fullmatch(issue_date):
        errors.append(f"Issue date '{issue_date}' must be 'YYYY-MM-DD'")

    seller = invoice_data.get("seller") or {}
    if isinstance(seller, Mapping) and not str(seller.get("name") or "").strip():
        errors.append("Seller legal name is required")

    lines = invoice_data.get("lines") or []
    if isinstance(lines, list):
        for idx, line in enumerate(lines, start=1):
            if not isinstance(line, Mapping):
                errors.append(f"Line {idx}: must be a mapping")
                continue
            if not str(line.get("description") or "").strip():
                errors.append(f"Line {idx}: description is required")
            try:
                qty = _to_dec(line.get("quantity"), f"Line {idx} quantity")
                if qty <= _ZERO:
                    errors.append(f"Line {idx}: quantity must be positive")
            except ValueError as exc:
                errors.append(str(exc))
            try:
                unit_price = _to_dec(line.get("unit_price"), f"Line {idx} unit_price")
                if unit_price < _ZERO:
                    errors.append(f"Line {idx}: unit_price cannot be negative")
            except ValueError as exc:
                errors.append(str(exc))

    totals = invoice_data.get("totals") or {}
    if isinstance(totals, Mapping) and totals:
        try:
            taxable = _to_dec(totals.get("total_taxable_amount"), "total_taxable_amount")
            vat = _to_dec(totals.get("total_vat_amount"), "total_vat_amount")
            grand = _to_dec(totals.get("grand_total"), "grand_total")
            for label, val in (
                ("Total taxable amount", taxable),
                ("Total VAT amount", vat),
                ("Grand total", grand),
            ):
                if val < _ZERO:
                    errors.append(f"{label} cannot be negative")
                if val != val.quantize(_TWO_DECIMALS):
                    errors.append(f"{label} '{val}' must already be rounded to 2 decimals")
            if taxable + vat != grand:
                errors.append(
                    f"Engine totals disagree: taxable {taxable} + VAT {vat} != grand total {grand}"
                )
        except ValueError as exc:
            errors.append(str(exc))

    tx_type = str(invoice_data.get("transaction_type") or "invoice").strip().lower()
    if tx_type in ("credit_note", "debit_note"):
        if not str(invoice_data.get("preceding_invoice_reference") or "").strip():
            errors.append(f"Preceding invoice reference is mandatory for {tx_type}")

    if errors:
        raise ValueError("; ".join(errors))
    return dict(invoice_data)


def _format_address_parts(addr: Mapping[str, Any] | None) -> tuple[str, str]:
    if not isinstance(addr, Mapping) or not addr:
        return ("", "")
    en_parts: list[str] = []
    if addr.get("building_no"):
        en_parts.append(str(addr["building_no"]).strip())
    for key in ("street", "district", "city", "postal_code", "country_code"):
        val = str(addr.get(key) or "").strip()
        if val:
            en_parts.append(val)
    ar_parts: list[str] = []
    for key in ("building_no", "street_ar", "district_ar", "city_ar", "postal_code", "country_code"):
        fallback_key = key[:-3] if key.endswith("_ar") else key
        val = str(addr.get(key) or addr.get(fallback_key) or "").strip()
        if val:
            ar_parts.append(val)
    return ("، ".join(ar_parts), ", ".join(en_parts))


def _render_party_card(
    title_ar: str,
    title_en: str,
    party: Mapping[str, Any] | None,
    *,
    fallback_none_ar: str | None = None,
    fallback_none_en: str | None = None,
) -> str:
    if not isinstance(party, Mapping) or not party:
        default_ar, default_en = _FALLBACK_LABELS["party_unspecified"]
        fallback_none_ar = default_ar if fallback_none_ar is None else fallback_none_ar
        fallback_none_en = default_en if fallback_none_en is None else fallback_none_en
        return (
            '<div class="party-card">'
            f'<div class="card-header"><span class="bi-ar">{_esc(title_ar)}</span>'
            f'<span class="bi-en">{_esc(title_en)}</span></div>'
            f'<div class="card-body">'
            f'<div class="bi-row muted"><span class="bi-ar">{_esc(fallback_none_ar)}</span>'
            f'<span class="bi-en">{_esc(fallback_none_en)}</span></div>'
            "</div></div>"
        )

    name_en = str(party.get("name") or "").strip()
    name_ar = str(party.get("name_ar") or "").strip() or name_en
    vat_num = str(party.get("vat_number") or "").strip()
    cr_num = str(party.get("cr_number") or "").strip()
    buyer_id_type = str(party.get("buyer_id_type") or "").strip()
    buyer_id_val = str(party.get("buyer_id_value") or "").strip()
    addr_ar, addr_en = _format_address_parts(party.get("address"))

    rows: list[str] = [
        '<div class="party-name bi-row">'
        f'<span class="bi-ar">{_esc(name_ar)}</span>'
        f'<span class="bi-en">{_esc(name_en)}</span>'
        "</div>"
    ]
    if vat_num:
        lbl_ar, lbl_en = BILINGUAL_LABELS["vat_number"]
        rows.append(
            '<div class="detail-row">'
            f'<span class="bi-ar">{_esc(lbl_ar)}: {_ltr(vat_num)}</span>'
            f'<span class="bi-en">{_esc(lbl_en)}: {_ltr(vat_num)}</span>'
            "</div>"
        )
    if cr_num:
        lbl_ar, lbl_en = BILINGUAL_LABELS["cr_number"]
        rows.append(
            '<div class="detail-row">'
            f'<span class="bi-ar">{_esc(lbl_ar)}: {_ltr(cr_num)}</span>'
            f'<span class="bi-en">{_esc(lbl_en)}: {_ltr(cr_num)}</span>'
            "</div>"
        )
    if buyer_id_type and buyer_id_val:
        rows.append(
            '<div class="detail-row">'
            f'<span class="bi-ar">{_esc(buyer_id_type)}: {_ltr(buyer_id_val)}</span>'
            f'<span class="bi-en">{_esc(buyer_id_type)}: {_ltr(buyer_id_val)}</span>'
            "</div>"
        )
    if addr_ar or addr_en:
        lbl_ar, lbl_en = BILINGUAL_LABELS["address"]
        rows.append(
            '<div class="detail-row">'
            f'<span class="bi-ar">{_esc(lbl_ar)}: {_esc(addr_ar)}</span>'
            f'<span class="bi-en">{_esc(lbl_en)}: {_esc(addr_en)}</span>'
            "</div>"
        )

    return (
        '<div class="party-card">'
        f'<div class="card-header"><span class="bi-ar">{_esc(title_ar)}</span>'
        f'<span class="bi-en">{_esc(title_en)}</span></div>'
        f'<div class="card-body">{"".join(rows)}</div>'
        "</div>"
    )


@dataclass(frozen=True)
class TaxInvoiceView:
    """Rendered, escaped fragments of a tax invoice shared by every layout (ERP-007, ERP-016)."""

    mode: str
    invoice_id: str
    title_ar: str
    title_en: str
    badge_ar: str
    badge_en: str
    currency: str
    meta_rows_html: str
    adjustment_html: str
    line_rows_html: list[str]
    qr_html: str
    totals_html: str
    notes_html: str
    seller_card: str
    buyer_card: str
    thead_cells: str
    invoice_type: str = ""  # "standard" or "simplified" in ZATCA mode (ERP-016 verifier kind)


def prepare_tax_invoice_view(invoice_data: Mapping[str, Any], mode: str, *,
                             discount_row: Decimal | None = None,
                             included_discount_row: tuple[tuple[str, str], Decimal] | None = None,
                             locale: dict[str, Any] | None = None,
                             compliance_profile: dict[str, Any] | None = None,
                             country_default: bool | None = None,
                             show_line_allocation: bool = False,
                             ) -> TaxInvoiceView:
    """Validate the invoice (fail closed) and build the escaped HTML fragments both layouts use.

    ``discount_row`` is a document discount already reconciled by the caller (ERP-016); when it
    is above zero a Discount row is printed first in the totals. ``included_discount_row`` is a
    (label pair, amount) for the reconciled invoice discount the line amounts already carry; it
    is printed as an informational row above that and is never subtracted. Nothing is derived
    from the payload here, so ERP-007's own print is unchanged without them.

    ``locale``, ``compliance_profile`` and ``country_default`` decide the secondary Hijri date
    row exactly as in ``render_tax_invoice_html`` (CMP-005).

    ``show_line_allocation`` (ERP-007's own print, ERP-030) prints each line's share of a document
    discount, ``distributed_discount_amount`` as the engine holds it, under the line discount. The
    branded invoice leaves it off: its locked layout shows the included total instead (ERP-016).
    """
    raw_dict = dict(invoice_data)
    qr_tlv: str | None = None

    if mode == "zatca_sa":
        # Lazy import preserves neutral-mode independence from country compliance modules (ADR-0026).
        from change_engine.compliance import generate_phase1_invoice

        zatca_inv = generate_phase1_invoice(raw_dict)
        qr_tlv = zatca_inv.qr_code_tlv
        invoice_id = zatca_inv.invoice_id
        issue_date = zatca_inv.issue_date
        issue_time = zatca_inv.issue_time
        invoice_type = zatca_inv.invoice_type
        tx_type = zatca_inv.transaction_type
        currency = zatca_inv.currency
        preceding_ref = zatca_inv.preceding_invoice_reference
        amendment_reason = zatca_inv.amendment_reason
        totals_dict = {
            "total_taxable_amount": zatca_inv.totals.total_taxable_amount,
            "total_vat_amount": zatca_inv.totals.total_vat_amount,
            "grand_total": zatca_inv.totals.grand_total,
        }
    else:
        validated = _validate_neutral_invoice(raw_dict)
        qr_tlv = validated.get("qr_code_tlv")
        invoice_id = str(validated["invoice_id"]).strip()
        issue_date = str(validated["issue_date"]).strip()
        issue_time = str(validated.get("issue_time") or "").strip()
        invoice_type = str(validated.get("invoice_type") or "neutral").strip().lower()
        tx_type = str(validated.get("transaction_type") or "invoice").strip().lower()
        currency = str(validated["currency"]).strip()
        preceding_ref = validated.get("preceding_invoice_reference")
        amendment_reason = validated.get("amendment_reason")
        totals_dict = dict(validated["totals"])

    title_ar, title_en = _DOC_TITLES.get((mode, tx_type), _FALLBACK_LABELS["invoice_title"])
    if mode == "zatca_sa":
        badge_key = "standard_badge" if invoice_type == "standard" else "simplified_badge"
    else:
        badge_key = "neutral_badge"
    badge_ar, badge_en = BILINGUAL_LABELS[badge_key]

    seller_map = raw_dict.get("seller") or {}
    buyer_map = raw_dict.get("buyer")
    # Companions and legacy hijri_date payloads are untrusted caches, never sources.
    resolved_locale = {} if locale is None else locale
    resolved_profile = {} if compliance_profile is None else compliance_profile
    resolved_default = (mode == "zatca_sa") if country_default is None else bool(country_default)
    show_hijri = display_enabled(resolved_locale, resolved_profile, country_default=resolved_default)
    number_system = resolved_locale.get("numberSystem", "western")
    localise_digits("", number_system)  # explicit settings errors fail closed
    # Mandatory legal Gregorian date: Western ASCII digits always; invalid input fails closed.
    issue_date = canonical_date(raw_dict["issue_date"])
    hijri_html = ""
    if show_hijri:
        # Secondary display only: the legal invoice must render without it.
        try:
            hijri = _printable_hijri(issue_date)
            ar_date = format_hijri(issue_date, language="ar", number_system=number_system)
            en_date = format_hijri(issue_date, language="en", number_system=number_system)
            hijri_html = (
                _ltr_hijri(hijri, number_system) + '<br/>'
                f'<bdi dir="rtl" lang="ar" data-review-status="{ar_date.review_status}" '
                f'data-calendar-source="{ar_date.source}">{_esc(ar_date.text)}</bdi><br/>'
                f'<bdi dir="ltr" lang="en">{_esc(en_date.text)}</bdi>'
            )
        except HijriDateError as error:
            if error.code not in ("calendar_unavailable", "calendar_range"):
                raise
            hijri_html = ""
            _log.warning("Hijri date omitted from invoice print: %s", error.code)
    notes_text = str(raw_dict.get("notes") or "").strip()

    # Metadata grid rows
    meta_entries: list[tuple[tuple[str, str], str]] = [
        (BILINGUAL_LABELS["invoice_number"], _ltr(invoice_id)),
        (BILINGUAL_LABELS["issue_date"], _ltr(issue_date)),
    ]
    if issue_time:
        meta_entries.append((BILINGUAL_LABELS["issue_time"], _ltr(issue_time)))
    if hijri_html:
        meta_entries.append((BILINGUAL_LABELS["hijri_date"], hijri_html))
    meta_entries.append((BILINGUAL_LABELS["currency"], _ltr(currency)))

    meta_rows_html = "".join(
        "<tr>"
        f'<th class="meta-label-ar">{_esc(lbl[0])}</th>'
        f'<td class="meta-value">{val_html}</td>'
        f'<th class="meta-label-en">{_esc(lbl[1])}</th>'
        "</tr>"
        for lbl, val_html in meta_entries
    )

    adjustment_html = ""
    if preceding_ref or amendment_reason:
        ref_lbl = BILINGUAL_LABELS["preceding_invoice"]
        reason_lbl = BILINGUAL_LABELS["amendment_reason"]
        adjustment_html = (
            '<div class="adjustment-box">'
            + (
                '<div class="bi-row">'
                f'<span class="bi-ar"><strong>{_esc(ref_lbl[0])}:</strong> {_ltr(preceding_ref)}</span>'
                f'<span class="bi-en"><strong>{_esc(ref_lbl[1])}:</strong> {_ltr(preceding_ref)}</span>'
                "</div>"
                if preceding_ref
                else ""
            )
            + (
                '<div class="bi-row">'
                f'<span class="bi-ar"><strong>{_esc(reason_lbl[0])}:</strong> {_esc(amendment_reason)}</span>'
                f'<span class="bi-en"><strong>{_esc(reason_lbl[1])}:</strong> {_esc(amendment_reason)}</span>'
                "</div>"
                if amendment_reason
                else ""
            )
            + "</div>"
        )

    # Line items table
    line_rows_html: list[str] = []
    for idx, line in enumerate(raw_dict.get("lines") or [], start=1):
        item_code = str(line.get("item_code") or "").strip()
        desc_en = str(line.get("description") or "").strip()
        desc_ar = str(line.get("description_ar") or "").strip()
        qty_str = _fmt_qty(line["quantity"])
        unit_price_str = _fmt_money(line["unit_price"], f"line {idx} unit_price")
        discount_dec = _to_dec(line.get("discount", "0"), f"line {idx} discount")
        discount_str = _fmt_money(discount_dec, f"line {idx} discount")
        vat_rate_raw = line.get("vat_rate", "0")
        vat_rate_str = _fmt_pct(vat_rate_raw) if vat_rate_raw not in (None, "") else "0%"
        vat_cat = str(line.get("vat_category") or "").strip().upper()
        ex_code = str(line.get("exemption_reason_code") or "").strip()
        ex_text = str(line.get("exemption_reason_text") or "").strip()

        allocation = _held_line_allocation(line, idx) if show_line_allocation else None
        allocation_html = _line_allocation_html(allocation) if allocation is not None else ""

        if line.get("line_total") not in (None, ""):
            line_amount_str = _fmt_money(line["line_total"], f"line {idx} line_total")
        elif line.get("line_net_amount") not in (None, ""):
            line_amount_str = _fmt_money(line["line_net_amount"], f"line {idx} line_net_amount")
        elif allocation is not None:
            # The fallback below knows nothing of the allocation; refuse, never guess (ERP-030).
            raise ValueError(f"line {idx}: {_LINE_ALLOCATION_FIELD} needs the engine's line "
                             "amount (line_total or line_net_amount)")
        else:
            # Display gross less discount only if engine didn't pass line_net_amount;
            # document totals below always come strictly from engine `totals` (ADR-0031).
            qty_dec = _to_dec(line["quantity"], f"line {idx} quantity")
            price_dec = _to_dec(line["unit_price"], f"line {idx} unit_price")
            line_amount_str = _fmt_money(
                (qty_dec * price_dec - discount_dec).quantize(_TWO_DECIMALS),
                f"line {idx} amount",
            )

        desc_cell = f'<div class="item-desc-en">{_esc(desc_en)}</div>'
        if desc_ar and desc_ar != desc_en:
            desc_cell = (
                f'<div class="item-desc-ar">{_esc(desc_ar)}</div>'
                f'<div class="item-desc-en">{_esc(desc_en)}</div>'
            )
        if ex_code or ex_text:
            reason_joined = " — ".join(p for p in (ex_code, ex_text) if p)
            desc_cell += f'<div class="item-exemption">{_esc(reason_joined)}</div>'

        cat_pair = _VAT_CATEGORY_LABELS.get(vat_cat)
        cat_cell = (
            f'<span class="cat-ar">{_esc(cat_pair[0])}</span>'
            f'<span class="cat-en">{_esc(cat_pair[1])}</span>'
            if cat_pair
            else _ltr(vat_cat or "-")
        )

        line_rows_html.append(
            "<tr>"
            f'<td class="num-col">{_ltr(idx)}</td>'
            f'<td class="code-col">{_ltr(item_code or "-")}</td>'
            f'<td class="desc-col">{desc_cell}</td>'
            f'<td class="num-col">{_ltr(qty_str)}</td>'
            f'<td class="num-col">{_ltr(unit_price_str)}</td>'
            f'<td class="num-col">{_ltr(discount_str)}{allocation_html}</td>'
            f'<td class="num-col">{_ltr(vat_rate_str)}</td>'
            f'<td class="cat-col">{cat_cell}</td>'
            f'<td class="num-col">{_ltr(line_amount_str)}</td>'
            "</tr>"
        )

    # QR code block (with mandatory >= 4mm white clear zone)
    qr_html = ""
    if qr_tlv:
        qr_svg = render_qr_svg(
            qr_tlv,
            size_mm=32.0,
            quiet_modules=4,
            label=f"ZATCA QR {invoice_id}",
            tlv_attribute=qr_tlv,
        )
        qr_cap_ar, qr_cap_en = BILINGUAL_LABELS["qr_caption"]
        qr_html = (
            '<div class="qr-panel">'
            '<div class="qr-clear-zone">'
            f"{qr_svg}"
            "</div>"
            '<div class="qr-caption bi-row">'
            f'<span class="bi-ar">{_esc(qr_cap_ar)}</span>'
            f'<span class="bi-en">{_esc(qr_cap_en)}</span>'
            "</div>"
            "</div>"
        )

    taxable_str = _fmt_money(totals_dict["total_taxable_amount"], "total_taxable_amount")
    vat_str = _fmt_money(totals_dict["total_vat_amount"], "total_vat_amount")
    grand_str = _fmt_money(totals_dict["grand_total"], "grand_total")

    lbl_taxable = BILINGUAL_LABELS["total_taxable_amount"]
    lbl_vat = BILINGUAL_LABELS["total_vat_amount"]
    lbl_grand = BILINGUAL_LABELS["grand_total"]

    discount_html = ""
    if discount_row is not None and discount_row > _ZERO:
        lbl_discount = BILINGUAL_LABELS["discount"]
        discount_str = _fmt_money(discount_row, "discount")
        discount_html = (
            "<tr>"
            f'<th class="tot-ar">{_esc(lbl_discount[0])}</th>'
            f'<td class="tot-val">{_ltr(f"{discount_str} {currency}")}</td>'
            f'<th class="tot-en">{_esc(lbl_discount[1])}</th>'
            "</tr>"
        )

    included_html = ""
    if included_discount_row is not None and included_discount_row[1] > _ZERO:
        (lbl_inc_ar, lbl_inc_en), included_amount = included_discount_row
        included_str = _fmt_money(included_amount, "included discount")
        included_html = (
            '<tr class="info-row">'
            f'<th class="tot-ar">{_esc(lbl_inc_ar)}</th>'
            f'<td class="tot-val">{_ltr(f"{included_str} {currency}")}</td>'
            f'<th class="tot-en">{_esc(lbl_inc_en)}</th>'
            "</tr>"
        )

    totals_html = (
        '<table class="totals-table">'
        + included_html
        + discount_html
        + "<tr>"
        f'<th class="tot-ar">{_esc(lbl_taxable[0])}</th>'
        f'<td class="tot-val">{_ltr(f"{taxable_str} {currency}")}</td>'
        f'<th class="tot-en">{_esc(lbl_taxable[1])}</th>'
        "</tr>"
        "<tr>"
        f'<th class="tot-ar">{_esc(lbl_vat[0])}</th>'
        f'<td class="tot-val">{_ltr(f"{vat_str} {currency}")}</td>'
        f'<th class="tot-en">{_esc(lbl_vat[1])}</th>'
        "</tr>"
        '<tr class="grand-row">'
        f'<th class="tot-ar">{_esc(lbl_grand[0])}</th>'
        f'<td class="tot-val">{_ltr(f"{grand_str} {currency}")}</td>'
        f'<th class="tot-en">{_esc(lbl_grand[1])}</th>'
        "</tr>"
        "</table>"
    )

    notes_html = ""
    if notes_text:
        n_ar, n_en = BILINGUAL_LABELS["notes"]
        notes_html = (
            '<div class="notes-box">'
            f'<div class="bi-row"><strong><span class="bi-ar">{_esc(n_ar)}</span>'
            f'<span class="bi-en">{_esc(n_en)}</span></strong></div>'
            f'<div class="notes-body">{_esc(notes_text)}</div>'
            "</div>"
        )

    seller_card = _render_party_card(*BILINGUAL_LABELS["seller"], seller_map)
    buyer_card = _render_party_card(*BILINGUAL_LABELS["customer"], buyer_map)

    headers = [
        BILINGUAL_LABELS["line_no"],
        BILINGUAL_LABELS["item_code"],
        BILINGUAL_LABELS["description"],
        BILINGUAL_LABELS["quantity"],
        BILINGUAL_LABELS["unit_price"],
        BILINGUAL_LABELS["discount"],
        BILINGUAL_LABELS["vat_rate"],
        BILINGUAL_LABELS["vat_category"],
        BILINGUAL_LABELS["line_amount"],
    ]
    thead_cells = "".join(
        "<th>"
        f'<div class="th-ar">{_esc(h[0])}</div>'
        + (f'<div class="th-en">{_esc(h[1])}</div>' if h[1] != h[0] else "")
        + "</th>"
        for h in headers
    )

    return TaxInvoiceView(
        mode=mode,
        invoice_id=invoice_id,
        title_ar=title_ar,
        title_en=title_en,
        badge_ar=badge_ar,
        badge_en=badge_en,
        currency=currency,
        meta_rows_html=meta_rows_html,
        adjustment_html=adjustment_html,
        line_rows_html=line_rows_html,
        qr_html=qr_html,
        totals_html=totals_html,
        notes_html=notes_html,
        seller_card=seller_card,
        buyer_card=buyer_card,
        thead_cells=thead_cells,
        invoice_type=invoice_type,
    )


def render_tax_invoice_html(
    invoice_data: Mapping[str, Any],
    *,
    mode: str = "zatca_sa",
    branding: InvoiceBranding | Mapping[str, Any] | None = None,
    locale: dict[str, Any] | None = None,
    compliance_profile: dict[str, Any] | None = None,
    country_default: bool | None = None,
) -> str:
    """Render a bilingual Arabic/English RTL print-ready HTML tax invoice.

    Args:
        invoice_data: Invoice payload matching ZATCA Phase 1 schema (or neutral schema in ``neutral`` mode).
        mode: ``"zatca_sa"`` (ZATCA Phase 1 validation + mandatory TLV QR) or ``"neutral"``.
        branding: Optional tenant branding validated against WCAG AA 4.5:1 on white and logo rules.
        locale: Resolved company.locale settings; Gregorian issue date stays mandatory.
        compliance_profile: Resolved profile; hijriDisplay.enabled takes precedence.
        country_default: Override whether ``zatca_sa`` shows Hijri when no settings are given.
    """
    if mode not in ("zatca_sa", "neutral"):
        raise ValueError(f"Unsupported print format mode '{mode}'; expected 'zatca_sa' or 'neutral'")
    if mode == "neutral" and isinstance(invoice_data, Mapping):
        seller = invoice_data.get("seller")
        if _is_uae_seller(seller):
            # Q-553: a UAE supplier never prints here (fail closed).
            raise UaeTaxInvoiceModeUnavailable()
        if (_country(invoice_data.get("currency")) == _UAE_CURRENCY
                and not any(_country_key(v) for v in _seller_countries(seller))):
            # A supplier known to be outside the UAE that bills in AED keeps this print, as
            # before CMP-046 (PR 759 round 1, M4); with no supplier country it may be a UAE one,
            # so an AED invoice is refused (M3).
            raise UaeTaxInvoiceModeUnavailable("an AED invoice without the supplier's country "
                                               "cannot print in neutral mode")

    resolved_branding = resolve_invoice_branding(branding)
    discount_row = included_row = None
    if _carries_document_discount(invoice_data):
        # Only a discounted (or unreadable) invoice is checked; one without a discount prints as
        # before.
        invoice_data, discount_row, included_row = _check_document_discount(invoice_data, mode)
    view = prepare_tax_invoice_view(invoice_data, mode, discount_row=discount_row,
                                    included_discount_row=included_row, locale=locale,
                                    compliance_profile=compliance_profile,
                                    country_default=country_default,
                                    show_line_allocation=True)
    mode = view.mode
    invoice_id = view.invoice_id
    title_ar = view.title_ar
    title_en = view.title_en
    badge_ar = view.badge_ar
    badge_en = view.badge_en
    currency = view.currency
    meta_rows_html = view.meta_rows_html
    adjustment_html = view.adjustment_html
    line_rows_html = view.line_rows_html
    qr_html = view.qr_html
    totals_html = view.totals_html
    notes_html = view.notes_html
    seller_card = view.seller_card
    buyer_card = view.buyer_card
    thead_cells = view.thead_cells
    # Branding header elements (never displace mandatory legal layout or QR clear zone)
    logo_html = ""
    if resolved_branding.logo_data_uri:
        mono_cls = " logo-mono" if resolved_branding.mono_logo else ""
        logo_html = (
            f'<div class="brand-logo-wrap">'
            f'<img class="brand-logo{mono_cls}" src="{_esc(resolved_branding.logo_data_uri)}" '
            f'alt="Tenant Logo"/>'
            f"</div>"
        )

    tenant_banner = ""
    if resolved_branding.display_name_ar or resolved_branding.display_name_en:
        dn_ar = resolved_branding.display_name_ar or resolved_branding.display_name_en or ""
        dn_en = resolved_branding.display_name_en or resolved_branding.display_name_ar or ""
        tenant_banner = (
            '<div class="brand-name bi-row">'
            f'<span class="bi-ar">{_esc(dn_ar)}</span>'
            f'<span class="bi-en">{_esc(dn_en)}</span>'
            "</div>"
        )

    footer_powered = (
        ""
        if resolved_branding.remove_powered_by
        else (
            '<span class="powered-by">'
            f'مدعوم من {_ltr("Seshna")} &nbsp;|&nbsp; Powered by {_ltr("Seshna")}'
            "</span>"
        )
    )

    primary_hex = resolved_branding.primary_color
    tokens = document_tokens()  # fails closed (DocumentTokenError) when unreadable; no fallback
    return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{_esc(title_ar)} / {_esc(title_en)} — {_esc(invoice_id)}</title>
<style>
  :root {{
    --doc-surface: {tokens.surface};
    --doc-panel: {tokens.background};
    --doc-text: {tokens.text};
    --doc-border: {tokens.text};
    --brand-primary: {primary_hex};
    --font-doc: {tokens.font_stack};
    --font-heading: {tokens.heading_font_stack};
  }}
  @page {{
    size: A4 portrait;
    margin: 14mm 14mm 16mm 14mm;
  }}
  * {{
    box-sizing: border-box;
  }}
  html, body {{
    margin: 0;
    padding: 0;
    background: var(--doc-surface);
    color: var(--doc-text);
    font-family: var(--font-doc);
    font-size: 9.5pt;
    line-height: 1.45;
    direction: rtl;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}
  bdi {{
    unicode-bidi: isolate;
    direction: ltr;
  }}
  bdi[dir="rtl"] {{
    direction: rtl;
  }}
  .invoice-page {{
    width: 100%;
    max-width: 182mm;
    margin: 0 auto;
    background: var(--doc-surface);
  }}
  .top-header {{
    display: table;
    width: 100%;
    border-bottom: 2px solid var(--brand-primary);
    padding-bottom: 4mm;
    margin-bottom: 4.5mm;
  }}
  .header-start, .header-end {{
    display: table-cell;
    vertical-align: middle;
  }}
  .header-start {{
    width: 55%;
    text-align: right;
    padding-left: 5mm;
  }}
  .header-end {{
    width: 45%;
    text-align: left;
    direction: ltr;
  }}
  .brand-logo-wrap {{
    margin-bottom: 2mm;
  }}
  .brand-logo {{
    min-height: 8mm;
    max-height: 14mm;
    max-width: 60mm;
    width: auto;
    height: auto;
    display: inline-block;
  }}
  .brand-logo.logo-mono {{
    filter: grayscale(100%) contrast(120%);
  }}
  .brand-name {{
    font-size: 11pt;
    font-weight: 700;
    color: var(--brand-primary);
    margin-bottom: 1.5mm;
  }}
  .doc-title-row {{
    display: table;
    width: 100%;
    margin-bottom: 1mm;
  }}
  .doc-title-ar, .doc-title-en {{
    font-family: var(--font-heading);
    display: table-cell;
    width: 50%;
    font-size: 14pt;
    font-weight: 700;
    color: var(--brand-primary);
  }}
  .doc-title-ar {{
    text-align: right;
  }}
  .doc-title-en {{
    text-align: left;
    direction: ltr;
  }}
  .doc-badge-row {{
    display: table;
    width: 100%;
    font-size: 9pt;
    font-weight: 600;
    color: var(--doc-text);
    opacity: 0.82;
  }}
  .doc-badge-row .bi-ar {{
    display: table-cell;
    text-align: right;
  }}
  .doc-badge-row .bi-en {{
    display: table-cell;
    text-align: left;
    direction: ltr;
  }}
  .bi-row {{
    display: table;
    width: 100%;
  }}
  .bi-ar, .bi-en {{
    display: table-cell;
    width: 50%;
    font-size: 9.5pt;
    font-weight: 600;
    vertical-align: top;
  }}
  .bi-ar {{
    text-align: right;
    padding-left: 2mm;
  }}
  .bi-en {{
    text-align: left;
    direction: ltr;
    padding-right: 2mm;
  }}
  .party-name .bi-ar, .party-name .bi-en {{
    font-size: 10pt;
    font-weight: 700;
    color: var(--doc-text);
    margin-bottom: 1.5mm;
  }}
  .detail-row {{
    display: table;
    width: 100%;
    margin-top: 1mm;
    font-size: 9pt;
    font-weight: 400;
    color: var(--doc-text);
    opacity: 0.9;
  }}
  .detail-row .bi-ar, .detail-row .bi-en {{
    font-size: 9pt;
    font-weight: 400;
  }}
  .meta-table {{
    width: 100%;
    border-collapse: collapse;
    margin-bottom: 4.5mm;
    border: 0.5pt solid var(--doc-border);
  }}
  .meta-table th, .meta-table td {{
    padding: 1.8mm 2.5mm;
    border-bottom: 0.5pt solid var(--doc-border);
    font-size: 9.2pt;
  }}
  .meta-label-ar {{
    width: 30%;
    text-align: right;
    font-weight: 600;
    background: var(--doc-panel);
    color: var(--brand-primary);
  }}
  .meta-value {{
    width: 40%;
    text-align: center;
    font-weight: 600;
    color: var(--doc-text);
  }}
  .meta-label-en {{
    width: 30%;
    text-align: left;
    direction: ltr;
    font-weight: 600;
    background: var(--doc-panel);
    color: var(--brand-primary);
  }}
  .parties-grid {{
    display: table;
    width: 100%;
    table-layout: fixed;
    border-spacing: 3mm 0;
    margin: 0 -3mm 4.5mm -3mm;
  }}
  .party-col {{
    display: table-cell;
    width: 50%;
    vertical-align: top;
  }}
  .party-card {{
    border: 0.5pt solid var(--doc-border);
    border-radius: 1.5mm;
    background: var(--doc-surface);
    break-inside: avoid;
  }}
  .card-header {{
    display: table;
    width: 100%;
    background: var(--doc-panel);
    border-bottom: 1.5px solid var(--brand-primary);
    padding: 2mm 2.5mm;
    color: var(--brand-primary);
  }}
  .card-body {{
    padding: 2.5mm;
  }}
  .muted {{
    color: var(--doc-text);
    opacity: 0.62;
  }}
  .adjustment-box {{
    border: 1px solid var(--brand-primary);
    background: var(--doc-panel);
    padding: 2.5mm 3mm;
    margin-bottom: 4.5mm;
    break-inside: avoid;
  }}
  .lines-table {{
    width: 100%;
    border-collapse: collapse;
    margin-bottom: 5mm;
  }}
  .lines-table th {{
    background: var(--doc-panel);
    color: var(--brand-primary);
    border-top: 1.5px solid var(--brand-primary);
    border-bottom: 1.5px solid var(--brand-primary);
    border-left: 0.5pt solid var(--doc-border);
    border-right: 0.5pt solid var(--doc-border);
    padding: 2mm 1.5mm;
    text-align: center;
    font-size: 8.8pt;
    font-weight: 700;
  }}
  .th-ar, .th-en {{
    font-size: 8.8pt;
    font-weight: 700;
  }}
  .th-en {{
    direction: ltr;
  }}
  .lines-table td {{
    border: 0.5pt solid var(--doc-border);
    padding: 2mm 1.5mm;
    vertical-align: top;
    font-size: 9pt;
  }}
  .num-col {{
    text-align: center;
    white-space: nowrap;
    font-family: var(--font-heading);
    font-variant-numeric: tabular-nums;
  }}
  .code-col {{
    text-align: center;
    white-space: nowrap;
    font-weight: 600;
  }}
  .desc-col {{
    text-align: right;
  }}
  .item-desc-ar {{
    font-weight: 600;
    color: var(--doc-text);
  }}
  .item-desc-en {{
    direction: ltr;
    text-align: left;
    font-weight: 500;
    color: var(--doc-text);
    opacity: 0.9;
  }}
  .item-exemption {{
    font-size: 8.2pt;
    color: var(--doc-text);
    opacity: 0.73;
    margin-top: 0.8mm;
  }}
  .cat-col {{
    text-align: center;
    font-size: 8.5pt;
  }}
  .cat-ar, .cat-en {{
    display: block;
  }}
  .cat-en {{
    direction: ltr;
  }}
  .line-alloc {{
    white-space: normal;
    font-size: 8.2pt;
    color: var(--doc-text);
    opacity: 0.73;
    margin-top: 0.8mm;
  }}
  .line-alloc-ar, .line-alloc-en {{
    display: block;
  }}
  .line-alloc-en {{
    direction: ltr;
  }}
  .summary-section {{
    display: table;
    width: 100%;
    margin-top: 3mm;
    break-inside: avoid;
  }}
  .summary-totals-cell {{
    display: table-cell;
    width: 58%;
    vertical-align: top;
    padding-left: 4mm;
  }}
  .summary-qr-cell {{
    display: table-cell;
    width: 42%;
    vertical-align: top;
    text-align: center;
  }}
  .totals-table {{
    width: 100%;
    border-collapse: collapse;
    border: 0.5pt solid var(--doc-border);
  }}
  .totals-table th, .totals-table td {{
    padding: 2.2mm 2.5mm;
    border-bottom: 0.5pt solid var(--doc-border);
    font-size: 9.5pt;
  }}
  .tot-ar {{
    text-align: right;
    font-weight: 600;
    width: 34%;
  }}
  .tot-val {{
    text-align: center;
    font-weight: 700;
    width: 32%;
    white-space: nowrap;
  }}
  .tot-en {{
    text-align: left;
    direction: ltr;
    font-weight: 600;
    width: 34%;
  }}
  .grand-row th, .grand-row td {{
    background: var(--doc-panel);
    border-top: 1.5px solid var(--brand-primary);
    border-bottom: 1.5px solid var(--brand-primary);
    color: var(--brand-primary);
    font-size: 10.5pt;
    font-weight: 700;
  }}
  .qr-panel {{
    display: block;
    width: 100%;
    text-align: center;
    break-inside: avoid;
  }}
  .qr-clear-zone {{
    display: inline-block;
    background: var(--doc-surface);
    padding: 4.5mm;
    border: 0.5pt solid var(--doc-border);
    margin: 0;
  }}
  .qr-clear-zone svg {{
    display: block;
  }}
  .qr-caption {{
    max-width: 72mm;
    margin: 1.5mm auto 0 auto;
    font-size: 8.5pt;
    color: var(--doc-text);
    opacity: 0.82;
  }}
  .notes-box {{
    margin-top: 4mm;
    padding: 2.5mm 3mm;
    border: 0.5pt solid var(--doc-border);
    background: var(--doc-surface);
  }}
  .notes-body {{
    margin-top: 1mm;
    font-size: 9pt;
    color: var(--doc-text);
    opacity: 0.82;
  }}
  .doc-footer {{
    margin-top: 6mm;
    padding-top: 2.5mm;
    border-top: 0.5pt solid var(--doc-border);
    display: table;
    width: 100%;
    font-size: 8.5pt;
    color: var(--doc-text);
    opacity: 0.73;
  }}
  .footer-ref {{
    display: table-cell;
    text-align: right;
  }}
  .footer-brand {{
    display: table-cell;
    text-align: left;
    direction: ltr;
  }}
</style>
</head>
<body dir="rtl">
  <div class="invoice-page" data-print-mode="{_esc(mode)}">
    <div class="top-header">
      <div class="header-start">
        {logo_html}
        {tenant_banner}
        <div class="doc-title-row">
          <span class="doc-title-ar">{_esc(title_ar)}</span>
          <span class="doc-title-en">{_esc(title_en)}</span>
        </div>
        <div class="doc-badge-row">
          <span class="bi-ar">{_esc(badge_ar)}</span>
          <span class="bi-en">{_esc(badge_en)}</span>
        </div>
      </div>
      <div class="header-end">
        <table class="meta-table">
          {meta_rows_html}
        </table>
      </div>
    </div>

    <div class="parties-grid">
      <div class="party-col">{seller_card}</div>
      <div class="party-col">{buyer_card}</div>
    </div>

    {adjustment_html}

    <table class="lines-table">
      <thead>
        <tr>{thead_cells}</tr>
      </thead>
      <tbody>
        {"".join(line_rows_html)}
      </tbody>
    </table>

    <div class="summary-section">
      <div class="summary-totals-cell">
        {totals_html}
        {notes_html}
      </div>
      <div class="summary-qr-cell">
        {qr_html}
      </div>
    </div>

    <div class="doc-footer">
      <span class="footer-ref">{_ltr(invoice_id)}</span>
      <span class="footer-brand">{footer_powered}</span>
    </div>
  </div>
</body>
</html>"""


def render_tax_invoice_pdf(
    invoice_data: Mapping[str, Any],
    *,
    mode: str = "zatca_sa",
    branding: InvoiceBranding | Mapping[str, Any] | None = None,
    backend: str = "auto",
    locale: dict[str, Any] | None = None,
    compliance_profile: dict[str, Any] | None = None,
) -> bytes:
    """Render the bilingual tax invoice directly to PDF bytes using WeasyPrint or wkhtmltopdf."""
    if backend not in ("auto", "weasyprint", "wkhtmltopdf"):
        raise ValueError(f"Unsupported PDF backend '{backend}'")

    html_str = render_tax_invoice_html(invoice_data, mode=mode, branding=branding,
                                      locale=locale, compliance_profile=compliance_profile)

    if backend in ("auto", "weasyprint"):
        try:
            import weasyprint  # type: ignore[import-not-found]

            pdf_bytes = weasyprint.HTML(string=html_str).write_pdf()
            if not pdf_bytes or not pdf_bytes.startswith(b"%PDF-"):
                raise RuntimeError("WeasyPrint produced empty or invalid PDF output")
            return pdf_bytes
        except ImportError:
            if backend == "weasyprint":
                raise RuntimeError("WeasyPrint is not installed in this Python environment")

    if backend in ("auto", "wkhtmltopdf"):
        try:
            from frappe.utils.pdf import get_pdf  # type: ignore[import-not-found]

            pdf_bytes = get_pdf(html_str)
            if not pdf_bytes or not pdf_bytes.startswith(b"%PDF-"):
                raise RuntimeError("wkhtmltopdf produced empty or invalid PDF output")
            return pdf_bytes
        except (ImportError, AttributeError):
            try:
                import pdfkit  # type: ignore[import-not-found]

                pdf_bytes = pdfkit.from_string(
                    html_str,
                    False,
                    options={"encoding": "UTF-8", "quiet": "", "page-size": "A4"},
                )
                if not pdf_bytes or not pdf_bytes.startswith(b"%PDF-"):
                    raise RuntimeError("wkhtmltopdf/pdfkit produced empty or invalid PDF output")
                return pdf_bytes
            except ImportError:
                if backend == "wkhtmltopdf":
                    raise RuntimeError("frappe.utils.pdf / wkhtmltopdf is not available")

    raise RuntimeError(
        "No PDF rendering backend available (install weasyprint or run inside the Frappe bench)"
    )


def _get_attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _format_issue_date(val: Any) -> str:
    """Require a canonical date; timestamp truncation can silently change the day."""
    return canonical_date(val)


def _format_issue_time(val: Any) -> str:
    if val is None or val == "":
        return ""
    if isinstance(val, time):
        return val.strftime("%H:%M:%S")
    if isinstance(val, timedelta):
        total_sec = int(val.total_seconds()) % 86400
        hh = total_sec // 3600
        mm = (total_sec % 3600) // 60
        ss = total_sec % 60
        return f"{hh:02d}:{mm:02d}:{ss:02d}"
    text = str(val).strip()
    if "." in text:
        text = text.split(".", 1)[0]
    parts = text.split(":")
    if len(parts) == 2 and all(p.isdigit() for p in parts):
        return f"{int(parts[0]):02d}:{int(parts[1]):02d}:00"
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f"{int(parts[0]):02d}:{int(parts[1]):02d}:{int(parts[2]):02d}"
    return text


def _country_to_iso(country_val: Any) -> str:
    text = str(country_val or "").strip()
    if not text:
        return ""
    if len(text) == 2 and text.isalpha():
        return text.upper()
    return _COUNTRY_CODES.get(text.lower(), text)


def _resolve_frappe_module(frappe_module: Any) -> Any:
    if frappe_module is not None:
        return frappe_module
    try:
        import frappe  # type: ignore[import-not-found]

        if getattr(frappe, "db", None) is not None:
            return frappe
    except ImportError:
        pass
    return None


_NOT_AVAILABLE = "invoice_not_available"


def _reading_user(fm: Any) -> str:
    """The engine session's user; no user or Guest is refused (a share key or a job without one)."""
    user = getattr(getattr(fm, "session", None), "user", None)
    if not isinstance(user, str) or user in ("", "Guest"):
        raise InvoiceReadRefused(_NOT_AVAILABLE, "no signed-in user")
    return user


def _filled(value: Any) -> bool:
    return value not in (None, "", [], ())


def _hidden_fieldnames(fields: Any, levels: Any) -> frozenset[str]:
    return frozenset(df.fieldname for df in fields if df.permlevel and df.permlevel not in levels)


class _ReadableRecord:
    """A record as the user may read it, without changing it: reading a field that the user's
    field-level rights hide and that holds a value is refused (0 and False are values; only None,
    an empty text or an empty list are blank); a child row follows its parent's levels. Fields that are never read never matter."""

    def __init__(self, record: Any, hidden: frozenset[str],
                 tables: Mapping[str, frozenset[str]]) -> None:
        self._record, self._hidden, self._tables = record, hidden, tables

    def __getattr__(self, name: str) -> Any:
        value = _get_attr_or_key(self._record, name, _ABSENT)
        if value is _ABSENT:
            raise AttributeError(name)
        if name in self._hidden and _filled(value):
            raise InvoiceReadRefused("invoice_field_not_readable",
                                     "a field of this invoice is hidden from you")
        if name in self._tables and isinstance(value, (list, tuple)):
            return [_ReadableRecord(row, self._tables[name], {}) for row in value]
        return value

    def get(self, name: str, default: Any = None) -> Any:
        try:
            return getattr(self, name)
        except AttributeError:
            return default


_ABSENT = object()


def _as_readable(fm: Any, doctype: str, doc: Any, user: str) -> Any:
    """``doc`` itself when the user's field levels hide nothing in it, else a ``_ReadableRecord``.

    The engine's own rule (``Document.apply_fieldlevel_read_permissions``): Administrator sees
    every field, and a row of a child table follows its parent's levels.
    """
    if user == "Administrator":
        return doc
    meta = fm.get_meta(doctype)
    tables = {t.fieldname: fm.get_meta(t.options).fields for t in meta.get_table_fields()}
    if not any(df.permlevel for df in meta.fields) and not any(
            df.permlevel for fields in tables.values() for df in fields):
        return doc
    levels = doc.get_permlevel_access("read")
    hidden_rows = {name: _hidden_fieldnames(fields, levels) for name, fields in tables.items()}
    return _ReadableRecord(doc, _hidden_fieldnames(meta.fields, levels),
                           {name: rows for name, rows in hidden_rows.items() if rows})


def _transient(fm: Any, exc: BaseException) -> bool:
    """A lost or busy database or a time limit: raised again so the caller retries, never a final
    refusal (ERP-025 slice 8b, review M2). Any other engine error stays a refusal."""
    db = getattr(fm, "db", None)
    kinds = [getattr(db, "OperationalError", None), getattr(db, "InternalError", None),
             getattr(fm, "QueryTimeoutError", None), getattr(fm, "QueryDeadlockError", None)]
    with contextlib.suppress(ImportError):
        from pymysql.err import InterfaceError
        kinds.append(InterfaceError)
    with contextlib.suppress(ImportError):
        from rq.timeouts import JobTimeoutException
        kinds.append(JobTimeoutException)
    return isinstance(exc, tuple(k for k in kinds if isinstance(k, type)))


def _messages(fm: Any) -> Any:
    log = getattr(getattr(fm, "local", None), "message_log", None)
    return log if isinstance(log, list) else None


def _readable(fm: Any, user: str, doctype: str, doc: Any) -> Any:
    """``doc`` as the user may read it, or a refusal; messages the lookup queued are dropped."""
    log = _messages(fm)
    queued = len(log) if log is not None else 0
    try:
        try:
            allowed = doc is not None and fm.has_permission(doctype, "read", doc=doc, throw=False)
        except Exception as exc:  # an engine error is a refusal, never a pass
            if _transient(fm, exc):
                raise
            allowed = False
        if not allowed:
            raise InvoiceReadRefused(_NOT_AVAILABLE, "a record of this invoice is not available")
        try:
            return _as_readable(fm, doctype, doc, user)
        except Exception as exc:
            if _transient(fm, exc):
                raise
            raise InvoiceReadRefused("invoice_field_not_readable",
                                     "a field of this invoice is hidden from you") from None
    except InvoiceReadRefused:
        if log is not None:  # a "not found" message would tell missing from not allowed
            del log[queued:]
        raise


def _load_doc_safe(fm: Any, user: str, doctype: str, name: Any) -> Any:
    """A record the invoice links to, read only with the signed-in user's rights.

    A blank link gives None, as before. A link to a record that is missing or that the user may not
    read is refused, never left out: a missing seller or buyer fact would change what the invoice
    says (a buyer without a tax number or address prints as a simplified invoice).
    """
    if not name:
        return None
    log = _messages(fm)
    queued = len(log) if log is not None else 0
    try:
        doc = fm.get_doc(doctype, name)
    except Exception as exc:
        if _transient(fm, exc):
            raise
        doc = None
        if log is not None:
            del log[queued:]
    return _readable(fm, user, doctype, doc)


def _readable_invoice(doc: Any, fm: Any) -> Any:
    """The invoice as the signed-in user may read it (on the engine), else ``doc`` unchanged.

    The print view lets print-only, portal and share-key readers through, and an emailed
    attachment skips its check, so the invoice is checked here too.
    """
    if fm is None or isinstance(doc, _ReadableRecord):
        return doc
    return _readable(fm, _reading_user(fm), "Sales Invoice", doc)


def _extract_address_dict(addr_doc: Any, default_country: str = "") -> dict[str, Any]:
    if addr_doc is None:
        return {}
    country_raw = _get_attr_or_key(addr_doc, "country") or default_country
    return {
        "street": str(_get_attr_or_key(addr_doc, "address_line1") or "").strip(),
        "building_no": str(
            _get_attr_or_key(addr_doc, "custom_building_no")
            or _get_attr_or_key(addr_doc, "building_no")
            or _get_attr_or_key(addr_doc, "address_line2")
            or ""
        ).strip(),
        "postal_code": str(_get_attr_or_key(addr_doc, "pincode") or "").strip(),
        "city": str(_get_attr_or_key(addr_doc, "city") or "").strip(),
        "district": str(
            _get_attr_or_key(addr_doc, "custom_district")
            or _get_attr_or_key(addr_doc, "county")
            or _get_attr_or_key(addr_doc, "state")
            or _get_attr_or_key(addr_doc, "address_line2")
            or ""
        ).strip(),
        "country_code": _country_to_iso(country_raw),
    }


def _doc_num_to_dec(val: Any, field_name: str) -> Decimal:
    """Convert a Frappe ORM numeric field (float, int, Decimal, or str) cleanly without binary float drift."""
    if isinstance(val, float):
        if not Decimal(str(val)).is_finite():
            raise ValueError(f"{field_name} must be finite")
        return Decimal(str(val))
    return _to_dec(val, field_name)


def _optional_engine_amount(source: Any, name: str, negate_return: bool) -> Decimal | None:
    """An engine amount that is absent (None) or zero on most documents, as a magnitude."""
    raw = _get_attr_or_key(source, name)
    if raw in (None, ""):
        return None
    value = _doc_num_to_dec(raw, name)
    return abs(value) if negate_return and value < _ZERO else value


def _extract_doc_tax_rate(doc: Any) -> Decimal | None:
    taxes = _get_attr_or_key(doc, "taxes") or []
    for row in taxes:
        rate = _get_attr_or_key(row, "rate")
        if rate not in (None, ""):
            dec = _doc_num_to_dec(rate, "tax rate")
            if dec > Decimal("1"):
                return (dec / Decimal("100")).normalize()
            return dec.normalize()
    return None


def _line_vat_rate_and_source(item: Any, doc_default_rate: Decimal | None) -> tuple[Decimal, bool]:
    """The line's rate, and True when it came from the line itself (its own rate or item tax)."""
    explicit = _get_attr_or_key(item, "vat_rate")
    if explicit not in (None, ""):
        dec = _doc_num_to_dec(explicit, "item vat_rate")
        return ((dec / Decimal("100")).normalize() if dec > Decimal("1") else dec), True
    item_tax_rate_raw = _get_attr_or_key(item, "item_tax_rate")
    if isinstance(item_tax_rate_raw, str) and item_tax_rate_raw.strip():
        try:
            parsed = json.loads(item_tax_rate_raw)
            if isinstance(parsed, dict) and parsed:
                first_rate = next(iter(parsed.values()))
                dec = _doc_num_to_dec(first_rate, "item_tax_rate")
                return ((dec / Decimal("100")).normalize() if dec > Decimal("1") else dec), True
        except Exception:
            pass
    elif isinstance(item_tax_rate_raw, Mapping) and item_tax_rate_raw:
        first_rate = next(iter(item_tax_rate_raw.values()))
        dec = _doc_num_to_dec(first_rate, "item_tax_rate")
        return ((dec / Decimal("100")).normalize() if dec > Decimal("1") else dec), True
    if doc_default_rate is not None:
        return doc_default_rate, False
    return _ZERO, False


def invoice_parties(
    doc: Any,
    fm: Any,
    *,
    company_doc: Any = None,
    company_address_doc: Any = None,
    customer_doc: Any = None,
    customer_address_doc: Any = None,
    primary_address: bool = True,
    seller_tax_id_from_record: bool = False,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The seller and the buyer of ``doc`` as the print shows them, read from the records it links to.

    On the engine every record is read with the signed-in user's rights (ERP-025 slice 8); cards given
    as arguments are the caller's (only tests pass them). The UAE posting check copies the same
    parties (CMP-046, ADR-0142 point 8, ``uae_party_facts``) with ``primary_address=False``: without a
    ``customer_address`` on the invoice the customer's primary address is then neither read nor
    returned, so the copy never holds an address the invoice does not name (party facts review, Low 2).
    It also passes ``seller_tax_id_from_record=True``: the seller's TRN is then the Company record's
    ``tax_id`` only, never the invoice's own ``company_tax_id`` (the High of the PR 1182 review). Every other caller
    (the Saudi and neutral prints) keeps the invoice's own field first, as before.
    """
    user = _reading_user(fm) if fm is not None else ""

    company_name = _get_attr_or_key(doc, "company")
    if company_doc is None and company_name and fm is not None:
        company_doc = _load_doc_safe(fm, user, "Company", company_name)

    comp_addr_name = _get_attr_or_key(doc, "company_address")
    if company_address_doc is None and comp_addr_name and fm is not None:
        company_address_doc = _load_doc_safe(fm, user, "Address", comp_addr_name)

    customer_id = _get_attr_or_key(doc, "customer")
    if customer_doc is None and customer_id and fm is not None:
        customer_doc = _load_doc_safe(fm, user, "Customer", customer_id)

    cust_addr_name = _get_attr_or_key(doc, "customer_address") or (
        _get_attr_or_key(customer_doc, "customer_primary_address") if primary_address else None
    )
    if customer_address_doc is None and cust_addr_name and fm is not None:
        customer_address_doc = _load_doc_safe(fm, user, "Address", cust_addr_name)

    seller_country = _country_to_iso(_get_attr_or_key(company_doc, "country"))
    seller_vat = str(
        (None if seller_tax_id_from_record else _get_attr_or_key(doc, "company_tax_id"))
        or _get_attr_or_key(company_doc, "tax_id")
        or ""
    ).strip()
    seller_name = str(
        _get_attr_or_key(company_doc, "company_name") or company_name or ""
    ).strip()
    seller_name_ar = _get_attr_or_key(company_doc, "custom_company_name_ar") or _get_attr_or_key(
        company_doc, "company_name_in_arabic"
    )
    seller_cr = _get_attr_or_key(company_doc, "custom_cr_number") or _get_attr_or_key(
        company_doc, "cr_no"
    )

    seller_dict: dict[str, Any] = {
        "name": seller_name,
        "vat_number": seller_vat or None,
        "name_ar": seller_name_ar,
        "cr_number": seller_cr,
    }
    # The Company record's country, also when the invoice has no company address: the branded
    # neutral mode refuses a UAE supplier (ERP-037, the ERP-016 re-review), and so does ERP-007's
    # neutral print (CMP-046). It is never printed.
    if seller_country:
        seller_dict["country_code"] = seller_country
    seller_addr = _extract_address_dict(company_address_doc, default_country=seller_country)
    if seller_addr:
        seller_dict["address"] = seller_addr

    buyer_name = str(
        _get_attr_or_key(doc, "customer_name")
        or _get_attr_or_key(customer_doc, "customer_name")
        or customer_id
        or ""
    ).strip()
    buyer_name_ar = _get_attr_or_key(customer_doc, "custom_customer_name_ar") or _get_attr_or_key(
        customer_doc, "customer_name_in_arabic"
    )
    buyer_vat = str(
        _get_attr_or_key(doc, "tax_id") or _get_attr_or_key(customer_doc, "tax_id") or ""
    ).strip()
    buyer_addr = _extract_address_dict(customer_address_doc)
    buyer_dict: dict[str, Any] | None = None
    if buyer_name or buyer_vat or buyer_addr:
        buyer_dict = {
            "name": buyer_name,
            "name_ar": buyer_name_ar,
            "vat_number": buyer_vat or None,
        }
        if buyer_addr:
            buyer_dict["address"] = buyer_addr
    return seller_dict, buyer_dict


def sales_invoice_to_zatca_dict(
    doc: Any,
    *,
    frappe_module: Any = None,
    company_doc: Any = None,
    company_address_doc: Any = None,
    customer_doc: Any = None,
    customer_address_doc: Any = None,
    timezone: str | None = None,
    mode: str = "auto",
) -> tuple[dict[str, Any], str]:
    """Convert an ERPNext Sales Invoice doc into an invoice dictionary and resolved print mode.

    Never recomputes document totals; reads ``net_total``, ``total_taxes_and_charges``, and
    ``grand_total`` directly from the engine document (ADR-0031).
    """
    if mode not in ("auto", "zatca_sa", "neutral"):
        raise ValueError(f"Unsupported mode '{mode}'; expected 'auto', 'zatca_sa', or 'neutral'")

    fm = _resolve_frappe_module(frappe_module)

    # ERP-025 slice 8: on the engine every record is read with the signed-in user's rights.
    # Cards given as arguments are the caller's; only tests pass them.
    doc = _readable_invoice(doc, fm)
    seller_dict, buyer_dict = invoice_parties(
        doc, fm, company_doc=company_doc, company_address_doc=company_address_doc,
        customer_doc=customer_doc, customer_address_doc=customer_address_doc)
    seller_country = seller_dict.get("country_code", "")
    seller_vat = seller_dict["vat_number"] or ""
    buyer_vat = (buyer_dict or {}).get("vat_number") or ""
    buyer_addr = (buyer_dict or {}).get("address") or {}

    resolved_tz = (timezone or _get_attr_or_key(doc, "timezone") or "").strip()
    if not resolved_tz and fm is not None:
        try:
            resolved_tz = str(fm.db.get_single_value("System Settings", "time_zone") or "").strip()
        except Exception:
            resolved_tz = ""

    is_return = bool(_get_attr_or_key(doc, "is_return", 0))
    is_debit_note = bool(_get_attr_or_key(doc, "is_debit_note", 0))
    is_pos = bool(_get_attr_or_key(doc, "is_pos", 0))
    currency = str(_get_attr_or_key(doc, "currency") or "").strip()

    if mode == "auto":
        is_ksa_company = seller_country == "SA"
        # A company recorded in the UAE is never Saudi, whatever its currency and tax number say.
        is_ksa_sar = (seller_country != "AE" and currency == "SAR"
                      and bool(_KSA_VAT_RE.fullmatch(seller_vat)))
        resolved_mode = "zatca_sa" if (is_ksa_company or is_ksa_sar) else "neutral"
    else:
        resolved_mode = mode

    explicit_inv_type = str(_get_attr_or_key(doc, "custom_zatca_invoice_type") or "").strip().lower()
    if explicit_inv_type in ("standard", "simplified"):
        invoice_type = explicit_inv_type
    elif is_pos or (not buyer_vat and not buyer_addr):
        invoice_type = "simplified"
    else:
        invoice_type = "standard"

    if is_return:
        transaction_type = "credit_note"
    elif is_debit_note:
        transaction_type = "debit_note"
    elif resolved_mode == "zatca_sa":
        transaction_type = "simplified_tax_invoice" if invoice_type == "simplified" else "tax_invoice"
    else:
        transaction_type = "invoice"

    def _fmt_engine_total(val: Decimal) -> str:
        q = val.quantize(_TWO_DECIMALS)
        return f"{q:.2f}" if val == q else format(val, "f")

    net_total = _doc_num_to_dec(_get_attr_or_key(doc, "net_total", 0), "net_total")
    tax_total = _doc_num_to_dec(_get_attr_or_key(doc, "total_taxes_and_charges", 0), "total_taxes_and_charges")
    grand_total = _doc_num_to_dec(_get_attr_or_key(doc, "grand_total", 0), "grand_total")

    # ERPNext return Sales Invoices store negative quantities and negative totals,
    # whereas ZATCA Phase 1 models (CMP-003) represent credit notes with positive magnitudes.
    negate_return = (is_return or is_debit_note) and grand_total < _ZERO and net_total <= _ZERO and tax_total <= _ZERO
    if negate_return:
        net_total = abs(net_total)
        tax_total = abs(tax_total)
        grand_total = abs(grand_total)

    doc_default_rate = _extract_doc_tax_rate(doc)
    lines: list[dict[str, Any]] = []
    for item in _get_attr_or_key(doc, "items") or []:
        qty_dec = _doc_num_to_dec(_get_attr_or_key(item, "qty", 0), "item qty")
        if negate_return and qty_dec < _ZERO:
            qty_dec = abs(qty_dec)
        rate_dec = _doc_num_to_dec(_get_attr_or_key(item, "rate", 0), "item rate")
        vat_rate, rate_from_line = _line_vat_rate_and_source(item, doc_default_rate)
        ex_code = _get_attr_or_key(item, "custom_exemption_reason_code") or _get_attr_or_key(
            item, "exemption_reason_code"
        )
        ex_text = _get_attr_or_key(item, "custom_exemption_reason_text") or _get_attr_or_key(
            item, "exemption_reason_text"
        )
        vat_cat = str(
            _get_attr_or_key(item, "custom_vat_category")
            or _get_attr_or_key(item, "vat_category")
            or ""
        ).strip().upper()
        if not vat_cat:
            if vat_rate > _ZERO:
                vat_cat = "S"
            elif ex_code or ex_text:
                vat_cat = "Z"

        line_amount = _get_attr_or_key(item, "net_amount")
        if line_amount is None:
            line_amount = _get_attr_or_key(item, "amount")
        line_amount_dec = _doc_num_to_dec(line_amount, "item net_amount") if line_amount is not None else None
        if line_amount_dec is not None and negate_return and line_amount_dec < _ZERO:
            line_amount_dec = abs(line_amount_dec)

        line_dict: dict[str, Any] = {
            "item_code": str(_get_attr_or_key(item, "item_code") or "").strip(),
            "description": str(
                _get_attr_or_key(item, "item_name")
                or _get_attr_or_key(item, "description")
                or _get_attr_or_key(item, "item_code")
                or ""
            ).strip(),
            "description_ar": _get_attr_or_key(item, "custom_item_name_ar")
            or _get_attr_or_key(item, "item_name_ar"),
            "quantity": format(qty_dec, "f"),
            # The engine's posted rate is already net of the item discount (its
            # ``discount_amount`` is per unit, price_list_rate - rate) and amount = rate x qty
            # (taxes_and_totals.py L193-268 at the pinned commit). It is the ZATCA item net
            # price (BT-146), so the line carries no discount of its own beyond its share of a
            # document discount below; subtracting the item discount again would count it twice.
            "unit_price": _fmt_engine_total(rate_dec),
            "discount": "0.00",
            "vat_rate": format(vat_rate, "f"),
            "vat_category": vat_cat,
            "exemption_reason_code": ex_code,
            "exemption_reason_text": ex_text,
        }
        if (resolved_mode == "neutral" and not rate_from_line
                and (doc_default_rate is None or doc_default_rate == _ZERO) and tax_total != _ZERO):
            # No rate found for the line while the totals carry VAT: send none rather than 0.00,
            # so the branded neutral renderer refuses it (PR 678 round 1, M1). ERP-007 prints an
            # absent rate as 0% exactly as before; ZATCA mode is untouched.
            del line_dict["vat_rate"]
        if line_amount_dec is not None:
            line_dict["line_net_amount"] = _fmt_engine_total(line_amount_dec)
        # The engine's spread of a document discount onto this line, passed through as it is
        # (the line_net_amount above already carries it); absent when there is none.
        allocated_dec = _optional_engine_amount(item, "distributed_discount_amount", negate_return)
        if allocated_dec:
            line_dict["distributed_discount_amount"] = _fmt_engine_total(allocated_dec)
        lines.append(line_dict)

    totals_dict: dict[str, str] = {
        "total_taxable_amount": _fmt_engine_total(net_total),
        "total_vat_amount": _fmt_engine_total(tax_total),
        "grand_total": _fmt_engine_total(grand_total),
    }
    document_discount = _optional_engine_amount(doc, "discount_amount", negate_return)
    if document_discount:
        totals_dict["discount_amount"] = _fmt_engine_total(document_discount)
        # "Grand Total" (VAT included) or "Net Total": the total the engine spread it over.
        apply_on = _get_attr_or_key(doc, "apply_discount_on")
        if apply_on not in (None, ""):
            totals_dict["apply_discount_on"] = str(apply_on).strip()
        if _get_attr_or_key(doc, "is_cash_or_non_trade_discount"):
            # Taken off the grand total only; passed on so the branded check refuses it.
            totals_dict["is_cash_or_non_trade_discount"] = "1"

    invoice_dict: dict[str, Any] = {
        "invoice_id": str(_get_attr_or_key(doc, "name") or "").strip(),
        "issue_date": _format_issue_date(_get_attr_or_key(doc, "posting_date")),
        "issue_time": _format_issue_time(_get_attr_or_key(doc, "posting_time")),
        "timezone": resolved_tz,
        "currency": currency,
        "invoice_type": invoice_type,
        "transaction_type": transaction_type,
        "seller": seller_dict,
        "buyer": buyer_dict,
        "lines": lines,
        "totals": totals_dict,
        "preceding_invoice_reference": _get_attr_or_key(doc, "return_against"),
        "amendment_reason": (
            _get_attr_or_key(doc, "custom_amendment_reason")
            or _get_attr_or_key(doc, "reason_for_issuance")
            or _get_attr_or_key(doc, "remarks")
        ),
    }
    return invoice_dict, resolved_mode


def _refuse_unreadable_uae_rates(doc: Any, fm: Any) -> None:
    """CMP-046: a UAE company's line rates that cannot be read are refused before the adapter, which
    would stop with an error that has no code or fall back to another rate. Checked first, so the
    Company record is read (with the user's rights, as the adapter reads it) only then; the Saudi
    and neutral prints are unchanged. A credit or debit note keeps its own reason, as the router
    gives it."""
    from .uae_invoice_facts import _is_note, unreadable_line_rates  # imports this module

    company = _get_attr_or_key(doc, "company")
    if fm is None or not company or not unreadable_line_rates(doc):
        return
    record = _load_doc_safe(fm, _reading_user(fm), "Company", company)
    if _country_to_iso(_get_attr_or_key(record, "country")) == "AE":
        from .uae_invoice_routing import UaeInvoiceNotPrintable  # imports this module

        code = "uae_tax_note_unsupported" if _is_note(doc) else "uae_vat_rate_unreadable"
        raise UaeInvoiceNotPrintable([code])


def render_frappe_sales_invoice_html(
    doc: Any,
    *,
    mode: str = "auto",
    branding: InvoiceBranding | Mapping[str, Any] | None = None,
    frappe_module: Any = None,
    locale: dict[str, Any] | None = None,
    compliance_profile: dict[str, Any] | None = None,
) -> str:
    """Jinja-callable entrypoint: convert an ERPNext Sales Invoice and render bilingual HTML."""
    doc = _readable_invoice(doc, _resolve_frappe_module(frappe_module))  # the UAE print reads it too
    _refuse_unreadable_uae_rates(doc, _resolve_frappe_module(frappe_module))
    invoice_dict, resolved_mode = sales_invoice_to_zatca_dict(
        doc,
        frappe_module=frappe_module,
        mode=mode,
    )
    from .uae_party_facts import with_fixed_parties  # imports this module

    # CMP-046 (ADR-0142 point 8): a UAE invoice prints the parties copied when it was posted, also to
    # choose the layout below; the records were still read above with the reader's own rights.
    invoice_dict = with_fixed_parties(doc, invoice_dict)
    if mode != "neutral" and invoice_dict["seller"].get("country_code") == "AE":
        # CMP-046: the Company record's country decides, or the copy's once posted, never ``mode``; an explicit "neutral" is
        # refused below. The UAE layout shows no Hijri date, so the locale settings do not apply.
        from .uae_invoice_routing import render_uae_sales_invoice_html  # imports this module

        return render_uae_sales_invoice_html(
            doc, invoice_dict, frappe_module=_resolve_frappe_module(frappe_module),
            branding=branding)
    if (resolved_mode == "neutral" and _resolve_frappe_module(frappe_module) is not None
            and not _country_key(invoice_dict["seller"].get("country_code"))):
        # On the engine, a blank Company country hides a UAE supplier from the neutral refusal, as
        # an unloaded Company record would (PR 678 round 1, L1), so the installed print refuses it
        # too (PR 759 round 1, M3). The adapter itself still returns the payload (ERP-037 relies
        # on that), and without the engine there is no Company record to read, as in that rule.
        raise CompanyCountryMissing()
    # The installed print template invokes {{ render_frappe_sales_invoice_html(doc) }} without
    # resolved per-site settings until CMP-023; keep the Hijri row OFF unless enabled by settings.
    return render_tax_invoice_html(
        invoice_dict,
        mode=resolved_mode,
        branding=branding,
        locale=locale,
        compliance_profile=compliance_profile,
        country_default=False,
    )


def install_bilingual_tax_invoice_print_format(
    frappe_module: Any = None,
    *,
    set_default: bool = False,
    name: str = "Bilingual Tax Invoice",
) -> dict[str, Any]:
    """Create or update the Frappe Print Format document for Sales Invoice (idempotent, no DDL)."""
    if frappe_module is None:
        import frappe as frappe_module  # type: ignore[no-redef]

    template_html = "{{ render_frappe_sales_invoice_html(doc) }}"
    exists = bool(frappe_module.db.exists("Print Format", name))
    if exists:
        pf = frappe_module.get_doc("Print Format", name)
        action = "updated"
    else:
        pf = frappe_module.get_doc({"doctype": "Print Format", "name": name})
        action = "created"

    pf.doc_type = "Sales Invoice"
    pf.module = "Change Engine"
    pf.print_format_for = "DocType"
    pf.standard = "No"
    pf.custom_format = 1
    pf.disabled = 0
    pf.raw_printing = 0
    pf.print_format_type = "Jinja"
    pf.default_print_language = "ar"
    pf.html = template_html
    if exists:
        pf.save(ignore_permissions=True)
    else:
        pf.insert(ignore_permissions=True)

    if set_default:
        frappe_module.make_property_setter(
            {
                "doctype": "Sales Invoice",
                "property": "default_print_format",
                "value": name,
                "property_type": "Data",
                "for_doctype": True,
            }
        )

    frappe_module.db.commit()
    return {
        "name": name,
        "action": action,
        "doc_type": "Sales Invoice",
        "set_default": set_default,
    }
