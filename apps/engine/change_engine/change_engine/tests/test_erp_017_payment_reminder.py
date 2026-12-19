"""ERP-017: the payment-reminder email (Arabic and English), on the invoice notice's pipeline.
Synthetic data. Every invisible character in this file is written as a \\u escape."""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

from change_engine.i18n import email_copy
from change_engine.print_formats import branded_email_documents as bd
from change_engine.print_formats import branded_emails as be
from change_engine.print_formats.brand_tokens import BrandingError
from change_engine.print_formats.document_labels import UnreviewedArabicLabelError
# Helpers and input lists only: importing a TestCase here would run it twice.
from change_engine.tests.test_erp_017_branded_emails import (
    BRAND, HIDDEN, LINKS, PAYLOADS, REFUSED_CHARS, REPO, named, parse)

_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})
PARAMS = {"customer_name": "Gulf Trading Co", "invoice_number": "INV-2026-0042",
          "issue_date": "2026-10-01", "due_date": "2026-10-31", "amount": "450.00",
          "currency": "SAR"}
# Append-only, keyed by (TEMPLATE_VERSION, language), like the invoice notice's.
GOLDEN_HASHES = {
    (1, "ar"): "sha256:59e47c89314feb57e201c71bac8e37651945ff946c2892b4041ec4e1ddd6e102",
    (1, "en"): "sha256:62f7b2ff704df54b5fd9f3524473de64b3c44ab91a5aaaab7c70408cba142c37",
}
# Whole words or phrases a reminder must not use: threats, penalties and lateness.
THREATS = re.compile(
    r"\b(legal|law|lawyer|court|penalty|penalties|fee|fees|interest|collection|collections|"
    r"action|suspend|suspended|final|immediately|must|overdue|late|days?)\b", re.IGNORECASE)
THREATS_AR = ("قانون", "محكمة", "محام", "غرامة", "فوائد", "رسوم", "تحصيل", "إجراء", "إيقاف",
              "فور", "متأخر", "تأخر", "يوم", "أيام", "يجب")


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def remind(language="en", params=None, branding=BRAND):
    return bd.render_payment_reminder_email(
        language=language, params={**PARAMS, **(params or {})}, branding=branding)


def strings():
    return email_copy.load_catalogue("payment_reminder")["strings"]


