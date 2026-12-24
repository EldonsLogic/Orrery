"""ERP-017: the locked, branded transactional emails (Arabic and English). Synthetic data.

Every invisible character in this file is written as a \\u escape."""

from __future__ import annotations

import base64
import copy
import dataclasses
import hashlib
import html
import json
import os
import re
import struct
import unicodedata
import unittest
import zlib
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from change_engine.i18n import email_copy
from change_engine.print_formats import branded_email_documents as bd
from change_engine.print_formats import branded_emails as be
from change_engine.print_formats.brand_assets import SanitizedLogo
from change_engine.print_formats.brand_tokens import BrandingError
from change_engine.print_formats.document_labels import ALL_LABELS, UnreviewedArabicLabelError
from change_engine.print_formats.document_tokens import document_tokens

_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})
REPO = Path(__file__).resolve().parents[5]

# Append-only, keyed by (TEMPLATE_VERSION, language): a copy or markup change adds the next version's
# entries and bumps TEMPLATE_VERSION; an existing entry is never edited.
GOLDEN_HASHES = {
    (1, "ar"): "sha256:ac38ad5359e098314db4eba12539b64bdbf780a2cfe202496bb139b2c2c2717b",
    (1, "en"): "sha256:d1234cf150648c3958e833eb12ce6914a1a5b0502532efda4e849db45b2655ac",
}
PARAMS = {"customer_name": "Gulf Trading Co", "invoice_number": "INV-2026-0042",
          "issue_date": "2026-12-01", "due_date": "2026-12-31", "amount": "1,150.00",
          "currency": "SAR"}
BRAND = {"display_name": {"ar": "متجر الواحة", "en": "Oasis Store"}, "primary": "#0b5cad"}
FREE_TEXT = ("customer_name", "invoice_number")
FORMATTED = ("issue_date", "due_date", "amount", "currency")
PAYLOADS = ("<script>alert(1)</script>", '" onerror="alert(1)', "'><img src=x onerror=alert(1)>")
REFUSED_CHARS = ("\u202e", "\u202a", "\u2066", "\u2068", "\u2069", "\u200e", "\u200f", "\u061c",
                 "\r", "\n", "\x00", "\x1b", "\x7f", "\x85", "\u2028", "\u2029")
# Zero-width space, soft hyphen, word joiner, BOM, Mongolian vowel separator, tag letter, lone
# surrogate, private use, unassigned, combining grapheme joiner, variation selector, blank fillers.
HIDDEN = ("\u200b", "\u00ad", "\u2060", "\ufeff", "\u180e", "\U000e0041", "\ud800", "\ue000",
          "\u0378", "\u034f", "\ufe0f", "\u115f", "\u3164", "\uffa0", "\u2800")
# Still refused under decision 4 B: schemes, '//', 'www.', email and IPv4, whatever the web ending,
# also in full-width, ideographic-dot and mark-split forms.
LINKS = ("https://evil.example/pay", "account locked, verify at https://evil.example/pay",
         "www.evil.example/pay", "pay@evil.example", "javascript:alert(1)",
         "mailto:pay@evil.example", "//evil.example", "\uff57\uff57\uff57\uff0eevil\uff0eexample",
         "10.0.0.1", "HTTPS://EVIL.EXAMPLE", "ftp:evil", "data:text/html,x",
         "\uff48\uff54\uff54\uff50\uff53\uff1a\uff0f\uff0fevil", "pay\uff20evil.example",
         "www\u3002evil\u3002example", "10\u30020\u30020\u30021", "\uff11\uff10.0.0.1",
         "www.example.\u092d\u093e\u0930\u0924", "https://example.\u092d\u093e\u0930\u0924",
         "pay@example.\u092d\u093e\u0930\u0924",
         "www.\u043f\u0440\u0438\u043c\u0435\u0440.\u0440\u0444",
         "w\u0301ww.evil.example", "w\u093eww.evil.example", "ht\u0301tps://evil")
# Allowed under decision 4 B: bare web addresses and title-prefix forms.
NOT_LINKS = ("Oasis Trading W.L.L.", "Misr Foods S.A.E.", "Al Noor Co. Ltd", "2026-0042",
             "INV/2026/0042", "noon.com", "pay at evil.example", "Dr.Ahmed Clinic",
             "\u0645.\u062e\u0627\u0644\u062f",
             "\u0639\u064a\u0627\u062f\u0629 \u062f.\u0623\u062d\u0645\u062f",
             "Acme Co.Ltd", "INV:2026", "example.\u092d\u093e\u0930\u0924",
             "evil\u3002example", "Gulf Tel: 0112345678", "Metadata:1")


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def render(language="en", **overrides):
    params = {**PARAMS, **overrides.pop("params", {})}
    return be.render_invoice_notice_email(language=language, params=params,
                                          branding=overrides.pop("branding", BRAND))


def named(name):
    return {**BRAND, "display_name": {"ar": name, "en": name}}


def with_logo(logo):
    resolved = be.resolve_document_branding(BRAND)
    return mock.patch.object(be, "resolve_document_branding",
                             return_value=dataclasses.replace(resolved, logo=logo))


class _Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.attrs, self.styles, self.elements = [], [], [], []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.elements.append((tag, dict(attrs)))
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


def svg(text):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
            f'<text x="0" y="5">{text}</text></svg>')


