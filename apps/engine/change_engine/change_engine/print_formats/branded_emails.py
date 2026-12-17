"""Locked, tenant-branded transactional email: the invoice notice, Arabic or English (ERP-017).

Renders only; sending waits for the email connector (ADR-0081, Proposed). Follows section 8 of
``contracts/connector-email.md``: ``TEMPLATE_HASHES[lang]`` (``sha256:<hex>``, the contract's format)
pins a language's copy, markup and slot wrappers; token values, the logo and slot values are filled
in at render. Untrusted slot values fill body slots only and are refused or escaped (fail closed);
free text may not carry a link, and amounts are never computed. Branding comes from ERP-016's
guardrails, colours and fonts from tokens only (inline, light theme). No engine name in any part or
in an SVG logo (ADR-0016). The copy lives in ``i18n/email_invoice_notice.json``; an Arabic string
whose ``reviewed`` flag is false renders only in dev and test (ADR-0033). Every invisible character
in this file is written as a \\u escape.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import date
import hashlib
import html
import json
import re
from string import Template
from typing import Any, Mapping
import unicodedata
import xml.etree.ElementTree as ET

from change_engine.i18n.email_copy import check_catalogue, load_catalogue

from .brand_tokens import resolve_document_branding
from .document_labels import require_review_exempt_env
from .document_tokens import document_tokens

TEMPLATE_ID = "etp_invoice_notice"  # the send contract's templateId pattern needs the 'etp_' prefix
CATALOGUE_ID = "invoice_notice"  # names ``i18n/email_<id>.json`` and its ``template_id`` field
TEMPLATE_VERSION = 1
LANGUAGES = ("ar", "en")
# slot -> (maximum length, required format or None for free text). ASCII digits only: ``\d``
# alone would accept Arabic-Indic or mathematical digits in an amount.
SLOTS: dict[str, tuple[int, re.Pattern[str] | None]] = {
    "customer_name": (140, None),
    "invoice_number": (64, None),
    "issue_date": (10, re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)),
    "due_date": (10, re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)),
    "amount": (32, re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,3})?", re.ASCII)),
    "currency": (3, re.compile(r"[A-Z]{3}", re.ASCII)),
}
_FSI, _PDI = "\u2068", "\u2069"  # FIRST STRONG ISOLATE, POP DIRECTIONAL ISOLATE
# Refused anywhere in a value, by Unicode category: control, format (zero-width, bidi, tag),
# surrogate, private-use, unassigned, line and paragraph separator. Escaping does not neutralise them.
_HIDDEN = frozenset(("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))
# Invisible characters of other categories: combining grapheme joiner, Hangul and braille blanks,
# Khmer inherent vowels, Mongolian and other variation selectors.
_INVISIBLE = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f"
                        "\uffa0\U000e0100-\U000e01ef]")
# ZWNJ and ZWJ shape Persian-script names; kept in names only (the opening importer accepts them).
_JOINERS = frozenset("\u200c\u200d")
_ENGINE_NAMES = re.compile(r"frappe|erpnext", re.IGNORECASE)
# Link shapes refused in free text (partner decision 4 B, 2026-12-16): a listed scheme followed by
# text (so 'INV:2026' and 'Tel: 123' pass), '//' (any scheme://), 'www.', an email address, or an
# IPv4 address. A bare host such as noon.com is allowed. None of these needs a Latin web ending.
_LINK = re.compile(r"(?<![^\W_])(?:https?|ftp|file|mailto|javascript|vbscript|data):(?=\S)"
                   r"|//|www\.|[^\s@]@[^\s@]"
                   r"|(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?!\d|\.\d)", re.IGNORECASE)
_DOTS = str.maketrans({"\u3002": "."})  # the ideographic full stop separates host labels too

_HTML = """<!DOCTYPE html>
<html lang="$lang" dir="$dir" data-template="$marker">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<meta name="color-scheme" content="light"/>
<meta name="supported-color-schemes" content="light"/>
<title>$title</title>
</head>
<body style="margin:0;padding:0;background:$panel">
<div lang="$lang" dir="$dir" style="max-width:600px;margin:0 auto;padding:24px;\
background:$surface;color:$text;font-family:$font;text-align:$align">
<div style="border-bottom:3px solid $primary;padding-bottom:12px;margin-bottom:16px">$logo\
<p style="margin:0;font-family:$heading_font;font-size:20px;font-weight:bold;color:$primary">\
$brand_name</p></div>
<p>$l_greeting</p>
<p>$l_intro</p>
<table style="width:100%;border-collapse:collapse">
<tr><th scope="row" style="text-align:$align;padding:6px 0">$l_invoice_number</th>\
<td style="padding:6px 0">$invoice_number</td></tr>
<tr><th scope="row" style="text-align:$align;padding:6px 0">$l_issue_date</th>\
<td style="padding:6px 0">$issue_date</td></tr>
<tr><th scope="row" style="text-align:$align;padding:6px 0">$l_due_date</th>\
<td style="padding:6px 0">$due_date</td></tr>
<tr><th scope="row" style="text-align:$align;padding:6px 0">$l_amount</th>\
<td style="padding:6px 0"><strong style="color:$primary">$amount</strong></td></tr>
</table>
<p>$l_closing<br/>$brand_name</p>
</div>
</body>
</html>
"""
_TEXT = """$l_greeting

