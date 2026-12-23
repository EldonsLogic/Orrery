"""CMP-046 slice 2 (ADR-0142): the UAE tax invoice facts on the Sales Invoice, offline.

The fields, their defaults on a UAE company's draft, the checks at posting, the install patch, the
hooks and the labels. The engine is a small fake: Company and Address countries, ``throw``.
"""

from __future__ import annotations

from datetime import date
import json
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest import mock

from change_engine import hooks
from change_engine.i18n.document_label_catalogue import CATALOGUE_PATH
from change_engine.patches import cmp_046_uae_invoice_facts as patch_module
from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats import uae_invoice_routing as routing
from change_engine.print_formats.document_labels import DOCUMENT_LABELS

REG, SUPPLY = facts.BUYER_REGISTERED_FIELD, facts.SUPPLY_DATE_FIELD
RC, RBB, AGENT, IS = (facts.FLAG_FIELDS[k] for k in (
    "reverse_charge", "raised_by_buyer", "agent_supply", "implementing_state_supply"))
TRN = "100000000000003"


class _Refused(Exception):
    pass


class _Engine:
    """Company and Address countries by name; ``throw`` raises like the engine's."""

    def __init__(self, companies=None, addresses=None):
        rows = {("Company", k): v for k, v in (companies or {"Gulf LLC": "United Arab Emirates",
                                                            "Riyadh Co": "Saudi Arabia"}).items()}
        rows.update({("Address", k): v for k, v in (addresses or {"Dubai office": "United Arab Emirates",
                                                                "Paris office": "France"}).items()})
        self.db = SimpleNamespace(get_value=lambda doctype, name, field: rows.get((doctype, name)))

    @staticmethod
    def throw(message):
        raise _Refused(message)


class _Meta:
    def __init__(self, fields):
        self.fields = set(fields)

    def has_field(self, name):
        return name in self.fields


class _Invoice(SimpleNamespace):
    def __init__(self, before=None, installed=facts.ALL_FIELDS, **values):
        base = {"doctype": "Sales Invoice", "docstatus": 0, "company": "Gulf LLC", "tax_id": TRN,
                "customer_address": "Dubai office", "posting_date": "2026-12-20",
                "is_return": 0, "is_debit_note": 0, **{f: None for f in facts.ALL_FIELDS}}
        super().__init__(**{**base, **values})
        self.meta, self._before = _Meta(installed), before

    def get_doc_before_save(self):
        return self._before


def _answers(doc):
    return {f: getattr(doc, f) for f in facts.ANSWER_FIELDS}


class TestDefaults(unittest.TestCase):
    def setUp(self):
        self.engine = _Engine()

    def _fill(self, doc):
        facts.fill_defaults(doc, frappe_module=self.engine)
        return doc

    def test_a_uae_customer_with_a_trn_is_registered_and_no_special_case(self):
        doc = self._fill(_Invoice())
        self.assertEqual(_answers(doc), {REG: "Yes", RC: "No", RBB: "No", AGENT: "No", IS: "No"})
        self.assertIsNone(doc.custom_uae_supply_date, "the supply date has no default")

    def test_a_customer_without_a_trn_is_not_registered(self):
        for blank in (None, "", "  "):
            with self.subTest(tax_id=blank):
                self.assertEqual(self._fill(_Invoice(tax_id=blank)).custom_uae_buyer_vat_registered, "No")

    def test_a_customer_abroad_or_without_an_address_leaves_two_cases_unanswered(self):
        for address in ("Paris office", None, "unknown"):
            with self.subTest(address=address):
                doc = self._fill(_Invoice(customer_address=address))
                self.assertEqual((doc.custom_uae_reverse_charge, doc.custom_uae_implementing_state_supply), ("", ""))
                self.assertEqual((doc.custom_uae_raised_by_buyer, doc.custom_uae_agent_supply), ("No", "No"))

    def test_an_answer_the_user_gave_is_kept(self):
        doc = self._fill(_Invoice(**{REG: "No", RC: "Yes", SUPPLY: "2026-12-01"}))
        self.assertEqual((doc.custom_uae_buyer_vat_registered, doc.custom_uae_reverse_charge,
                          doc.custom_uae_supply_date), ("No", "Yes", "2026-12-01"))

    def test_an_unchanged_default_follows_a_new_customer(self):
        before = _Invoice(**{REG: "Yes", RC: "No", RBB: "No", AGENT: "No", IS: "No"})
        doc = self._fill(_Invoice(before=before, tax_id=None, customer_address="Paris office",
                                  **{REG: "Yes", RC: "No", RBB: "No", AGENT: "No", IS: "No"}))
        self.assertEqual(_answers(doc), {REG: "No", RC: "", RBB: "No", AGENT: "No", IS: ""})

    def test_a_changed_answer_survives_a_new_customer(self):
        before = _Invoice(**{REG: "No", RC: "No", RBB: "No", AGENT: "No", IS: "No"})  # user said No
        doc = self._fill(_Invoice(before=before, tax_id=TRN, **{REG: "No", RC: "Yes"}))
        self.assertEqual((doc.custom_uae_buyer_vat_registered, doc.custom_uae_reverse_charge), ("No", "Yes"))

    def test_other_companies_notes_posted_invoices_and_sites_without_fields_are_left_alone(self):
        for doc in (_Invoice(company="Riyadh Co"), _Invoice(company="Nowhere"), _Invoice(company=None),
                    _Invoice(is_return=1), _Invoice(is_debit_note=1), _Invoice(docstatus=2),
                    _Invoice(installed=())):
            with self.subTest(doc=(doc.company, doc.is_return, doc.is_debit_note, doc.docstatus)):
                self.assertEqual(set(_answers(self._fill(doc)).values()), {None})

    def test_an_answer_that_is_not_yes_or_no_is_replaced_by_the_default(self):
        doc = self._fill(_Invoice(**{REG: "maybe", RC: " "}))
        self.assertEqual((doc.custom_uae_buyer_vat_registered, doc.custom_uae_reverse_charge), ("Yes", "No"))