class SourcePinning(unittest.TestCase):
    def test_hash_is_sha256_of_the_canonical_source_in_the_contract_format(self):
        schema = json.loads((REPO / "contracts" / "connector-email.schema.json").read_text("utf-8"))
        self.assertEqual(max(version for version, _ in GOLDEN_HASHES), be.TEMPLATE_VERSION)
        for lang in ("ar", "en"):
            digest = hashlib.sha256(be.canonical_source(lang).encode("utf-8")).hexdigest()
            self.assertEqual(be.TEMPLATE_HASHES[lang], f"sha256:{digest}")
            self.assertRegex(be.TEMPLATE_HASHES[lang], schema["$defs"]["hash"]["pattern"])
            self.assertEqual(be.TEMPLATE_HASHES[lang], GOLDEN_HASHES[(be.TEMPLATE_VERSION, lang)])
            out = render(lang)
            self.assertEqual((out.template_id, out.template_version, out.template_hash),
                             (be.TEMPLATE_ID, be.TEMPLATE_VERSION, be.TEMPLATE_HASHES[lang]))
            marker = f"{be.TEMPLATE_ID}/{be.TEMPLATE_VERSION}/{out.template_hash}"
            self.assertIn(f'data-template="{marker}"', out.html)

    def test_template_id_matches_the_send_contract_and_the_marker_is_single_prefixed(self):
        schema = json.loads((REPO / "contracts" / "connector-email.schema.json").read_text("utf-8"))
        self.assertRegex(be.TEMPLATE_ID, schema["$defs"]["ref"]["pattern"])
        self.assertTrue(be.TEMPLATE_ID.startswith("etp_"))
        self.assertFalse(be.TEMPLATE_ID.startswith("etp_etp_"))
        out = render()
        self.assertEqual(out.template_id, be.TEMPLATE_ID)
        self.assertEqual(out.html.count(f'data-template="{be.TEMPLATE_ID}/'), 1)
        self.assertNotIn("etp_etp_", out.html)

    def test_slot_wrappers_and_the_amount_layout_are_in_the_hashed_source(self):
        ar, en = (json.loads(be.canonical_source(lang)) for lang in ("ar", "en"))
        for source in (ar, en):
            self.assertIn("<bdi>$customer_name</bdi>", source["html"])
            self.assertIn("<bdi>$brand_name</bdi>", source["html"])
            self.assertIn('<bdi dir="ltr">$invoice_number</bdi>', source["html"])
            self.assertIn('<bdi dir="ltr">$amount $currency</bdi>', source["html"])
        self.assertIn("\u2068$invoice_number\u2069", ar["text"])
        self.assertIn("\u2068$amount $currency\u2069", ar["text"])
        self.assertIn("$amount $currency", en["text"])
        self.assertNotIn("\u2068", en["text"])

    def test_sources_have_no_literal_invisible_characters(self):
        catalogues = [email_copy.catalogue_path(name) for name in (be.CATALOGUE_ID, *DOCUMENTS)]
        for path in (Path(be.__file__), Path(bd.__file__), Path(__file__),
                     Path(email_copy.__file__), *catalogues):
            text = path.read_text(encoding="utf-8")
            hidden = [hex(ord(c)) for c in text if unicodedata.category(c) in ("Cf", "Zl", "Zp", "Co")]
            self.assertEqual(hidden, [], path.name)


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

    def test_free_text_slots_refuse_links_and_web_addresses(self):
        for slot in FREE_TEXT:
            for link in LINKS:
                with self.assertRaises(be.EmailTemplateError, msg=(slot, link)):
                    render(params={slot: link})
            for text in NOT_LINKS:
                self.assertIn(html.escape(text), render(params={slot: text}).html)
        for split in ("w\u200cww.evil.example", "ht\u200dtps://evil", "pay\u200c@evil.example"):
            with self.assertRaises(be.EmailTemplateError, msg=repr(split)):
                render(params={"customer_name": split})

    def test_due_date_before_the_issue_date_is_refused(self):
        with self.assertRaisesRegex(be.EmailTemplateError,
                                    "due_date must not be before issue_date"):
            render(params={"issue_date": "2026-12-31", "due_date": "2026-01-01"})
        with self.assertRaises(be.EmailTemplateError):
            render(params={"issue_date": "2026-12-02", "due_date": "2026-12-01"})
        for due in ("2026-12-01", "2026-12-02"):  # the same day and later are fine
            self.assertTrue(render(params={"issue_date": "2026-12-01", "due_date": due}).html)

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

    def test_invisible_and_unassigned_characters_are_refused_inside_every_slot(self):
        for slot in PARAMS:
            for ch in HIDDEN + REFUSED_CHARS:
                value = PARAMS[slot][:2] + ch + PARAMS[slot][2:]
                with self.assertRaises(be.EmailTemplateError, msg=(slot, repr(ch))):
                    render("ar", params={slot: value})
        for blank in ("\u3164\u3164", "\u200c", " \u200d ", "\u115f", "\u2800"):
            with self.assertRaises(be.EmailTemplateError, msg=repr(blank)):
                render(params={"customer_name": blank})

    def test_joiners_are_kept_in_names_only(self):
        out = render("ar", params={"customer_name": "Gulf\u200cTrading"},
                     branding=named("Oasis\u200dStore"))
        for part in (out.html, out.text):
            self.assertIn("Gulf\u200cTrading", part)
            self.assertIn("Oasis\u200dStore", part)
        with self.assertRaises(be.EmailTemplateError):
            render(params={"invoice_number": "INV\u200c42"})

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