$l_intro

$l_invoice_number: $invoice_number
$l_issue_date: $issue_date
$l_due_date: $due_date
$l_amount: $amount

$l_closing
$brand_name
"""
# How each value sits in each part. Applied when the source is built, so the hash covers it.
_HTML_SLOTS = {
    "brand_name": "<bdi>$brand_name</bdi>", "customer_name": "<bdi>$customer_name</bdi>",
    **{key: f'<bdi dir="ltr">${key}</bdi>' for key in ("invoice_number", "issue_date", "due_date")},
    "amount": '<bdi dir="ltr">$amount $currency</bdi>',
}
_TEXT_SLOTS = {**{key: f"${key}" for key in _HTML_SLOTS}, "amount": "$amount $currency"}


def _source(lang: str, direction: str, copy: dict[str, str]) -> dict[str, str]:
    words = {key if key == "subject" else f"l_{key}": text for key, text in copy.items()}
    fixed = {"lang": lang, "dir": direction, "align": "right" if direction == "rtl" else "left"}
    # Right-to-left text part: each value in FSI ... PDI, so 2026-0042 is not shown as 0042-2026.
    fsi, pdi = (_FSI, _PDI) if direction == "rtl" else ("", "")

    def fill(text: str, slots: dict[str, str]) -> str:  # the copy, then each slot's wrapper;
        copy = Template(text).safe_substitute({**fixed, **words})  # values and tokens stay $names
        return Template(copy).safe_substitute(slots)

    return {"subject": words["subject"], "html": fill(_HTML, _HTML_SLOTS),
            "text": fill(_TEXT, {key: fsi + value + pdi for key, value in _TEXT_SLOTS.items()}),
            "logo": '<img src="$v" alt="" style="display:block;max-height:48px;max-width:200px;'
                    'margin-bottom:8px"/>'}


# Catalogue key -> the placeholders its copy may use. Every other key is plain copy.
_COPY_KEYS: dict[str, frozenset[str]] = {
    "subject": frozenset({"brand_name"}), "greeting": frozenset({"customer_name"}),
    **{key: frozenset() for key in ("intro", "invoice_number", "issue_date", "due_date", "amount",
                                    "closing")},
}


def _build(data: Any) -> tuple[dict[str, dict[str, str]], frozenset[str]]:
    """The pinned sources from a catalogue, and its Arabic keys not yet reviewed. Fails closed."""
    copy = check_catalogue(data, CATALOGUE_ID, _COPY_KEYS)
    for lang, words in copy.words.items():
        for key, text in words.items():
            checked = _detect(text)
            if (set(text) & set("<>&\"'") or _INVISIBLE.search(text)
                    or any(unicodedata.category(c) in _HIDDEN for c in text)
                    or _LINK.search(checked) or _ENGINE_NAMES.search(checked)):
                raise EmailTemplateError(f"catalogue copy {key}.{lang} is not plain, safe text")
    return ({"ar": _source("ar", "rtl", copy.words["ar"]),
             "en": _source("en", "ltr", copy.words["en"])}, copy.unreviewed_arabic)


def canonical_source(lang: str) -> str:
    """The pinned source for ``lang``: subject, HTML, text and logo tag as canonical JSON."""
    return json.dumps(_SOURCES[lang], sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class EmailTemplateError(ValueError):
    """The email was refused; the message names the slot or rule, never a slot's value."""