class TestPosting(unittest.TestCase):
    def setUp(self):
        self.engine = _Engine()

    def _post(self, doc):
        facts.check_before_posting(doc, frappe_module=self.engine)
        return doc

    def _refusal(self, doc):
        with self.assertRaises(_Refused) as caught:
            self._post(doc)
        return str(caught.exception)

    def test_a_complete_invoice_posts_with_its_defaults(self):
        doc = self._post(_Invoice(**{SUPPLY: "2026-12-20"}))
        self.assertEqual(doc.custom_uae_buyer_vat_registered, "Yes")
        self.assertEqual(facts.posting_refusals(doc), [])

    def test_a_supply_date_before_or_on_the_posting_date_posts(self):
        for supplied in ("2026-12-01", date(2026, 12, 20)):
            with self.subTest(supplied=supplied):
                self._post(_Invoice(**{SUPPLY: supplied}))

    def test_posting_refuses_each_missing_or_contradicting_fact(self):
        label = {code: DOCUMENT_LABELS[code][1] for code in DOCUMENT_LABELS}
        cases = {
            "uae_supply_date_missing": {},
            "uae_supply_date_invalid": {SUPPLY: "20/12/2026"},
            "uae_supply_date_after_issue": {SUPPLY: "2026-12-21"},
            "uae_buyer_trn_missing": {SUPPLY: "2026-12-20", "tax_id": None, REG: "Yes"},
            "uae_buyer_trn_unexpected": {SUPPLY: "2026-12-20", REG: "No"},
            "uae_special_cases_missing": {SUPPLY: "2026-12-20", "customer_address": "Paris office"},
        }
        for code, values in cases.items():
            with self.subTest(code=code):
                self.assertEqual(self._refusal(_Invoice(**values)), label[code])

    def test_every_reason_is_given_at_once(self):
        message = self._refusal(_Invoice(tax_id=None, customer_address=None, **{REG: "Yes"}))
        for code in ("uae_supply_date_missing", "uae_buyer_trn_missing", "uae_special_cases_missing"):
            self.assertIn(DOCUMENT_LABELS[code][1], message)

    def test_a_site_without_the_fields_cannot_post_a_uae_invoice(self):
        self.assertEqual(self._refusal(_Invoice(installed=facts.ALL_FIELDS[:-1])),
                         DOCUMENT_LABELS["uae_invoice_facts_not_installed"][1])

    def test_a_blank_answer_left_after_the_defaults_is_refused(self):
        doc = _Invoice(**{SUPPLY: "2026-12-20", REG: "Yes", RC: "No", AGENT: "No", IS: "No", RBB: ""})
        with mock.patch.object(facts, "_apply_defaults"):
            self.assertEqual(self._refusal(doc), DOCUMENT_LABELS["uae_special_cases_missing"][1])
            self.assertEqual(self._refusal(_Invoice(**{SUPPLY: "2026-12-20", RC: "No", RBB: "No",
                                                       AGENT: "No", IS: "No"})),
                             DOCUMENT_LABELS["uae_buyer_registration_missing"][1])

    def test_a_special_case_answered_yes_posts_and_the_page_refuses_it(self):
        self._post(_Invoice(**{SUPPLY: "2026-12-20", RC: "Yes"}))

    def test_other_companies_and_notes_post_unchecked(self):
        for doc in (_Invoice(company="Riyadh Co"), _Invoice(is_return=1), _Invoice(is_debit_note=1),
                    _Invoice(company="Riyadh Co", installed=())):
            self._post(doc)


