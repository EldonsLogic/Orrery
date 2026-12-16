"""Locked, tenant-branded transactional email: the invoice notice, Arabic or English (ERP-017).

Renders only; sending waits for the email connector (ADR-0081, Proposed). Follows section 8 of
``contracts/connector-email.md``: ``TEMPLATE_HASHES[lang]`` pins all of a language's copy and markup,
untrusted slot values fill body slots only (refused or escaped, fail closed), and amounts are never
computed. Branding comes from ERP-016's guardrails, colours and fonts from tokens only (inline, light
theme). No engine name in any part (ADR-0016). Arabic copy is UNREVIEWED (ADR-0033): dev and test only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import hashlib
import html
import json
import re
from string import Template
from typing import Any, Mapping

from .brand_tokens import resolve_document_branding
from .document_labels import require_review_exempt_env
from .document_tokens import document_tokens

TEMPLATE_ID = "invoice_notice"
TEMPLATE_VERSION = 1
LANGUAGES = ("ar", "en")
_ARABIC_REVIEW_KEY = "email.invoice_notice.ar"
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
# C0 (CR and LF included), DEL, C1, line and paragraph separators, bidi embeddings, overrides,
# isolates and marks (LRM, RLM, ALM). Escaping does not neutralise these, so they are refused.
_REFUSED_CHARS = re.compile(
    "[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069\u200e\u200f\u061c]")
_ENGINE_NAMES = re.compile(r"frappe|erpnext", re.IGNORECASE)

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
<table role="presentation" style="width:100%;border-collapse:collapse">
<tr><th style="text-align:$align;padding:6px 0">$l_invoice_number</th>\
<td style="padding:6px 0">$invoice_number</td></tr>
<tr><th style="text-align:$align;padding:6px 0">$l_issue_date</th>\
<td style="padding:6px 0">$issue_date</td></tr>
<tr><th style="text-align:$align;padding:6px 0">$l_due_date</th>\
<td style="padding:6px 0">$due_date</td></tr>
<tr><th style="text-align:$align;padding:6px 0">$l_amount</th>\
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


def _source(lang: str, direction: str, words: dict[str, str]) -> dict[str, str]:
    fixed = {"lang": lang, "dir": direction, "align": "right" if direction == "rtl" else "left"}

    def fill(text: str) -> str:  # fixes the copy; slots and tokens stay as $placeholders
        return Template(text).safe_substitute({**fixed, **words})

    return {"subject": words["subject"], "html": fill(_HTML), "text": fill(_TEXT),
            "bdi": "<bdi>$v</bdi>", "bdi_ltr": '<bdi dir="ltr">$v</bdi>',
            "logo": '<img src="$v" alt="" style="display:block;max-height:48px;max-width:200px;'
                    'margin-bottom:8px"/>'}


_SOURCES: dict[str, dict[str, str]] = {
    "ar": _source("ar", "rtl", {
        "subject": "فاتورة جديدة من $brand_name",
        "l_greeting": "مرحباً $customer_name،",
        "l_intro": "صدرت لكم فاتورة جديدة، وتجدون تفاصيلها أدناه.",
        "l_invoice_number": "رقم الفاتورة",
        "l_issue_date": "تاريخ الإصدار",
        "l_due_date": "تاريخ الاستحقاق",
        "l_amount": "المبلغ المستحق",
        "l_closing": "مع التحية،",
    }),
    "en": _source("en", "ltr", {
        "subject": "New invoice from $brand_name",
        "l_greeting": "Hello $customer_name,",
        "l_intro": "A new invoice has been issued to you. The details are below.",
        "l_invoice_number": "Invoice number",
        "l_issue_date": "Issue date",
        "l_due_date": "Due date",
        "l_amount": "Amount due",
        "l_closing": "Regards,",
    }),
}


def canonical_source(lang: str) -> str:
    """The pinned source for ``lang``: subject, HTML and text as canonical JSON."""
    return json.dumps(_SOURCES[lang], sort_keys=True, ensure_ascii=False, separators=(",", ":"))


TEMPLATE_HASHES: dict[str, str] = {
    lang: hashlib.sha256(canonical_source(lang).encode("utf-8")).hexdigest() for lang in LANGUAGES
}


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


def _clean(name: str, value: Any, max_len: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EmailTemplateError(f"{name} is required and must be text")
    if _REFUSED_CHARS.search(value):
        raise EmailTemplateError(f"{name} contains control, line-break or bidi characters")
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
        value = _clean(name, params.get(name), max_len)
        if pattern is not None and not pattern.fullmatch(value):
            raise EmailTemplateError(f"{name} is not in the required format")
        values[name] = value
    for name in ("issue_date", "due_date"):
        try:
            date.fromisoformat(values[name])
        except ValueError as exc:
            raise EmailTemplateError(f"{name} is not a real date") from exc
    return values


def _esc(value: str) -> str:
    return html.escape(value, quote=True)


def render_invoice_notice_email(
    *, language: str, params: Mapping[str, Any], branding: Any
) -> RenderedEmail:
    """Render the invoice notice in ``language`` ('ar' or 'en'); raises instead of degrading."""
    if language not in LANGUAGES:
        raise EmailTemplateError(f"language must be one of {list(LANGUAGES)}")
    if language == "ar":
        require_review_exempt_env(_ARABIC_REVIEW_KEY)
    values = _check_slots(params)
    brand = resolve_document_branding(branding)
    preferred = (brand.display_name_ar, brand.display_name_en)
    name = (preferred if language == "ar" else preferred[::-1])
    brand_name = _clean("display_name", name[0] or name[1], 40) if any(name) else None
    if brand_name is None:
        raise EmailTemplateError("the sender's display name is required")

    tokens = document_tokens()
    marker = f"{TEMPLATE_ID}/{TEMPLATE_VERSION}/sha256:{TEMPLATE_HASHES[language]}"
    source = _SOURCES[language]

    def frag(kind: str, value: str) -> str:  # markup fragments live in the hashed source too
        return Template(source[kind]).substitute(v=_esc(value))

    subject = Template(source["subject"]).substitute(brand_name=brand_name)
    amount = f"{values['amount']} {values['currency']}"
    html_values = {
        "marker": _esc(marker), "title": _esc(subject), "logo": "",
        "panel": _esc(tokens.background), "surface": _esc(tokens.surface),
        "text": _esc(tokens.text), "primary": _esc(brand.primary_color),
        "font": _esc(tokens.font_stack), "heading_font": _esc(tokens.heading_font_stack),
        "brand_name": frag("bdi", brand_name), "customer_name": frag("bdi", values["customer_name"]),
        "amount": frag("bdi_ltr", amount),
        **{key: frag("bdi_ltr", values[key]) for key in ("invoice_number", "issue_date", "due_date")},
    }
    try:
        html_part = Template(source["html"]).substitute(html_values)
        text_part = Template(source["text"]).substitute({**values, "brand_name": brand_name,
                                                         "amount": amount})
    except (KeyError, ValueError) as exc:
        raise EmailTemplateError("the template source has an unfilled slot") from exc
    # Scanned before the logo goes in: base64 can spell an engine name by chance.
    for part in (subject, html_part, text_part):
        if _ENGINE_NAMES.search(part):
            raise EmailTemplateError("the rendered email names the engine (ADR-0016)")
    if brand.logo is not None:
        html_values["logo"] = frag("logo", brand.logo.data_uri)
        html_part = Template(source["html"]).substitute(html_values)
    return RenderedEmail(TEMPLATE_ID, TEMPLATE_VERSION, TEMPLATE_HASHES[language], language,
                         subject, html_part, text_part)