@dataclass(frozen=True)
class RenderedEmail:
    template_id: str
    template_version: int
    template_hash: str
    language: str
    subject: str
    html: str
    text: str


def _detect(text: str) -> str:
    """A detection copy, never rendered: compatibility forms folded (NFKD), format characters,
    all combining marks (Mn, Mc, Me) and blanks removed, so ``ERP<ZWNJ>Next``, full-width letters
    or ``w<mark>ww.`` still match."""
    return "".join(c for c in unicodedata.normalize("NFKD", text)
                   if unicodedata.category(c) not in ("Cf", "Mn", "Mc", "Me")
                   and not _INVISIBLE.match(c)).translate(_DOTS)


_SOURCES, _UNREVIEWED_ARABIC = _build(load_catalogue(CATALOGUE_ID))
TEMPLATE_HASHES: dict[str, str] = {
    lang: "sha256:" + hashlib.sha256(canonical_source(lang).encode("utf-8")).hexdigest()
    for lang in LANGUAGES
}


def _refuse_engine_word(slot: str, value: str) -> None:
    """Partner decision 5 A: a name with an engine word is refused; the error names the slot only."""
    if _ENGINE_NAMES.search(_detect(value)):
        raise EmailTemplateError(f"{slot} contains a reserved word; remove it or send this "
                                 "notice another way")


def _clean(name: str, value: Any, max_len: int, joiners: frozenset[str] = frozenset()) -> str:
    if not isinstance(value, str) or all(c.isspace() or c in joiners for c in value):
        raise EmailTemplateError(f"{name} is required and must be text")
    if _INVISIBLE.search(value) or any(
            unicodedata.category(c) in _HIDDEN and c not in joiners for c in value):
        raise EmailTemplateError(f"{name} contains control, invisible or bidi characters")
    text = value.strip()
    if len(text) > max_len:
        raise EmailTemplateError(f"{name} must be {max_len} characters or fewer")
    return text


def _check_slots(params: Mapping[str, Any]) -> dict[str, str]:
    if not isinstance(params, Mapping):
        raise EmailTemplateError("params must be a mapping")
    unknown = sorted(str(key) for key in set(params) - set(SLOTS))
    if unknown:
        raise EmailTemplateError(f"unknown slots: {unknown}")
    values: dict[str, str] = {}
    for name, (max_len, pattern) in SLOTS.items():
        joiners = _JOINERS if name == "customer_name" else frozenset()
        value = _clean(name, params.get(name), max_len, joiners)
        if pattern is not None and not pattern.fullmatch(value):
            raise EmailTemplateError(f"{name} is not in the required format")
        if pattern is None and _LINK.search(_detect(value)):
            raise EmailTemplateError(f"{name} must not contain a link or web address")
        if pattern is None:
            _refuse_engine_word(name, value)
        values[name] = value
    days = {}
    for name in ("issue_date", "due_date"):
        try:
            days[name] = date.fromisoformat(values[name])
        except ValueError as exc:
            raise EmailTemplateError(f"{name} is not a real date") from exc
    if days["due_date"] < days["issue_date"]:
        raise EmailTemplateError("due_date must not be before issue_date")
    return values