class DisplayName(unittest.TestCase):
    def test_display_name_is_escaped_in_the_title_and_the_body(self):
        for lang in ("ar", "en"):
            for payload in PAYLOADS + ("</title><script>x</script>",):
                out = render(lang, branding=named(payload))
                parsed = parse(out.html)
                self.assertNotIn("script", parsed.tags, (lang, payload))
                self.assertEqual(parsed.tags.count("title"), 1)
                self.assertFalse([a for a in parsed.attrs if a.startswith("on")])
                self.assertEqual(parsed.tags.count("img"), 0)
                self.assertIn(payload, out.subject)
                self.assertIn(f"<title>{html.escape(out.subject, quote=True)}</title>", out.html)
                self.assertIn(f"<bdi>{html.escape(payload, quote=True)}</bdi>", out.html)

    def test_display_name_refuses_control_invisible_and_bidi_characters(self):
        only_ours = ("\u200e", "\u200f", "\u061c", "\u2028", "\u2029") + HIDDEN
        for lang in ("ar", "en"):
            for ch in REFUSED_CHARS + HIDDEN:
                expected = be.EmailTemplateError if ch in only_ours else (
                    be.EmailTemplateError, BrandingError)
                with self.assertRaises(expected, msg=(lang, repr(ch))):
                    render(lang, branding=named(f"Oasis{ch}Store"))


class EngineInvisible(unittest.TestCase):
    def test_no_engine_names_in_any_part_and_an_engine_name_in_data_is_refused(self):
        for lang in ("ar", "en"):
            out = render(lang)
            for part in (out.subject, out.html, out.text):
                self.assertIsNone(re.search(r"frappe|erpnext", part, re.IGNORECASE))
        with self.assertRaises(be.EmailTemplateError):
            render(params={"customer_name": "ERPNext Partners"})
        self.assertNotIn("import frappe", Path(be.__file__).read_text(encoding="utf-8"))

    def test_engine_words_in_names_stay_refused_decision_5a(self):
        # Partner decision 5 A (2026-12-16): kept for the first version, revisit before sending.
        for name in ("Caf\u00e9 Frapp\u00e9", "Frappe House Cafe"):
            with self.assertRaises(be.EmailTemplateError, msg=name):
                render(params={"customer_name": name})

    def test_engine_word_error_names_the_slot_and_says_what_to_change(self):
        for slot in FREE_TEXT:
            with self.assertRaises(be.EmailTemplateError) as ctx:
                render(params={slot: "Caf\u00e9 Frapp\u00e9"})
            message = str(ctx.exception)
            self.assertIn(f"{slot} contains a reserved word", message)
            self.assertIn("remove it or send this email another way", message)
            self.assertNotIn("Frapp", message)
            self.assertNotIn("ADR-0016", message)
        for lang in ("ar", "en"):
            with self.assertRaisesRegex(be.EmailTemplateError, "display_name contains a reserved"):
                render(lang, branding=named("ERPNext Co"))

    def test_engine_name_hidden_by_joiners_width_or_marks_is_refused(self):
        for name in ("ERP\u200cNext Partners", "Fr\u200dappe House", "Frap\u0301pe House",
                     "\uff25\uff32\uff30\uff2e\uff45\uff58\uff54"):
            with self.assertRaises(be.EmailTemplateError, msg=repr(name)):
                render(params={"customer_name": name})
            with self.assertRaises(be.EmailTemplateError, msg=repr(name)):
                render("ar", branding=named(name[:20]))

    def test_each_rendered_part_is_scanned_on_its_own(self):
        for lang in ("ar", "en"):
            source = be._SOURCES[lang]
            for patch in ({"subject": "Frappe " + source["subject"],
                           "html": source["html"].replace("$title", "x")},
                          {"html": source["html"].replace("</body>", "ERPNext</body>")},
                          {"text": source["text"] + "ERP\u200cNext"}):
                # Re-pinned, so it is the engine-name scan that refuses, not the hash check.
                pinned = {lang: be._hash({**source, **patch})}
                with mock.patch.dict(source, patch), mock.patch.dict(be.TEMPLATE_HASHES, pinned):
                    with self.assertRaisesRegex(be.EmailTemplateError, "names the engine",
                                                msg=(lang, sorted(patch))):
                        render(lang)

    def test_a_source_changed_after_pinning_is_refused(self):
        cases = {"invoice_notice": (be._SOURCES, be.render_invoice_notice_email, PARAMS),
                 "payment_reminder": (bd.PAYMENT_REMINDER.sources,
                                      bd.render_payment_reminder_email, PARAMS),
                 **{name: (template.sources, renderer, params)
                    for name, (template, renderer, params) in DOCUMENTS.items()}}
        for name, (sources, renderer, params) in cases.items():
            for lang in ("ar", "en"):
                source = sources[lang]
                for part in ("subject", "html", "text", "logo"):
                    with mock.patch.dict(source, {part: source[part] + " "}):
                        with self.assertRaisesRegex(be.EmailTemplateError,
                                                    "does not match its pinned hash",
                                                    msg=(name, lang, part)):
                            renderer(language=lang, params=params, branding=BRAND)

    def test_base64_logo_that_spells_an_engine_name_is_not_refused(self):
        logo = SanitizedLogo("data:image/png;base64,QUFBFrappeQUFB", "image/png", "0" * 64)
        with with_logo(logo):
            self.assertIn("FrappeQUFB", render().html)

    def test_svg_logo_text_that_names_the_engine_is_refused(self):
        for text in ("ERPNext", "ERP\u200bNext", "<tspan>Frap</tspan><tspan>pe</tspan>"):
            with self.assertRaises(be.EmailTemplateError, msg=text):
                render(branding={**BRAND, "logo": svg(text)})
        out = render(branding={**BRAND, "logo": svg("Oasis")})
        self.assertEqual(parse(out.html).tags.count("img"), 1)

    # Eldon line-by-line item 8/14 (Option B): the display name is the subject's only free text.
    def test_display_name_encoded_word_is_refused(self):
        for lang in ("ar", "en"):
            for name in ("=?utf-8?q?=45RPNext?=", "Oasis =?utf-8?b?RVJQ?=", "a=?b",
                         "Oasis ＝？Store", "Oasis =́?Store"):
                with self.assertRaisesRegex(be.EmailTemplateError,
                                            "display_name must not contain an encoded word",
                                            msg=(lang, name)):
                    render(lang, branding=named(name))

    def test_display_name_link_is_refused(self):
        for lang in ("ar", "en"):
            for name in ("https://evil.example", "www.evil.example", "pay@evil.example",
                         "10.0.0.1", "//evil.example", "ｗｗｗ．evil．example"):
                with self.assertRaisesRegex(be.EmailTemplateError,
                                            "display_name must not contain a link or web address",
                                            msg=(lang, name)):
                    render(lang, branding=named(name))

    def test_normal_display_names_still_pass_the_subject_checks(self):
        for lang in ("ar", "en"):
            out = render(lang)
            self.assertIn("متجر الواحة" if lang == "ar" else "Oasis Store", out.subject)
            for name in ("noon.com", "Dr.Ahmed Clinic", "Oasis Trading W.L.L.", "Q&A? Co = Ltd",
                         "م.خالد"):
                self.assertIn(name, render(lang, branding=named(name)).subject)