class TestFieldsAndInstall(unittest.TestCase):
    def test_six_fields_text_answers_locked_after_posting_and_not_copied(self):
        rows = {row["fieldname"]: row for row in facts.field_definitions()}
        self.assertEqual(tuple(rows), facts.ALL_FIELDS)
        self.assertEqual(rows[SUPPLY]["fieldtype"], "Date")
        for field in facts.ANSWER_FIELDS:
            self.assertEqual((rows[field]["fieldtype"], rows[field]["options"], rows[field]["default"]),
                             ("Select", "\nYes\nNo", ""))
        for row in rows.values():
            self.assertEqual((row["allow_on_submit"], row["no_copy"], row["print_hide"], row["reqd"]), (0, 1, 1, 0))
            self.assertEqual(row["label"], DOCUMENT_LABELS[facts.LABEL_KEYS[row["fieldname"]]][1])

    def test_the_router_reads_the_same_fields(self):
        self.assertEqual((routing.SUPPLY_DATE_FIELD, routing.BUYER_REGISTERED_FIELD, routing.FLAG_FIELDS),
                         (SUPPLY, REG, facts.FLAG_FIELDS))
        self.assertTrue(all(f.startswith("custom_uae_") for f in facts.ALL_FIELDS))

    def test_every_new_label_has_arabic_and_english_and_waits_for_the_native_review(self):
        group = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))["groups"]["documents"]
        keys = [*facts.LABEL_KEYS.values(), "uae_supply_date_after_issue", "uae_invoice_facts_not_installed"]
        for key in keys:
            with self.subTest(key=key):
                self.assertIs(group[key]["reviewed"], False)
                self.assertTrue(group[key]["ar"].strip() and group[key]["en"].strip())

    def _engine_with_meta(self, held):
        meta = SimpleNamespace(get_field=lambda name: held.get(name))
        return SimpleNamespace(clear_cache=mock.Mock(), get_meta=lambda doctype: meta,
                               local=SimpleNamespace(site="t-cmp046.localhost"))

    def _custom_field_module(self, create):
        names = ("frappe.custom", "frappe.custom.doctype", "frappe.custom.doctype.custom_field",
                 "frappe.custom.doctype.custom_field.custom_field")
        modules = {name: ModuleType(name) for name in names}
        modules[names[-1]].create_custom_fields = create
        return modules

    def test_install_writes_every_field_and_checks_what_the_engine_holds(self):
        create = mock.Mock()
        held = {row["fieldname"]: SimpleNamespace(**row) for row in facts.field_definitions()}
        engine = self._engine_with_meta(held)
        with mock.patch.dict(sys.modules, self._custom_field_module(create)):
            facts.install_fields(engine)
        create.assert_called_once_with({"Sales Invoice": facts.field_definitions()}, update=True)
        engine.clear_cache.assert_called_once_with(doctype="Sales Invoice")

    def test_install_refuses_a_missing_or_different_field(self):
        rows = facts.field_definitions()
        for broken in ({}, {RC: {"options": "\nNo\nYes"}}, {SUPPLY: {"allow_on_submit": 1}},
                       {REG: {"fieldtype": "Check"}}, {AGENT: {"no_copy": 0}}):
            held = {row["fieldname"]: SimpleNamespace(**{**row, **broken.get(row["fieldname"], {})})
                    for row in rows if broken or row["fieldname"] != IS}
            with self.subTest(broken=broken), mock.patch.dict(sys.modules, self._custom_field_module(mock.Mock())):
                with self.assertRaises(facts.InvoiceFactsError):
                    facts.install_fields(self._engine_with_meta(held))

    def test_the_patch_names_the_site_the_cause_and_the_repair(self):
        engine = self._engine_with_meta({})
        with mock.patch.dict(sys.modules, {"frappe": engine, **self._custom_field_module(mock.Mock())}):
            with self.assertRaises(RuntimeError) as caught:
                patch_module.execute()
        text = str(caught.exception)
        for part in ("t-cmp046.localhost", "InvoiceFactsError", f"run-patch --force {patch_module.PATCH}"):
            self.assertIn(part, text)

    def test_install_and_every_migration_run_the_patch(self):
        self.assertIn(f"{patch_module.PATCH}.execute", hooks.after_install)
        lines = (CATALOGUE_PATH.parents[1] / "patches.txt").read_text(encoding="utf-8").splitlines()
        self.assertGreater(lines.index(patch_module.PATCH), lines.index("[post_model_sync]"))

    def test_the_sales_invoice_hooks_keep_the_record_events(self):
        events = hooks.doc_events["Sales Invoice"]
        self.assertEqual(events["validate"], "change_engine.print_formats.uae_invoice_facts.fill_defaults")
        self.assertEqual(events["before_submit"],
                         "change_engine.print_formats.uae_invoice_facts.check_before_posting")
        for method in hooks._RECORD_HOOK_METHODS:
            self.assertEqual(events[method], "change_engine.adapter.record_events.record_document_event")
        self.assertNotIn("validate", hooks.doc_events["Delivery Note"])


if __name__ == "__main__":
    unittest.main()