def _esc(value: str) -> str:
    return html.escape(value, quote=True)


def _svg_texts(logo: Any) -> tuple[str, ...]:
    """An SVG logo's decoded markup and its joined text, for the engine-name scan."""
    if logo is None or logo.mime != "image/svg+xml":
        return ()
    try:
        markup = base64.b64decode(logo.data_uri.split(",", 1)[1], validate=True).decode("utf-8")
        return markup, "".join(ET.fromstring(markup).itertext())
    except (IndexError, ValueError, ET.ParseError) as exc:
        raise EmailTemplateError("the logo could not be checked") from exc


def render_invoice_notice_email(
    *, language: str, params: Mapping[str, Any], branding: Any
) -> RenderedEmail:
    """Render the invoice notice in ``language`` ('ar' or 'en'); raises instead of degrading."""
    if language not in LANGUAGES:
        raise EmailTemplateError(f"language must be one of {list(LANGUAGES)}")
    if language == "ar" and _UNREVIEWED_ARABIC:  # any unreviewed Arabic string: dev and test only
        require_review_exempt_env(f"email.{TEMPLATE_ID}.{min(_UNREVIEWED_ARABIC)}")
    values = _check_slots(params)
    brand = resolve_document_branding(branding)
    preferred = (brand.display_name_ar, brand.display_name_en)
    name = (preferred if language == "ar" else preferred[::-1])
    brand_name = _clean("display_name", name[0] or name[1], 40, _JOINERS) if any(name) else None
    if brand_name is None:
        raise EmailTemplateError("the sender's display name is required")
    _refuse_engine_word("display_name", brand_name)
    # The subject's only free text. '=?' opens an RFC 2047 encoded word that a mail client decodes
    # after the engine-name scan (ADR-0016); a link is refused as in the body's free text.
    checked = _detect(brand_name)
    if "=?" in checked:
        raise EmailTemplateError("display_name must not contain an encoded word ('=?')")
    if _LINK.search(checked):
        raise EmailTemplateError("display_name must not contain a link or web address")

    tokens = document_tokens()
    source = _SOURCES[language]
    subject = Template(source["subject"]).substitute(brand_name=brand_name)
    html_values = {
        "marker": _esc(f"{TEMPLATE_ID}/{TEMPLATE_VERSION}/{TEMPLATE_HASHES[language]}"),
        "title": _esc(subject), "logo": "",
        "panel": _esc(tokens.background), "surface": _esc(tokens.surface),
        "text": _esc(tokens.text), "primary": _esc(brand.primary_color),
        "font": _esc(tokens.font_stack), "heading_font": _esc(tokens.heading_font_stack),
        **{key: _esc(value) for key, value in values.items()}, "brand_name": _esc(brand_name),
    }
    try:
        html_part = Template(source["html"]).substitute(html_values)
        text_part = Template(source["text"]).substitute({**values, "brand_name": brand_name})
    except (KeyError, ValueError) as exc:
        raise EmailTemplateError("the template source has an unfilled slot") from exc
    # Scanned before the logo goes in, because base64 can spell an engine name by chance; an SVG
    # logo's own markup and text are scanned instead.
    for part in (subject, html_part, text_part, *_svg_texts(brand.logo)):
        if _ENGINE_NAMES.search(_detect(part)):
            raise EmailTemplateError("the rendered email names the engine (ADR-0016)")
    if brand.logo is not None:
        html_values["logo"] = Template(source["logo"]).substitute(v=_esc(brand.logo.data_uri))
        html_part = Template(source["html"]).substitute(html_values)
    return RenderedEmail(TEMPLATE_ID, TEMPLATE_VERSION, TEMPLATE_HASHES[language], language,
                         subject, html_part, text_part)