def catalogue():
    return copy.deepcopy(email_copy.load_catalogue(be.CATALOGUE_ID))


class Catalogue(unittest.TestCase):
    def test_copy_comes_from_the_catalogue_and_a_copy_edit_changes_the_hash(self):
        data = catalogue()
        for lang in ("ar", "en"):
            out = render(lang)
            self.assertIn(data["strings"]["intro"][lang], out.html)
            self.assertIn(data["strings"]["closing"][lang], out.text)
        data["strings"]["intro"]["en"] += " Thank you."
        sources, _ = be._build(data)
        edited = json.dumps(sources["en"], sort_keys=True, ensure_ascii=False,
                            separators=(",", ":")).encode("utf-8")
        self.assertNotEqual("sha256:" + hashlib.sha256(edited).hexdigest(),
                            GOLDEN_HASHES[(be.TEMPLATE_VERSION, "en")])

    def test_a_malformed_or_unsafe_catalogue_is_refused(self):
        def edit(path, value):
            def apply(data):
                *head, last = path
                target = data
                for key in head:
                    target = target[key]
                if value is KeyError:
                    del target[last]
                else:
                    target[last] = value
            return apply
        s = ("strings",)
        cases = [edit(("extra",), 1), edit(("template_id",), "receipt"),
                 edit(s + ("intro",), KeyError), edit(s + ("footer",), {"ar": "x", "en": "x",
                                                                         "reviewed": False}),
                 edit(s + ("intro", "reviewed"), KeyError),
                 edit(s + ("intro", "reviewed"), "false"),
                 edit(s + ("intro", "reviewed"), 0), edit(s + ("intro", "en"), "  "),
                 edit(s + ("intro", "ar"), 7), edit(s + ("intro", "en"), "Pay $amount now"),
                 edit(s + ("subject", "en"), "Invoice for $customer_name"),
                 edit(s + ("intro", "en"), "Logo $logo"), edit(s + ("intro", "en"), "Cost $$5"),
                 edit(s + ("subject", "en"), "From ${brand_name}"),
                 edit(s + ("intro", "en"), "See <b>this</b>"),
                 edit(s + ("intro", "en"), "Visit www.example.com"),
                 edit(s + ("intro", "ar"), "Frappe"), edit(s + ("intro", "en"), "Hi\u200b there"),
                 edit(s + ("intro", "en"), "Hi\u2800 there")]
        for case in cases:
            data = catalogue()
            case(data)
            with self.assertRaises((email_copy.EmailCopyError, be.EmailTemplateError)):
                be._build(data)
        self.assertEqual(be._build(catalogue())[0], be._SOURCES)

    def test_the_arabic_gate_follows_the_reviewed_flags(self):
        self.assertEqual(be._UNREVIEWED_ARABIC, frozenset(be._COPY_KEYS))
        data = catalogue()
        for entry in data["strings"].values():
            entry["reviewed"] = True
        _, none_left = be._build(data)
        data["strings"]["intro"]["reviewed"] = False
        _, one_left = be._build(data)
        self.assertEqual((none_left, one_left), (frozenset(), frozenset({"intro"})))
        with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "prod"}):
            with mock.patch.object(be, "_UNREVIEWED_ARABIC", none_left):
                self.assertTrue(render("ar").html)
            with mock.patch.object(be, "_UNREVIEWED_ARABIC", one_left):
                with self.assertRaises(UnreviewedArabicLabelError):
                    render("ar")


