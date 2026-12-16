"""ERP-017 slice 1: the locked, branded invoice-notice email (Arabic and English). Synthetic data."""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import html
import os
import re
import struct
import unittest
import zlib
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from change_engine.print_formats import branded_emails as be
from change_engine.print_formats.brand_assets import SanitizedLogo
from change_engine.print_formats.brand_tokens import BrandingError
from change_engine.print_formats.document_labels import UnreviewedArabicLabelError
from change_engine.print_formats.document_tokens import document_tokens

_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})

# A copy edit to either source must bump TEMPLATE_VERSION and these values on purpose.
GOLDEN_HASHES = {
    "ar": "84b7dcbbcc886b6c154141ce63169852094db5de3b37992ee13743103d5c6719",
    "en": "d820d5a8a2c79b613d125acba3ed425e3c1f330b1bf026dad0375a2f173e1141",
}
PARAMS = {"customer_name": "Gulf Trading Co", "invoice_number": "INV-2026-0042",
          "issue_date": "2026-12-01", "due_date": "2026-12-31", "amount": "1,150.00",
          "currency": "SAR"}
BRAND = {"display_name": {"ar": "متجر الواحة", "en": "Oasis Store"}, "primary": "#0b5cad"}
FREE_TEXT = ("customer_name", "invoice_number")
FORMATTED = ("issue_date", "due_date", "amount", "currency")
PAYLOADS = ("<script>alert(1)</script>", '" onerror="alert(1)', "'><img src=x onerror=alert(1)>")
REFUSED_CHARS = ("\u202e", "\u202a", "\u2066", "\u2069", "\u200e", "\u200f", "\u061c", "\r",
                 "\n", "\x00", "\x1b", "\x7f", "\x85", "\u2028", "\u2029")


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def render(language="en", **overrides):
    params = {**PARAMS, **overrides.pop("params", {})}
    return be.render_invoice_notice_email(language=language, params=params,
                                          branding=overrides.pop("branding", BRAND))


class _Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.attrs, self.styles = [], [], []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attrs.extend(name for name, _ in attrs)
        self.styles.extend(value for name, value in attrs if name == "style")


def parse(html):
    parser = _Tags()
    parser.feed(html)
    return parser


def tiny_png():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(
            ">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", 2, 1, 8, 2, 0, 0, 0)
    body = chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"\x00" + b"\x00" * 6))
    return "data:image/png;base64," + base64.b64encode(
        b"\x89PNG\r\n\x1a\n" + body + chunk(b"IEND", b"")).decode("ascii")


class SourcePinning(unittest.TestCase):
    def test_hash_is_sha256_of_the_canonical_source_and_matches_the_golden_value(self):
        for lang in ("ar", "en"):
            source = be.canonical_source(lang).encode("utf-8")
            self.assertEqual(be.TEMPLATE_HASHES[lang], hashlib.sha256(source).hexdigest())
            self.assertEqual(be.TEMPLATE_HASHES[lang], GOLDEN_HASHES[lang])
            out = render(lang)
            self.assertEqual((out.template_id, out.template_version, out.template_hash),
                             (be.TEMPLATE_ID, be.TEMPLATE_VERSION, GOLDEN_HASHES[lang]))
            self.assertIn(f'data-template="{be.TEMPLATE_ID}/{be.TEMPLATE_VERSION}/', out.html)


class UntrustedSlots(unittest.TestCase):
    def test_free_text_slots_are_escaped_in_html_and_plain_in_text(self):
        for lang in ("ar", "en"):
            for slot in FREE_TEXT:
                for payload in PAYLOADS:
                    out = render(lang, params={slot: payload})
                    self.assertNotIn(payload, out.html)
                    parsed = parse(out.html)
                    self.assertNotIn("script", parsed.tags)
                    self.assertFalse([a for a in parsed.attrs if a.startswith("on")])
                    self.assertEqual(parsed.tags.count("img"), 0)
                    self.assertIn(payload, out.text)
        out = render(params={"customer_name": "A & B"})
        self.assertIn("A &amp; B", out.html)
        self.assertIn("A & B", out.text)
        self.assertNotIn("&amp;", out.text)

    def test_formatted_slots_refuse_anything_but_their_format(self):
        for slot in FORMATTED:
            for payload in PAYLOADS + ("", "  "):
                with self.assertRaises(be.EmailTemplateError, msg=slot):
                    render(params={slot: payload})
        for slot, bad in (("issue_date", "2026-02-30"), ("amount", "-5.00"),
                          ("amount", "1,15.00"), ("currency", "sar"),
                          ("amount", "١,١٥٠.٠٠"), ("amount", "𝟏𝟎𝟎.𝟎𝟎"),
                          ("issue_date", "٢٠٢٦-١٢-٠١"), ("due_date", "𝟐𝟎𝟐𝟔-𝟏𝟐-𝟑𝟏")):
            with self.assertRaises(be.EmailTemplateError):
                render(params={slot: bad})

    def test_control_and_bidi_characters_are_refused_in_every_slot(self):
        for slot in PARAMS:
            for ch in REFUSED_CHARS:
                with self.assertRaises(be.EmailTemplateError, msg=(slot, repr(ch))):
                    render("ar", params={slot: PARAMS[slot] + ch})

    def test_missing_empty_unknown_and_non_text_slots_fail_closed(self):
        for slot in PARAMS:
            params = dict(PARAMS)
            del params[slot]
            with self.assertRaises(be.EmailTemplateError):
                be.render_invoice_notice_email(language="en", params=params, branding=BRAND)
            for bad in (None, "", "   ", 42, ["x"]):
                with self.assertRaises(be.EmailTemplateError):
                    render(params={slot: bad})
        with self.assertRaises(be.EmailTemplateError):
            render(params={"subject": "Pay now"})
        with self.assertRaises(be.EmailTemplateError):
            render(params={"customer_name": "x" * 141})
        with self.assertRaises(be.EmailTemplateError):
            render("fr")

    def test_no_slot_value_reaches_the_subject(self):
        for lang in ("ar", "en"):
            out = render(lang)
            for value in PARAMS.values():
                self.assertNotIn(value, out.subject)
            self.assertIn(f"<title>{html.escape(out.subject, quote=True)}</title>", out.html)
            self.assertFalse(set(out.subject) & set("\r\n\u2028\u2029"))