class PaymentReminder(unittest.TestCase):
    def test_the_template_is_pinned_and_marked(self):
        schema = json.loads((REPO / "contracts" / "connector-email.schema.json").read_text("utf-8"))
        template = bd.PAYMENT_REMINDER
        version = template.layout.version
        self.assertEqual(max(v for v, _ in GOLDEN_HASHES), version)
        for lang in ("ar", "en"):
            out = remind(lang)
            digest = hashlib.sha256(template.canonical_source(lang).encode()).hexdigest()
            self.assertEqual(out.template_hash, f"sha256:{digest}")
            self.assertEqual(out.template_hash, GOLDEN_HASHES[(version, lang)])
            self.assertEqual((out.template_id, out.template_version),
                             ("etp_payment_reminder", version))
            self.assertRegex(out.template_id, schema["$defs"]["ref"]["pattern"])
            self.assertIn(f'data-template="etp_payment_reminder/{version}/{out.template_hash}"',
                          out.html)

    def test_both_languages_show_every_value_isolated(self):
        ar, en = remind("ar"), remind("en")
        self.assertEqual(parse(ar.html).tags, parse(en.html).tags)
        self.assertIn('<html lang="ar" dir="rtl"', ar.html)
        self.assertIn('<html lang="en" dir="ltr"', en.html)
        for out in (ar, en):
            for value in PARAMS.values():
                self.assertIn(value, out.html)
                self.assertIn(value, out.text)
                self.assertNotIn(value, out.subject)
            self.assertNotIn("$", out.html + out.text + out.subject)
        self.assertIn('<bdi dir="ltr">450.00 SAR</bdi>', ar.html)
        self.assertIn("\u2068450.00 SAR\u2069", ar.text)
        self.assertIn("\u2068INV-2026-0042\u2069", ar.text)
        # customer, brand and four table rows
        self.assertEqual(ar.text.count("\u2068"), 6)

    def test_the_open_amount_is_shown_exactly_as_given(self):
        for amount in ("1150", "1,150.5", "1,150.000", "007.10", "0.001"):
            out = remind(params={"amount": amount})
            self.assertIn(f'<bdi dir="ltr">{amount} SAR</bdi>', out.html)
            self.assertIn(f"Open amount: {amount} SAR\n", out.text)

    def test_nothing_open_is_refused(self):
        for zero in ("0", "0.00", "0,000.000"):
            with self.assertRaisesRegex(be.EmailTemplateError, "amount must be more than zero"):
                remind(params={"amount": zero})

    def test_nothing_is_worked_out_from_the_dates(self):
        # A long-past and a far-future due date read the same, apart from the date itself.
        for lang in ("ar", "en"):
            past = remind(lang, {"issue_date": "2020-01-01", "due_date": "2020-01-31"})
            future = remind(lang, {"issue_date": "2040-01-01", "due_date": "2040-01-31"})
            swapped = past.text.replace("2020-01-01", "2040-01-01").replace("2020-01-31",
                                                                            "2040-01-31")
            self.assertEqual(swapped, future.text)
            rest = past.text
            for value in (*PARAMS.values(), "2020-01-01", "2020-01-31"):
                rest = rest.replace(value, "")
            self.assertIsNone(re.search(r"\d", rest), "a number that was not passed in")

    def test_the_copy_makes_no_threat_and_says_what_it_is_not(self):
        data = strings()
        for key, entry in data.items():
            self.assertIsNone(THREATS.search(entry["en"]), key)
            self.assertFalse([word for word in THREATS_AR if word in entry["ar"]], key)
        for words in ("not an invoice", "not a tax document"):
            self.assertIn(words, data["not_tax_document"]["en"])
        for words in ("ليس فاتورة", "وليس مستنداً ضريبياً"):
            self.assertIn(words, data["not_tax_document"]["ar"])
        self.assertIn("already paid", data["already_paid"]["en"])
        for lang in ("ar", "en"):
            out = remind(lang)
            for key in ("intro", "already_paid", "not_tax_document"):
                for part in (out.html, out.text):
                    self.assertIn(data[key][lang], part, key)

    def test_missing_unknown_non_text_and_hidden_input_is_refused(self):
        for slot, good in PARAMS.items():
            missing = {key: value for key, value in PARAMS.items() if key != slot}
            with self.assertRaises(be.EmailTemplateError, msg=slot):
                bd.render_payment_reminder_email(language="en", params=missing, branding=BRAND)
            for bad in (None, "", "   ", 42, ["x"]):
                with self.assertRaises(be.EmailTemplateError, msg=(slot, bad)):
                    remind(params={slot: bad})
            for ch in HIDDEN + REFUSED_CHARS:
                with self.assertRaises(be.EmailTemplateError, msg=(slot, repr(ch))):
                    remind("ar", {slot: good[:2] + ch + good[2:]})
        for extra in ({"days_overdue": "12"}, {"subject": "Pay now"}, {"quote_number": "Q-1"}):
            with self.assertRaisesRegex(be.EmailTemplateError, "unknown slots"):
                remind(params=extra)

    def test_bad_formats_dates_and_free_text_are_refused(self):
        for slot, bad in (("amount", "-5.00"), ("amount", "1,15.00"), ("currency", "sar"),
                          ("issue_date", "2026-02-30"), ("due_date", "31/10/2026")):
            with self.assertRaises(be.EmailTemplateError, msg=(slot, bad)):
                remind(params={slot: bad})
        with self.assertRaisesRegex(be.EmailTemplateError,
                                    "due_date must not be before issue_date"):
            remind(params={"due_date": "2026-09-30"})
        for slot in ("customer_name", "invoice_number"):
            for bad in (*LINKS, "ERP\u200cNext Co", "Frappe House", "x" * 141):
                with self.assertRaises(be.EmailTemplateError, msg=(slot, bad)):
                    remind(params={slot: bad})
            for payload in PAYLOADS:
                parsed = parse(remind(params={slot: payload}).html)
                self.assertNotIn("script", parsed.tags)
                self.assertFalse([a for a in parsed.attrs if a.startswith("on")])

    def test_sender_name_language_and_arabic_review_gates_hold(self):
        for display in ("=?utf-8?q?x?=", "www.evil.example", "ERPNext Co", "Oasis\u202eStore"):
            expected = (be.EmailTemplateError, BrandingError)
            with self.assertRaises(expected, msg=repr(display)):
                remind(branding=named(display))
        for language in ("fr", ["en"], None):
            with self.assertRaises(be.EmailTemplateError, msg=language):
                remind(language)
        with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "prod"}):
            self.assertTrue(remind("en").html)
            with self.assertRaises(UnreviewedArabicLabelError):
                remind("ar")

    def test_sources_have_no_literal_invisible_characters(self):
        for path in (Path(__file__), email_copy.catalogue_path("payment_reminder")):
            text = path.read_text(encoding="utf-8")
            hidden = [hex(ord(c)) for c in text
                      if unicodedata.category(c) in ("Cf", "Zl", "Zp", "Co")]
            self.assertEqual(hidden, [], path.name)


if __name__ == "__main__":
    unittest.main()