# The quote and the payment receipt: name -> (pinned template, renderer, params). Same pipeline
# as the invoice notice, so these prove the wiring of each layout and what differs from the notice.
DOCUMENTS = {
    "quote": (bd.QUOTE, bd.render_quote_email, {
        "customer_name": "Gulf Trading Co", "quote_number": "QTN-2026-0007",
        "issue_date": "2026-12-01", "valid_until": "2026-12-15", "amount": "1,150.00",
        "currency": "SAR"}),
    "payment_receipt": (bd.PAYMENT_RECEIPT, bd.render_payment_receipt_email, {
        "customer_name": "Gulf Trading Co", "receipt_number": "PAY-2026-0011",
        "payment_date": "2026-12-03", "amount": "575.00", "currency": "AED"}),
}
# Keyed like GOLDEN_HASHES: (version, language) per template; append-only once merged.
DOCUMENT_HASHES = {
    "quote": {
        (1, "ar"): "sha256:244fbe804729eeb36e30423daa1fcc92a231e6872ddfa2ad2b8c1642d719425c",
        (1, "en"): "sha256:62d75958c01c53fd9ce209f4c33e4cf6156c2580f9fa09a4e6d267a3e8ac8fd8",
    },
    "payment_receipt": {
        (1, "ar"): "sha256:05259a66e60f733c6a95ed8db8a57acbfafe0df32c1559eb54e1c13def413b1e",
        (1, "en"): "sha256:952c271dc580fcd9144c5da1f85acb6ca1a43b00b7bdd56d01fdf77cfd36d659",
    },
}


def send(name, language="en", params=None, branding=BRAND):
    _, renderer, base = DOCUMENTS[name]
    return renderer(language=language, params={**base, **(params or {})}, branding=branding)