class EngineInvisible(unittest.TestCase):
    def test_no_engine_names_in_any_part_and_an_engine_name_in_data_is_refused(self):
        for lang in ("ar", "en"):
            out = render(lang)
            for part in (out.subject, out.html, out.text):
                self.assertIsNone(re.search(r"frappe|erpnext", part, re.IGNORECASE))
        with self.assertRaises(be.EmailTemplateError):
            render(params={"customer_name": "ERPNext Partners"})
        self.assertNotIn("import frappe", Path(be.__file__).read_text(encoding="utf-8"))

    def test_base64_logo_that_spells_an_engine_name_is_not_refused(self):
        resolved = be.resolve_document_branding(BRAND)
        logo = SanitizedLogo("data:image/png;base64,QUFBFrappeQUFB", "image/png", "0" * 64)
        with mock.patch.object(be, "resolve_document_branding",
                               return_value=dataclasses.replace(resolved, logo=logo)):
            self.assertIn("FrappeQUFB", render().html)


class TokensOnly(unittest.TestCase):
    def test_every_colour_and_font_comes_from_the_tokens(self):
        tokens = document_tokens()
        allowed = {tokens.surface, tokens.background, tokens.text, "#0b5cad"}
        for lang in ("ar", "en"):
            styles = " ".join(parse(render(lang).html).styles)
            self.assertTrue(styles)
            self.assertLessEqual({c.lower() for c in re.findall(r"#[0-9a-fA-F]{3,8}", styles)},
                                 {c.lower() for c in allowed})
            self.assertIn(tokens.font_stack.replace("'", "&#x27;"), render(lang).html)
        source = Path(be.__file__).read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", source))
        self.assertIsNone(re.search(r"font-family:\s*[^$\s]", source))

    def test_primary_goes_through_the_contrast_guardrail(self):
        light = {**BRAND, "primary": "#7fb3ff"}
        out = render(branding=light)
        self.assertNotIn("#7fb3ff", out.html)
        self.assertIn(be.resolve_document_branding(light).primary_color, out.html)
        with self.assertRaises(BrandingError):
            render(branding={**BRAND, "primary": "#7fb3ff", "contrast_policy": "reject"})


class Bilingual(unittest.TestCase):
    def test_arabic_and_english_have_the_same_skeleton_and_every_value(self):
        ar, en = render("ar"), render("en")
        self.assertEqual(parse(ar.html).tags, parse(en.html).tags)
        for value in PARAMS.values():
            for out in (ar, en):
                self.assertIn(value, out.html)
                self.assertIn(value, out.text)
        self.assertIn('<html lang="ar" dir="rtl"', ar.html)
        self.assertIn('<div lang="ar" dir="rtl"', ar.html)
        self.assertIn('<html lang="en" dir="ltr"', en.html)
        self.assertIn('<div lang="en" dir="ltr"', en.html)

    def test_names_and_latin_values_are_isolated(self):
        ar = render("ar")
        self.assertIn("<bdi>متجر الواحة</bdi>", ar.html)
        self.assertIn("<bdi>Gulf Trading Co</bdi>", ar.html)
        self.assertIn('<bdi dir="ltr">INV-2026-0042</bdi>', ar.html)
        self.assertIn('<bdi dir="ltr">1,150.00 SAR</bdi>', ar.html)
        en_only = render("ar", branding={**BRAND, "display_name": {"en": "Oasis Store"}})
        self.assertIn("<bdi>Oasis Store</bdi>", en_only.html)

    def test_arabic_copy_is_refused_outside_dev_and_test(self):
        for env in ({}, {"CHANGE_ENGINE_ENV": "prod"}):
            with mock.patch.dict(os.environ, env, clear=True):
                with self.assertRaises(UnreviewedArabicLabelError):
                    render("ar")
                self.assertTrue(render("en").html)

    def test_sender_must_have_a_display_name(self):
        with self.assertRaises(be.EmailTemplateError):
            render(branding={"primary": "#0b5cad"})

    def test_logo_is_embedded_only_as_the_sanitised_data_uri(self):
        out = render(branding={**BRAND, "logo": tiny_png()})
        self.assertEqual(parse(out.html).tags.count("img"), 1)
        self.assertRegex(out.html, r'<img src="data:image/png;base64,[A-Za-z0-9+/=]+" alt=""')


if __name__ == "__main__":
    unittest.main()
