"""ERP-030: the ERP-007 and ERP-016 document labels come from the i18n catalogue.

The move must not change one byte of a printed document. The hashes below were taken from the
code before the move (origin/main 2f956559) for every label, in Arabic and in English, and for
the rendered HTML of each document that reads them; every document is bilingual, so each HTML
hash covers both languages. The renders use the brand token values of that commit, frozen here,
so a token change (docs/brand, another lane) never touches this test. Fixtures come from the
documents' own test modules (this lane): when one of them or a layout changes on purpose, its
render hash here is renewed in that change. A wording edit in the catalogue renews the hashes it
moves, on purpose, in a Tier 3 PR (ADR-0140). A native approval of a ``documents`` label changes
no hash here: it is the flag in the catalogue plus the key's name in ``NATIVE_APPROVED`` below.
The label hashes sort keys (``_language``), so they pin words, not order; the order of the
ungated groups is pinned by the loader (``UNGATED_KEYS``), and what prints is pinned by the
render hashes.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from change_engine.i18n import document_label_catalogue as cat
from change_engine.print_formats import bilingual_tax_invoice as bti
from change_engine.print_formats import document_labels as dl
from change_engine.print_formats import document_tokens as dt
from change_engine.print_formats import render_tax_invoice_html
from change_engine.print_formats.delivery_note import render_branded_delivery_note_html
from change_engine.print_formats.branded_documents import render_branded_uae_plain_invoice_html
from change_engine.tests import test_cmp_046_plain_invoice as t46p
from change_engine.tests import test_cmp_046_uae_tax_invoice as t46
from change_engine.tests import test_erp_007_bilingual_tax_invoice as t7
from change_engine.tests import test_erp_016_branded_templates as t16

_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})
_FALLBACK = '"Geeza Pro", "Noto Naskh Arabic", "Segoe UI", Tahoma, system-ui, sans-serif'
# The light brand tokens at 2f956559 (docs/brand/tokens/tokens.json), in the loader's shape.
FROZEN_TOKENS = {
    "color": {"light": {name: {"hex": value} for name, value in (
        ("surface", "#FFFFFF"), ("background", "#F3F4F6"), ("text", "#12151B"),
        ("primary", "#2443D0"), ("success", "#13795B"), ("warning", "#9E5600"),
        ("danger", "#C21F3A"))}},
    "typography": {"families": {"body": {"family": "Readex Pro", "fallback": _FALLBACK},
                                "heading": {"family": "Cairo", "fallback": _FALLBACK}}},
}


def _sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _language(labels: dict, index: int) -> str:
    flat = {("|".join(k) if isinstance(k, tuple) else k): v[index] for k, v in labels.items()}
    return _sha(json.dumps(flat, ensure_ascii=False, sort_keys=True))


# Name -> (Arabic hash, English hash), from the Python dicts before the move.
LABEL_HASHES = {
    "BILINGUAL_LABELS": ("sha256:54894cb9e08600773cde347ac11f8f71dbe50eb82151ed590122d5667632e146",
                         "sha256:1325d70ff47ae3ac591abcbeaa87986622ab27407c1e2ce07bf8cb2c9faacf08"),
    "_DOC_TITLES": ("sha256:f7af8b40dafcef24f530e3c033c98924b6e3fd69ac8d1f4dedee768dda0b20ed",
                    "sha256:02e9bae701a7c49c548cdbc7cb0690535560168aef4f1a0411b11f9530a769d6"),
    "_VAT_CATEGORY_LABELS": ("sha256:8f1c57224b8e0fee524c4c94ce078e24e195b1db27cdf7576715dbd816251fd3",
                             "sha256:aa6b1e57a9e4bd99b7a6c96ec88a1b877b7653fe98838cab69911576d2ca37ac"),
    # Renewed for the CMP-046 rewording of uae_answers_asked_again (the way out: save the draft, answer, save, post).
    "DOCUMENT_LABELS": ("sha256:46a1417fc14f996d486367b38e3551fa708d99dff42d3276ab7655e34fe7bac8",
                        "sha256:92f88536e8d0f7600aa24b54f687ceb3f66d5ea0c9e8c771004bf07d50d69a1e"),
}
# Hash of the sorted keys of the "documents" group (the 66 labels of 2f956559, the 8 receipt
# labels and the 21 statement labels of ERP-025, the CMP-046 labels, the queued invoice email
# labels of ERP-025, and its slice 8d mail_ready_print and mail_no_way_out, the four note labels of the CMP-046
# notes slice, and the twelve of its line comparison (ADR-0179), and the two of the profit margin answer
# (ADR-0142 point 7), and the eight of the parties copied at posting (point 8), and the two of a company
# without a TRN (card 32, ADR-0183), less the refusal of its plain invoice, and the four of the plain
# invoice page, and the twelve of #1182 fix round 2 (the company TRN that is not the record's, and the
# first VAT mark found), and the fourteen of PR 1186 fix round 1 (the plain page's own words, two draft
# headings and what a posted invoice can still do) less the one they replace, and the two of the plain page's
# line amount and exemption reason (PR 1186 review Low 2), and the two of its line below zero and its price or share
# with more than 2 decimals (PR 1193 review Low 3), and the two posting refusals of ADR-0188 (a rounded total, a
# discount after VAT), and the one naming the answers asked again (ADR-0142 addendum 2): 199 labels).
DOCUMENT_KEYS_HASH = "sha256:1d7843c6e4ad3c2df269ab8e1503ef6508170fdde7ce238aa9b30628e30cdb00"
# "documents" keys a native reader has approved (ADR-0033). Approving one: its flag in the
# catalogue goes to true and its key is named here, in the same PR. Empty, as on main.
NATIVE_APPROVED: frozenset[str] = frozenset()


def _credit_note() -> dict:
    data = t7._sample_neutral_golden_path()
    data.update(transaction_type="credit_note", preceding_invoice_reference="INV-2026-0001",
                amendment_reason="Goods returned")
    return data


def _walk_in() -> dict:
    data = t7._sample_neutral_golden_path()
    data["buyer"] = None  # the party card's own fallback label
    return data


_ALLOCATION = t7.TestLineDiscountAllocation()
RENDERS = {
    "erp007_zatca_standard": lambda: render_tax_invoice_html(t7._sample_zatca_standard()),
    "erp007_neutral": lambda: render_tax_invoice_html(t7._sample_neutral_golden_path(),
                                                      mode="neutral"),
    "erp007_neutral_credit_note": lambda: render_tax_invoice_html(_credit_note(), mode="neutral"),
    "erp007_neutral_walk_in": lambda: render_tax_invoice_html(_walk_in(), mode="neutral"),
    "erp007_zatca_discounted": lambda: render_tax_invoice_html(
        _ALLOCATION._zatca(discount="30.00", totals=("170.00", "25.50", "195.50"))),
    "erp007_neutral_discounted": lambda: render_tax_invoice_html(_ALLOCATION._neutral(),
                                                                 mode="neutral"),
    "erp016_tax": lambda: t16._render("tax"),
    "erp016_neutral": lambda: t16._render("neutral"),
    "erp016_quote": lambda: t16._render("quote"),
    "erp016_po": lambda: t16._render("po"),
    "erp025_delivery_note": lambda: render_branded_delivery_note_html(
        t16._delivery_note_data_with_units()),
    "cmp046_uae": lambda: t46._render(t46._uae_invoice()),
    "cmp046_uae_plain": lambda: render_branded_uae_plain_invoice_html(t46p._plain_payload()),
}
RENDER_HASHES = {
    "erp007_zatca_standard": "sha256:790f44c4037e7a7eeac11a880ff7e590a9018c3762132704b1779823e1504f46",
    "erp007_neutral": "sha256:b0e00be4b1f2c75921f59c13ef1efbffbb871eaf9c32e58beaab689c271968c9",
    "erp007_neutral_credit_note": "sha256:9e409eda2bdca30930ce9d9f51f456a1d20564a76f541764e2e78f2909465522",
    "erp007_neutral_walk_in": "sha256:b28210f21c9875b5389b580a7a57b1c24b4a88be6bb0244ce6fe8bccc90a8d6c",
    "erp007_zatca_discounted": "sha256:1eac66e24993b4b74b476c4548e1c9e6616f767b7056f4cfb09551ad3f82a49b",
    "erp007_neutral_discounted": "sha256:c7a7ba5f7c24c758610edb71fbe8b810ae4b226028c3ba5eab718ea8611db287",
    "erp016_tax": "sha256:57c056fb4fadec8476547d558f50b167270701be3bfaed26c219169728ef59f0",
    "erp016_neutral": "sha256:8a8184ea4f0a240f45ae8ad4140c225679628e3a0a8ae1ddf9e97974dcab1b1f",
    "erp016_quote": "sha256:a08280d0c5e9aca141834cff45e4b6c2587aa196f430e22962aba030c2472bb0",
    "erp016_po": "sha256:e849bda31c60653e09b0a970f161ee3ae773178f60ab2f4c8b6a8744d915bcc2",
    "erp025_delivery_note": "sha256:4d2661e804d1eb62fba8efa680fd0a5dd76f24136e83cc1ebf01d1f33b618d7a",
    "cmp046_uae": "sha256:9eac9746c7b5bdb498e2f526778c21e7148bac94f6250a57b9ef4dcd88a57854",
    "cmp046_uae_plain": "sha256:4e254d423a6b12fb0c9e5917662865d89bc1564f10f9d3ece5afdd87d72560bc",
}


class TestTheMoveChangesNoByte(unittest.TestCase):
    def test_every_label_is_the_same_in_arabic_and_english(self):
        current = {"BILINGUAL_LABELS": bti.BILINGUAL_LABELS, "_DOC_TITLES": bti._DOC_TITLES,
                   "_VAT_CATEGORY_LABELS": bti._VAT_CATEGORY_LABELS,
                   "DOCUMENT_LABELS": dl.DOCUMENT_LABELS}
        for name, (arabic, english) in LABEL_HASHES.items():
            with self.subTest(name):
                self.assertEqual(_language(current[name], 0), arabic)
                self.assertEqual(_language(current[name], 1), english)

    def test_the_same_labels_wait_for_the_native_review(self):
        self.assertEqual(_sha(json.dumps(sorted(dl.DOCUMENT_LABELS))), DOCUMENT_KEYS_HASH)
        self.assertLessEqual(NATIVE_APPROVED, frozenset(dl.DOCUMENT_LABELS))
        self.assertEqual(dl.UNREVIEWED_ARABIC_LABELS,
                         frozenset(dl.DOCUMENT_LABELS) - NATIVE_APPROVED)

    def test_the_two_fallbacks_kept_their_words(self):
        self.assertEqual(bti._FALLBACK_LABELS, {
            "invoice_title": ("فاتورة", "Invoice"),
            "party_unspecified": ("عميل نقدي / غير محدد", "Walk-in / Unspecified"),
        })

    def test_every_document_renders_byte_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            tokens = Path(tmp) / "tokens.json"
            tokens.write_text(json.dumps(FROZEN_TOKENS), encoding="utf-8")
            dt.document_tokens.cache_clear()
            try:
                with _ENV_PATCH, mock.patch.dict(os.environ, {"BRAND_TOKENS_PATH": str(tokens)}):
                    for name, render in RENDERS.items():
                        with self.subTest(name):
                            self.assertEqual(_sha(render()), RENDER_HASHES[name])
            finally:
                dt.document_tokens.cache_clear()


def _catalogue() -> dict:
    return json.loads(cat.CATALOGUE_PATH.read_text(encoding="utf-8"))


class TestTheCatalogueFailsClosed(unittest.TestCase):
    def _refused(self, mutate, pattern: str) -> None:
        data = copy.deepcopy(_catalogue())
        mutate(data)
        with self.assertRaisesRegex(cat.DocumentLabelCatalogueError, pattern):
            cat.check_catalogue(data)

    def test_the_shipped_catalogue_passes(self):
        checked = cat.check_catalogue(_catalogue())
        self.assertEqual(tuple(checked), cat.GROUPS)

    def test_an_unreviewed_label_in_an_ungated_group_is_refused(self):
        for group in cat.UNGATED_GROUPS:
            with self.subTest(group):
                self._refused(lambda d: next(iter(d["groups"][group].values())).update(
                    reviewed=False), "review gate")

    def test_malformed_entries_are_refused(self):
        def first(d):
            return d["groups"]["documents"]["quote_title"]

        self._refused(lambda d: first(d).update(reviewed="false"), "true or false")
        self._refused(lambda d: first(d).update(ar=" "), "non-empty")
        self._refused(lambda d: first(d).update(en=None), "non-empty")
        self._refused(lambda d: first(d).pop("en"), "exactly ar, en and reviewed")
        self._refused(lambda d: first(d).update(note="x"), "exactly ar, en and reviewed")
        self._refused(lambda d: d["groups"].pop("vat_categories"), "groups must be exactly")
        self._refused(lambda d: d["groups"]["documents"].update(
            seller={"ar": "x", "en": "x", "reviewed": False}), "both invoice and documents")

    def test_the_shipped_ungated_keys_are_the_pinned_ones(self):
        groups = _catalogue()["groups"]
        for group, keys in cat.UNGATED_KEYS.items():
            with self.subTest(group):
                self.assertEqual(tuple(groups[group]), keys)
        self.assertEqual(set(cat.UNGATED_KEYS), set(cat.UNGATED_GROUPS))
        self.assertEqual({tuple(k.split(".")) for k in cat.UNGATED_KEYS["invoice_titles"]},
                         set(bti._DOC_TITLES))

    def test_a_renamed_missing_extra_or_moved_ungated_key_is_refused(self):
        def rename(group, old, new):
            def mutate(d):
                d["groups"][group] = {(new if k == old else k): v
                                      for k, v in d["groups"][group].items()}
            return mutate

        def swap_first_two(group):
            def mutate(d):
                items = list(d["groups"][group].items())
                items[0], items[1] = items[1], items[0]
                d["groups"][group] = dict(items)
            return mutate

        entry = {"ar": "x", "en": "x", "reviewed": True}
        cases = {
            "renamed title": rename("invoice_titles", "zatca_sa.tax_invoice", "zatca_sa.tax_invoic"),
            "missing VAT category S": lambda d: d["groups"]["vat_categories"].pop("S"),
            "missing VAT category E": lambda d: d["groups"]["vat_categories"].pop("E"),
            "missing fallback": lambda d: d["groups"]["invoice_fallbacks"].pop("party_unspecified"),
            "missing invoice label": lambda d: d["groups"]["invoice"].pop("qr_caption"),
            "extra title": lambda d: d["groups"]["invoice_titles"].update(
                {"neutral.tax_invoice": entry}),
            "extra VAT category": lambda d: d["groups"]["vat_categories"].update(X=entry),
            "renamed invoice label": rename("invoice", "vat_number", "trn"),
            "reordered titles": swap_first_two("invoice_titles"),
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                self._refused(mutate, "pinned keys")

    def test_an_invisible_or_control_character_is_refused(self):
        for char in ("\u202e", "\u200f", "\u200b", "\ufeff", "\x00", "\n"):
            for group, key in (("invoice_titles", "zatca_sa.tax_invoice"),
                               ("documents", "quote_title")):
                for lang in ("ar", "en"):
                    with self.subTest(char=repr(char), group=group, lang=lang):
                        self._refused(lambda d: d["groups"][group][key].update(
                            {lang: d["groups"][group][key][lang] + char}), "invisible")

    def test_a_duplicate_key_in_the_file_is_refused(self):
        text = cat.CATALOGUE_PATH.read_text(encoding="utf-8")
        # The quote_title line found by its key, so approving that label leaves this test alone.
        line = next(ln for ln in text.splitlines(keepends=True)
                    if ln.lstrip().startswith('"quote_title":'))
        with tempfile.TemporaryDirectory() as tmp:
            doubled = Path(tmp) / "document_labels.json"
            doubled.write_text(text.replace(line, line + line), encoding="utf-8")
            cat.load_catalogue.cache_clear()
            try:
                with mock.patch.object(cat, "CATALOGUE_PATH", doubled):
                    with self.assertRaisesRegex(cat.DocumentLabelCatalogueError, "duplicate key"):
                        cat.load_catalogue()
            finally:
                cat.load_catalogue.cache_clear()

    def test_the_review_flag_alone_decides_the_gate(self):
        data = _catalogue()
        data["groups"]["documents"]["quote_title"]["reviewed"] = True
        checked = cat.check_catalogue(data)
        self.assertTrue(checked["documents"]["quote_title"][1])
        self.assertFalse(checked["documents"]["quote_number"][1])


if __name__ == "__main__":
    unittest.main()