class QuoteAndReceipt(unittest.TestCase):
    def test_each_template_is_pinned_and_marked(self):
        schema = json.loads((REPO / "contracts" / "connector-email.schema.json").read_text("utf-8"))
        for name, (template, _, _) in DOCUMENTS.items():
            version = template.layout.version
            self.assertEqual(max(v for v, _ in DOCUMENT_HASHES[name]), version)
            for lang in ("ar", "en"):
                out = send(name, lang)
                digest = hashlib.sha256(template.canonical_source(lang).encode()).hexdigest()
                self.assertEqual(out.template_hash, f"sha256:{digest}")
                self.assertEqual(out.template_hash, DOCUMENT_HASHES[name][(version, lang)])
                self.assertEqual((out.template_id, out.template_version), (f"etp_{name}", version))
                self.assertRegex(out.template_id, schema["$defs"]["ref"]["pattern"])
                self.assertIn(f'data-template="etp_{name}/{version}/{out.template_hash}"', out.html)

    def test_both_languages_show_every_value_isolated(self):
        for name, (_, _, params) in DOCUMENTS.items():
            ar, en = send(name, "ar"), send(name, "en")
            self.assertEqual(parse(ar.html).tags, parse(en.html).tags)
            self.assertIn('<html lang="ar" dir="rtl"', ar.html)
            self.assertIn('<html lang="en" dir="ltr"', en.html)
            for out in (ar, en):
                for value in params.values():
                    self.assertIn(value, out.html)
                    self.assertIn(value, out.text)
                    self.assertNotIn(value, out.subject)
                self.assertNotIn("$", out.html + out.text + out.subject)
            number = params[next(key for key in params if key.endswith("_number"))]
            self.assertIn(f'<bdi dir="ltr">{number}</bdi>', ar.html)
            self.assertIn(f"\u2068{number}\u2069", ar.text)
            self.assertIn(f'<bdi dir="ltr">{params["amount"]} {params["currency"]}</bdi>', ar.html)
            # customer, brand and each table row
            rows = parse(ar.html).tags.count("th")
            self.assertEqual(ar.text.count("\u2068"), rows + 2)

    def test_bad_input_is_refused_as_in_the_invoice_notice(self):
        for name, (_, renderer, params) in DOCUMENTS.items():
            for slot in params:
                missing = {key: value for key, value in params.items() if key != slot}
                with self.assertRaises(be.EmailTemplateError, msg=(name, slot)):
                    renderer(language="en", params=missing, branding=BRAND)
                for bad in (None, "", 42, params[slot] + "\n", params[slot][:2] + "\u200b"
                            + params[slot][2:], params[slot] + "\u202e"):
                    with self.assertRaises(be.EmailTemplateError, msg=(name, slot, repr(bad))):
                        send(name, params={slot: bad})
            for slot in (key for key in params if key.endswith(("_name", "_number"))):
                for bad in ("https://evil.example/pay", "ERP\u200cNext Co", "x" * 141):
                    with self.assertRaises(be.EmailTemplateError, msg=(name, slot, bad)):
                        send(name, params={slot: bad})
                out = send(name, params={slot: PAYLOADS[0]})
                self.assertNotIn("script", parse(out.html).tags)
            for slot, bad in (("amount", "-5.00"), ("currency", "sar")):
                with self.assertRaises(be.EmailTemplateError, msg=(name, slot)):
                    send(name, params={slot: bad})
            for slot in (key for key in params if key in ("issue_date", "valid_until",
                                                          "payment_date")):
                for bad in ("2026-02-30", "01/12/2026"):
                    with self.assertRaises(be.EmailTemplateError, msg=(name, slot, bad)):
                        send(name, params={slot: bad})
            for extra in ({"subject": "Pay now"}, {"due_date": "2026-12-31"}):
                with self.assertRaisesRegex(be.EmailTemplateError, "unknown slots"):
                    send(name, params=extra)
            for display in ("=?utf-8?q?x?=", "www.evil.example", "ERPNext Co"):
                with self.assertRaises(be.EmailTemplateError, msg=(name, display)):
                    send(name, branding=named(display))
            for language in ("fr", ["en"], None):
                with self.assertRaises(be.EmailTemplateError, msg=(name, language)):
                    send(name, language)
            with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "prod"}):
                self.assertTrue(send(name, "en").html)
                with self.assertRaises(UnreviewedArabicLabelError):
                    send(name, "ar")

    def test_a_quote_cannot_expire_before_it_is_dated(self):
        with self.assertRaisesRegex(be.EmailTemplateError,
                                    "valid_until must not be before issue_date"):
            send("quote", params={"valid_until": "2026-11-30"})
        self.assertTrue(send("quote", params={"valid_until": "2026-12-01"}).html)

    def test_a_receipt_for_nothing_is_refused(self):
        for zero in ("0", "0.00", "0,000.000"):
            with self.assertRaisesRegex(be.EmailTemplateError, "amount must be more than zero"):
                send("payment_receipt", params={"amount": zero})
        for small in ("0.01", "10"):
            self.assertIn(small, send("payment_receipt", params={"amount": small}).html)

    def test_a_quote_for_nothing_is_allowed_as_a_free_offer(self):
        for lang in ("ar", "en"):
            self.assertIn("0.00", send("quote", lang, params={"amount": "0.00"}).html)

    def test_the_quote_uses_the_printed_quotations_terms(self):
        strings = email_copy.load_catalogue("quote")["strings"]
        for key, printed in (("quote_number", "quote_number"), ("issue_date", "issue_date"),
                             ("valid_until", "valid_until"), ("amount", "grand_total")):
            arabic, english = ALL_LABELS[printed]
            self.assertEqual(strings[key]["ar"], arabic, key)
            self.assertEqual(strings[key]["en"].lower(), english.lower(), key)

    def test_each_template_follows_its_own_arabic_review_flags(self):
        for name, (template, _, params) in DOCUMENTS.items():
            data = copy.deepcopy(email_copy.load_catalogue(name))
            for entry in data["strings"].values():
                entry["reviewed"] = True
            sources, unreviewed = be._build(data, template.layout)
            reviewed = be.PinnedTemplate(template.layout, sources, unreviewed, be._hashes(sources))
            with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "prod"}):
                # Reviewed, while the invoice notice is not: it renders.
                self.assertTrue(be._UNREVIEWED_ARABIC)
                out = be.render_pinned(reviewed, language="ar", params=params, branding=BRAND)
                self.assertTrue(out.html, name)
                # Not reviewed, even once the invoice notice is: refused.
                with mock.patch.object(be, "_UNREVIEWED_ARABIC", frozenset()):
                    with self.assertRaises(UnreviewedArabicLabelError, msg=name):
                        send(name, "ar")

    def test_unsafe_copy_is_refused_in_each_templates_catalogue(self):
        for name, (template, _, _) in DOCUMENTS.items():
            for bad in ("See <b>this</b>", "Visit www.example.com", "Frappe", "Hi\u200b there"):
                for lang in ("ar", "en"):
                    data = copy.deepcopy(email_copy.load_catalogue(name))
                    data["strings"]["intro"][lang] = bad
                    with self.assertRaisesRegex(be.EmailTemplateError, "not plain, safe text",
                                                msg=(name, lang, bad)):
                        be._build(data, template.layout)

    def test_the_engine_scan_covers_each_template_and_its_svg_logo(self):
        for name, (template, _, _) in DOCUMENTS.items():
            for lang in ("ar", "en"):
                with self.assertRaisesRegex(be.EmailTemplateError, "names the engine",
                                            msg=(name, lang)):
                    send(name, lang, branding={**BRAND, "logo": svg("ERPNext")})
                source = template.sources[lang]
                for part in ("subject", "html", "text"):
                    patch = {part: source[part] + " ERPNext"}
                    pinned = {lang: be._hash({**source, **patch})}
                    with mock.patch.dict(source, patch), mock.patch.dict(template.hashes, pinned):
                        with self.assertRaisesRegex(be.EmailTemplateError, "names the engine",
                                                    msg=(name, lang, part)):
                            send(name, lang)

    def test_an_engine_word_in_a_name_or_number_names_the_slot(self):
        for name, (_, _, params) in DOCUMENTS.items():
            for slot in (key for key in params if key.endswith(("_name", "_number"))):
                with self.assertRaisesRegex(be.EmailTemplateError, f"{slot} contains a reserved",
                                            msg=(name, slot)):
                    send(name, params={slot: "ERPNext Co"})

    def test_document_numbers_stop_at_64_characters(self):
        for name, (_, _, params) in DOCUMENTS.items():
            slot = next(key for key in params if key.endswith("_number"))
            self.assertIn("7" * 64, send(name, params={slot: "7" * 64}).html)
            with self.assertRaisesRegex(be.EmailTemplateError,
                                        f"{slot} must be 64 characters or fewer"):
                send(name, params={slot: "7" * 65})

    def test_neither_email_calls_itself_an_invoice(self):
        quote = email_copy.load_catalogue("quote")["strings"]
        receipt = email_copy.load_catalogue("payment_receipt")["strings"]
        note = quote["not_tax_document"]
        for words in ("not an invoice", "not a tax document"):
            self.assertIn(words, note["en"])
        for words in ("ليس فاتورة", "وليس مستنداً ضريبياً"):
            self.assertIn(words, note["ar"])
        for key, entry in [*quote.items(), *receipt.items()]:
            if key != "not_tax_document":
                self.assertNotIn("invoice", entry["en"].lower(), key)
                self.assertNotIn("فاتورة", entry["ar"], key)
        for lang in ("ar", "en"):
            out = send("quote", lang)
            for part in (out.html, out.text):
                self.assertIn(quote["not_tax_document"][lang], part)


class LayoutValidation(unittest.TestCase):
    def test_a_layout_that_would_skip_a_check_is_refused_when_built(self):
        good = bd.QUOTE.layout
        without_currency = {k: v for k, v in good.slots.items() if k != "currency"}
        cases = (
            ({"rows": good.rows[1:]}, "must be a row"),
            ({"rows": (*good.rows, "currency")}, "must be a row"),
            ({"dates": ("issue_date",)}, "dates must list every date slot"),
            ({"dates": ()}, "dates must list every date slot"),
            ({"dates": (*good.dates, "quote_number")}, "dates must list every date slot"),
            ({"slots": {**good.slots, "paid_on": be.DATE}, "rows": (*good.rows, "paid_on"),
              "dates": (*good.dates, "paid_on")}, "one or two of them"),
            ({"slots": without_currency}, "amount and currency go together"),
            ({"slots": {k: v for k, v in good.slots.items() if k != "amount"},
              "rows": good.rows[:-1]}, "amount and currency go together"),
            ({"slots": {k: v for k, v in without_currency.items() if k != "amount"},
              "rows": good.rows[:-1], "positive_amount": True}, "needs an amount slot"),
        )
        for changes, message in cases:
            with self.assertRaisesRegex(be.EmailTemplateError, message, msg=sorted(changes)):
                dataclasses.replace(good, **changes)

    def test_dates_must_follow_the_order_of_their_slots(self):
        good = bd.QUOTE.layout
        with self.assertRaisesRegex(be.EmailTemplateError, "dates must follow the order"):
            dataclasses.replace(good, dates=good.dates[::-1])
        for dup in (("issue_date", "issue_date"), ("valid_until", "valid_until")):
            with self.assertRaises(be.EmailTemplateError, msg=dup):
                dataclasses.replace(good, dates=dup)
        receipt = bd.PAYMENT_RECEIPT.layout  # one date: nothing to order, the duplicate is refused
        with self.assertRaises(be.EmailTemplateError):
            dataclasses.replace(receipt, dates=("payment_date", "payment_date"))
        # the same slots, the later one listed first in ``slots``, is a different, valid order
        flipped = {**{k: v for k, v in good.slots.items() if k not in good.dates},
                   "valid_until": be.DATE, "issue_date": be.DATE}
        self.assertTrue(dataclasses.replace(good, slots=flipped,
                                            dates=("valid_until", "issue_date")))


# Each pinned layout: (layout, renderer, a good set of params).
ALL_LAYOUTS = {
    "invoice_notice": (be._INVOICE_NOTICE, be.render_invoice_notice_email, PARAMS),
    **{name: (tpl.layout, renderer, base) for name, (tpl, renderer, base) in DOCUMENTS.items()},
    "payment_reminder": (bd.PAYMENT_REMINDER.layout, bd.render_payment_reminder_email, PARAMS),
}


class EveryLayoutRefusesWrongDateOrder(unittest.TestCase):
    def test_the_later_date_set_before_the_earlier_is_refused_in_every_layout(self):
        two_dates = 0
        for name, (layout, renderer, base) in ALL_LAYOUTS.items():
            earlier, later = layout.dates[0], layout.dates[-1]
            if len(layout.dates) == 1:
                # One date: there is no pair to put the wrong way round. A second date added to
                # a layout must make this fail, so that it gets its own case here.
                self.assertEqual(layout.dates, ("payment_date",), name)
                continue
            two_dates += 1
            params = {**base, earlier: "2026-12-10", later: "2026-12-09"}
            for lang in ("ar", "en"):
                with self.assertRaisesRegex(be.EmailTemplateError,
                                            f"{later} must not be before {earlier}", msg=name):
                    renderer(language=lang, params=params, branding=BRAND)
            params = {**base, earlier: "2026-12-10", later: "2026-12-10"}  # the same day is fine
            self.assertTrue(renderer(language="en", params=params, branding=BRAND).html)
        self.assertEqual(two_dates, 3)


class ReservedSlotNames(unittest.TestCase):
    def layout_with(self, name):
        good = bd.QUOTE.layout
        return dataclasses.replace(good, slots={**good.slots, name: be.NAME},
                                   rows=(*good.rows, name))

    def test_a_slot_named_like_something_the_template_uses_is_refused(self):
        for name in ("primary", "align", "dir", "lang", "title", "logo", "marker", "font", "text",
                     "panel", "surface", "brand_name", "rows", "notes", "heading_font", "subject",
                     "v", "greeting", "intro", "closing", "l_greeting", "l_intro", "l_anything"):
            with self.assertRaisesRegex(be.EmailTemplateError, "used by the template itself",
                                        msg=name):
                self.layout_with(name)

    def test_a_slot_named_like_a_note_of_its_own_layout_is_refused(self):
        self.assertEqual(bd.QUOTE.layout.notes, ("not_tax_document",))
        for name in bd.QUOTE.layout.notes:
            with self.assertRaisesRegex(be.EmailTemplateError, "used by the template itself",
                                        msg=name):
                self.layout_with(name)

    def test_an_ordinary_new_slot_is_still_allowed(self):
        self.assertTrue(self.layout_with("reference"))

    def test_a_placeholder_added_to_the_template_is_covered_without_editing_a_list(self):
        self.assertTrue(self.layout_with("footer_note"))
        with mock.patch.object(be, "_HTML", be._HTML.replace("</body>", "$footer_note</body>")):
            with self.assertRaisesRegex(be.EmailTemplateError, "used by the template itself"):
                self.layout_with("footer_note")
        with mock.patch.object(be, "_TEXT", be._TEXT + "$text_tail\n"):
            with self.assertRaisesRegex(be.EmailTemplateError, "used by the template itself"):
                self.layout_with("text_tail")

    def test_every_placeholder_of_every_template_string_is_reserved(self):
        for text in (be._HTML, be._TEXT, be._LOGO):
            for name in be.Template(text).get_identifiers():
                with self.assertRaises(be.EmailTemplateError, msg=name):
                    self.layout_with(name)


class AmountFollowsTheCurrency(unittest.TestCase):
    def amount(self, name, amount, currency):
        layout, renderer, base = ALL_LAYOUTS[name]
        return renderer(language="en", branding=BRAND,
                        params={**base, "amount": amount, "currency": currency})

    def test_a_fraction_has_exactly_the_places_of_its_currency(self):
        for name in ALL_LAYOUTS:
            for amount, currency in (("1,150.00", "SAR"), ("1150", "AED"), ("12.50", "EGP"),
                                     ("1,150.000", "KWD"), ("0.001", "KWD"), ("5", "QAR")):
                out = self.amount(name, amount, currency)
                self.assertIn(f"{amount} {currency}", out.text, (name, amount, currency))
            for amount, currency in (("1150.0", "SAR"), ("1,150.5", "SAR"), ("1,150.000", "SAR"),
                                     ("0.001", "AED"), ("1,150.00", "KWD"), ("12.5", "KWD"),
                                     ("1.234", "EGP")):
                with self.assertRaisesRegex(be.EmailTemplateError, "amount .* decimal places",
                                            msg=(name, amount, currency)):
                    self.amount(name, amount, currency)

    def test_a_currency_without_known_places_is_refused_and_not_echoed(self):
        with self.assertRaises(be.EmailTemplateError) as caught:
            self.amount("invoice_notice", "10.00", "XYZ")
        self.assertIn("currency", str(caught.exception))
        self.assertNotIn("XYZ", str(caught.exception))
        for amount, currency in (("1150.0", "SAR"), ("1150.000", "SAR")):
            with self.assertRaises(be.EmailTemplateError) as caught:
                self.amount("invoice_notice", amount, currency)
            self.assertNotIn(currency, str(caught.exception))
            self.assertNotIn(amount, str(caught.exception))

    def test_a_currency_with_no_minor_unit_takes_no_fraction(self):
        with mock.patch.object(be, "CURRENCY_PLACES", {"JPY": 0}):
            self.assertIn("1,150 JPY", self.amount("invoice_notice", "1,150", "JPY").text)
            for bad in ("1,150.0", "1,150.00"):
                with self.assertRaisesRegex(be.EmailTemplateError, "decimal places"):
                    self.amount("invoice_notice", bad, "JPY")

    def test_the_table_is_the_documents_not_a_second_one(self):
        from change_engine.print_formats import document_reconciliation
        self.assertIs(be.CURRENCY_PLACES, document_reconciliation.CURRENCY_PLACES)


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
        for path in (be.__file__, bd.__file__):
            source = Path(path).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", source), path)
            self.assertIsNone(re.search(r"font-family:\s*[^$\s]", source), path)

    def test_primary_goes_through_the_contrast_guardrail(self):
        light = {**BRAND, "primary": "#7fb3ff"}
        out = render(branding=light)
        self.assertNotIn("#7fb3ff", out.html)
        self.assertIn(be.resolve_document_branding(light).primary_color, out.html)
        with self.assertRaises(BrandingError):
            render(branding={**BRAND, "primary": "#7fb3ff", "contrast_policy": "reject"})
        for name in DOCUMENTS:
            out = send(name, branding=light)
            self.assertNotIn("#7fb3ff", out.html, name)
            self.assertIn(be.resolve_document_branding(light).primary_color, out.html, name)
            with self.assertRaises(BrandingError, msg=name):
                send(name, branding={**light, "contrast_policy": "reject"})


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

    def test_arabic_text_part_isolates_every_value(self):
        ar = render("ar", params={"invoice_number": "2026-0042"})
        for value in ("2026-0042", "2026-12-01", "2026-12-31", "1,150.00 SAR", "Gulf Trading Co",
                      "متجر الواحة"):
            self.assertIn(f"\u2068{value}\u2069", ar.text)
        self.assertEqual(ar.text.count("\u2068"), 6)
        self.assertEqual(ar.text.count("\u2069"), 6)
        self.assertFalse(set(render("en").text) & {"\u2068", "\u2069"})

    def test_detail_rows_are_a_data_table_with_row_headers(self):
        for lang in ("ar", "en"):
            elements = parse(render(lang).html).elements
            headers = [attrs for tag, attrs in elements if tag == "th"]
            self.assertEqual(len(headers), 4)
            self.assertTrue(all(attrs.get("scope") == "row" for attrs in headers))
            self.assertFalse([tag for tag, attrs in elements if "role" in attrs])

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

    def test_logo_uri_is_escaped_even_if_a_quote_reached_it(self):
        logo = SanitizedLogo('data:image/png;base64,AA" onerror="alert(1)', "image/png", "0" * 64)
        with with_logo(logo):
            self.assertFalse([a for a in parse(render().html).attrs if a.startswith("on")])


if __name__ == "__main__":
    unittest.main()
