"""CMP-046 slice 2 (ADR-0142): the UAE tax invoice facts on the Sales Invoice, offline.

The fields, their suggested defaults on a UAE company's draft, the checks at posting, the install
patch, the hooks and the labels. The engine is a small fake: Company and Address countries,
``throw`` and ``msgprint``.
"""

from __future__ import annotations

from datetime import date, datetime
import json
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest import mock

from change_engine import hooks
from change_engine.guarded_apply.ddl_plan_gate import ColumnDesc, SimulatedDbColumn, SimulatedMariaDBTable
from change_engine.i18n.document_label_catalogue import CATALOGUE_PATH
from change_engine.patches import cmp_046_uae_invoice_facts as patch_module
from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats import uae_invoice_routing as routing
from change_engine.print_formats.document_labels import DOCUMENT_LABELS

REG, SUPPLY, SOURCE = facts.BUYER_REGISTERED_FIELD, facts.SUPPLY_DATE_FIELD, facts.SOURCE_FIELD
STAMP = facts.STAMP_FIELD
RC, RBB, AGENT, IS = (facts.FLAG_FIELDS[k] for k in (
    "reverse_charge", "raised_by_buyer", "agent_supply", "implementing_state_supply"))
TRN = "100000000000003"


class _Refused(Exception):
    pass


class _Engine:
    """Company and Address countries by name; ``throw`` raises like the engine's, ``msgprint`` is kept.
    ``has_permission`` answers for the saving user: an Address in ``unreadable`` may not be read, and
    it fails on a missing record, as the engine's does."""

    def __init__(self, companies=None, addresses=None):
        self.rows = {("Company", k): v for k, v in (companies or {"Gulf LLC": "United Arab Emirates",
                                                                 "Riyadh Co": "Saudi Arabia"}).items()}
        self.rows.update({("Address", k): v for k, v in (addresses or {"Dubai office": "United Arab Emirates",
                                                                     "Paris office": "France",
                                                                     "Riyadh office": "Saudi Arabia",
                                                                     "No country office": None}).items()})
        self.db = SimpleNamespace(get_value=lambda doctype, name, field: self.rows.get((doctype, name)),
                                  exists=lambda doctype, name: (doctype, name) in self.rows)
        self.unreadable = set()
        self.messages = []

    def has_permission(self, doctype, ptype="read", doc=None):
        if (doctype, doc) not in self.rows:
            raise LookupError("the engine loads the record and fails on a missing one")
        return ptype == "read" and doc not in self.unreadable

    @staticmethod
    def throw(message):
        raise _Refused(message)

    def msgprint(self, message):
        self.messages.append(message)


class _Meta:
    def __init__(self, fields):
        self.fields = set(fields)

    def has_field(self, name):
        return name in self.fields


class _Invoice(SimpleNamespace):
    def __init__(self, before=None, installed=facts.INSTALLED_FIELDS, **values):
        base = {"doctype": "Sales Invoice", "docstatus": 0, "company": "Gulf LLC", "customer": "CUST-1",
                "tax_id": TRN, "customer_address": "Dubai office", "shipping_address_name": "Dubai office",
                "posting_date": "2026-12-20", "is_return": 0, "is_debit_note": 0, "amended_from": None,
                **{f: None for f in facts.INSTALLED_FIELDS}}
        super().__init__(**{**base, **values})
        self.meta, self._before = _Meta(installed), before

    def get_doc_before_save(self):
        return self._before


def _answers(doc):
    return {f: getattr(doc, f) for f in facts.ANSWER_FIELDS}


# Every fact answered by a person, as at posting.
ANSWERED = {SUPPLY: "2026-12-20", REG: "Yes", RC: "No", RBB: "No", AGENT: "No", IS: "No"}
LATE = DOCUMENT_LABELS["uae_invoice_late_after_supply"][1]


class TestDefaults(unittest.TestCase):
    """Suggested on a draft only where the system knows the answer; every answer in doubt stays blank."""

    def setUp(self):
        self.engine = _Engine()

    def _fill(self, doc):
        facts.fill_defaults(doc, frappe_module=self.engine)
        return doc

    def _saved(self, doc, **changes):
        """The same invoice saved again with ``changes``: the stored values are the before-copy."""
        stored = {k: v for k, v in vars(doc).items() if not k.startswith("_") and k != "meta"}
        return _Invoice(before=_Invoice(**stored), **{**stored, **changes})

    def test_a_uae_customer_with_a_trn_is_registered_and_reverse_charge_is_asked(self):
        doc = self._fill(_Invoice())
        # Between two UAE registrants reverse charge is ordinary trade for named goods (Art. 48(3)).
        self.assertEqual(_answers(doc), {REG: "Yes", RC: "", RBB: "No", AGENT: "No", IS: "No"})
        self.assertEqual(doc.custom_uae_answer_source, "c-ccc")
        self.assertIsNone(doc.custom_uae_supply_date, "the supply date has no default")

    def test_registered_is_never_defaulted_to_no_and_needs_a_uae_billing_address(self):
        for changes in ({"tax_id": None}, {"tax_id": ""}, {"tax_id": "  "},
                        {"customer_address": "Riyadh office"}, {"customer_address": None}):
            with self.subTest(changes=changes):
                self.assertEqual(self._fill(_Invoice(**changes)).custom_uae_buyer_vat_registered, "")

    def test_reverse_charge_is_no_only_for_a_buyer_answered_not_registered_with_both_addresses_in_the_uae(self):
        self.assertEqual(self._fill(_Invoice(tax_id=None, **{REG: "No"})).custom_uae_reverse_charge, "No")
        for changes in ({}, {REG: "Yes"}, {REG: "No", "shipping_address_name": "Paris office"},
                        {REG: "No", "shipping_address_name": None}, {REG: "No", "customer_address": "Paris office"}):
            with self.subTest(changes=changes):
                self.assertEqual(self._fill(_Invoice(tax_id=None, **changes)).custom_uae_reverse_charge, "")

    def test_an_address_abroad_or_missing_leaves_the_implementing_state_unanswered(self):
        for changes in ({"customer_address": "Paris office"}, {"customer_address": None},
                        {"shipping_address_name": "Riyadh office"}, {"shipping_address_name": None},
                        {"shipping_address_name": "unknown"}):
            with self.subTest(changes=changes):
                doc = self._fill(_Invoice(**changes))
                self.assertEqual(doc.custom_uae_implementing_state_supply, "")
                self.assertEqual((doc.custom_uae_raised_by_buyer, doc.custom_uae_agent_supply), ("No", "No"))

    def test_an_answer_the_user_gave_is_kept_in_any_spelling(self):
        doc = self._fill(_Invoice(**{REG: "No", RC: "Yes", IS: "yes", AGENT: "1", RBB: "نعم", SUPPLY: "2026-12-01"}))
        self.assertEqual(_answers(doc), {REG: "No", RC: "Yes", IS: "yes", AGENT: "1", RBB: "نعم"})
        self.assertEqual(doc.custom_uae_answer_source, "ppppp")
        self.assertEqual(doc.custom_uae_supply_date, "2026-12-01")

    def test_a_suggestion_is_renewed_on_every_save_and_may_become_blank(self):
        first = self._fill(_Invoice())
        doc = self._fill(self._saved(first, tax_id=None, shipping_address_name="Paris office"))
        self.assertEqual(_answers(doc), {REG: "", RC: "", RBB: "No", AGENT: "No", IS: ""})
        # The address record itself changed country: the suggestion follows; nobody's answer is taken.
        self.engine.rows[("Address", "Dubai office")] = "France"
        doc = self._fill(self._saved(first))
        self.assertEqual((doc.custom_uae_buyer_vat_registered, doc.custom_uae_implementing_state_supply), ("", ""))

    def test_an_answer_a_person_changed_or_cleared_is_kept(self):
        first = self._fill(_Invoice())
        doc = self._fill(self._saved(first, **{IS: "Yes", AGENT: ""}))
        self.assertEqual((doc.custom_uae_implementing_state_supply, doc.custom_uae_agent_supply), ("Yes", ""))
        self.assertEqual(doc.custom_uae_answer_source, "c-cpp")
        doc = self._fill(self._saved(doc, tax_id=None, shipping_address_name="Paris office"))
        self.assertEqual((doc.custom_uae_implementing_state_supply, doc.custom_uae_agent_supply), ("Yes", ""),
                         "a cleared answer stays blank and is asked at posting")

    def test_a_reverse_charge_suggestion_follows_the_buyer_answer(self):
        first = self._fill(_Invoice(tax_id=None, **{REG: "No"}))
        self.assertEqual(first.custom_uae_reverse_charge, "No")
        doc = self._fill(self._saved(first, **{REG: "Yes"}))
        self.assertEqual(doc.custom_uae_reverse_charge, "", "a registered buyer is asked again")

    def test_a_new_customer_or_an_amendment_asks_all_five_again(self):
        first = self._fill(_Invoice(**{REG: "Yes", RC: "No", IS: "Yes"}))
        doc = self._fill(self._saved(first, customer="CUST-2", tax_id=None))
        self.assertEqual(_answers(doc), {REG: "", RC: "", RBB: "No", AGENT: "No", IS: "No"})
        amended = self._fill(_Invoice(amended_from="SINV-1", **{**ANSWERED, SOURCE: "ppppp"}))
        self.assertEqual(_answers(amended), {REG: "Yes", RC: "", RBB: "No", AGENT: "No", IS: "No"})
        self.assertEqual(amended.custom_uae_supply_date, "2026-12-20", "the supply date is the user's to correct")

    def test_the_save_that_posts_clears_a_suggestion_whose_facts_changed_and_fills_nothing(self):
        first = self._fill(_Invoice())
        doc = self._fill(self._saved(first, docstatus=1, tax_id=None, shipping_address_name="Paris office"))
        self.assertEqual(_answers(doc), {REG: "", RC: "", RBB: "No", AGENT: "No", IS: ""})
        kept = self._fill(self._saved(first, docstatus=1, **{RC: "No"}))
        self.assertEqual(_answers(kept), {REG: "Yes", RC: "No", RBB: "No", AGENT: "No", IS: "No"})
        renamed = self._fill(self._saved(first, docstatus=1, customer="CUST-2"))
        self.assertEqual(set(_answers(renamed).values()), {""}, "a new customer at posting: all asked again")
        self.assertEqual(self.engine.messages, [])

    def test_posted_inserts_and_other_invoices_are_left_alone(self):
        for doc in (_Invoice(company="Riyadh Co"), _Invoice(company="Nowhere"), _Invoice(company=None),
                    _Invoice(is_return=1), _Invoice(is_debit_note=1), _Invoice(docstatus=1),
                    _Invoice(docstatus=2), _Invoice(installed=()), _Invoice(installed=facts.ALL_FIELDS)):
            with self.subTest(doc=(doc.company, doc.is_return, doc.is_debit_note, doc.docstatus)):
                self.assertEqual(set(_answers(self._fill(doc)).values()), {None})

    def test_an_address_the_user_may_not_read_counts_as_unknown_and_its_answers_are_asked(self):
        # ADR-0142 point 8 (D20): read with the saving user's own rights, never the system's.
        self.engine.unreadable.add("Dubai office")
        doc = self._fill(_Invoice(**{REG: "No"}, tax_id=None))
        self.assertEqual(_answers(doc), {REG: "No", RC: "", RBB: "No", AGENT: "No", IS: ""})
        self.assertEqual(self._fill(_Invoice()).custom_uae_buyer_vat_registered, "")
        self.engine.unreadable.clear()
        self.assertEqual(self._fill(_Invoice()).custom_uae_buyer_vat_registered, "Yes")

    def test_a_record_of_who_answered_sent_by_the_client_is_ignored(self):
        # ADR-0142 D9: the engine keeps a value a client sends for a read-only field, so the hook never reads it.
        first = self._fill(_Invoice())
        self.assertEqual(first.custom_uae_answer_source, "c-ccc")
        # A forged "a person answered" over code's suggestions: they are still renewed when the facts change.
        doc = self._fill(self._saved(first, shipping_address_name="Paris office", **{SOURCE: "ppppp"}))
        self.assertEqual((doc.custom_uae_implementing_state_supply, doc.custom_uae_answer_source), ("", "c-cc-"))
        # A forged "code suggested" over a person's answers: they are kept, never replaced by a suggestion.
        person = self._fill(self._saved(first, **{REG: "No", IS: "Yes"}))
        self.assertEqual(person.custom_uae_answer_source, "pcccp")
        doc = self._fill(self._saved(person, **{SOURCE: "ccccc"}))
        self.assertEqual((doc.custom_uae_buyer_vat_registered, doc.custom_uae_implementing_state_supply), ("No", "Yes"))
        self.assertEqual(doc.custom_uae_answer_source, "pcccp")
        # The save that posts: a forged "a person answered" does not keep a suggestion whose facts changed.
        posted = self._fill(self._saved(first, docstatus=1, shipping_address_name="Paris office", **{SOURCE: "ppppp"}))
        self.assertEqual(posted.custom_uae_implementing_state_supply, "", "cleared, so posting refuses it")

    def test_a_new_invoice_with_answers_is_judged_against_code_s_own_suggestion(self):
        # No stored record: a value equal to code's suggestion is code's; any other is a person's, whatever is sent.
        doc = self._fill(_Invoice(**{REG: "Yes", RBB: "Yes", IS: "No", SOURCE: "ccccc"}))
        self.assertEqual(doc.custom_uae_answer_source, "c-pcc")
        self.assertEqual(self._fill(_Invoice(**{SOURCE: "ppppp"})).custom_uae_answer_source, "c-ccc")

    def test_a_save_that_skips_the_defaults_stores_the_record_it_found(self):
        first = self._fill(_Invoice())
        for changes in ({"company": "Riyadh Co"}, {"is_return": 1}, {"docstatus": 2}):
            with self.subTest(changes=changes):
                doc = self._fill(self._saved(first, **{**changes, SOURCE: "ppppp"}))
                self.assertEqual(doc.custom_uae_answer_source, "c-ccc")
        self.assertEqual(self._fill(_Invoice(company="Riyadh Co", **{SOURCE: "ppppp"})).custom_uae_answer_source, "")

    def test_an_advance_or_several_deliveries_warn_the_draft_and_never_refuse(self):
        # Eldon's wish (ADR-0142): such an invoice posts and its UAE print is refused for good.
        lead = DOCUMENT_LABELS["uae_invoice_posts_but_will_not_print"][1]
        advance = [SimpleNamespace(allocated_amount=50.0)]
        two = [SimpleNamespace(delivery_note="DN-1"), SimpleNamespace(delivery_note="DN-2")]
        self._fill(_Invoice(advances=advance))
        self.assertEqual(self.engine.messages,
                         [f"{lead} {DOCUMENT_LABELS['uae_advance_allocated_unsupported'][1]}"])
        self.engine.messages.clear()
        self._fill(_Invoice(items=two, advances=advance))
        self.assertEqual(self.engine.messages, [" ".join([lead, DOCUMENT_LABELS["uae_advance_allocated_unsupported"][1],
                                                          DOCUMENT_LABELS["uae_several_deliveries_unsupported"][1]])])
        self.engine.messages.clear()
        for quiet in (_Invoice(advances=[SimpleNamespace(allocated_amount=0.0)]),
                      _Invoice(items=[SimpleNamespace(delivery_note="DN-1"), SimpleNamespace(delivery_note="DN-1")]),
                      self._saved(self._fill(_Invoice()), docstatus=1, items=two, advances=advance),
                      _Invoice(company="Riyadh Co", items=two)):
            self.engine.messages.clear()
            self._fill(quiet)
            self.assertEqual(self.engine.messages, [])
        facts.check_before_posting(_Invoice(items=two, advances=advance, **ANSWERED), frappe_module=self.engine)

    def test_a_price_with_vat_inside_warns_the_draft_and_never_refuses(self):
        # Eldon's Low 12 on #982: it posts and its UAE print is refused for good.
        inside = [SimpleNamespace(included_in_print_rate=1)]
        self._fill(_Invoice(taxes=inside))
        self.assertEqual(self.engine.messages, [" ".join([
            DOCUMENT_LABELS["uae_invoice_posts_but_will_not_print"][1],
            DOCUMENT_LABELS["uae_tax_inclusive_prices_unsupported"][1]])])
        self.engine.messages.clear()
        self._fill(_Invoice(taxes=[SimpleNamespace(included_in_print_rate=0)]))
        self.assertEqual(self.engine.messages, [])
        facts.check_before_posting(_Invoice(taxes=inside, **ANSWERED), frappe_module=self.engine)

    def test_the_tick_box_is_read_as_the_engine_stores_it_and_the_warning_never_raises(self):
        # Eldon's item 9 on #1027: a direct call may send True or False; the save went through on
        # main and must not fail on our warning.
        warned = " ".join([DOCUMENT_LABELS["uae_invoice_posts_but_will_not_print"][1],
                           DOCUMENT_LABELS["uae_tax_inclusive_prices_unsupported"][1]])
        for value, warns in ((True, True), (False, False), ("1", True), ("0", False), (1, True),
                             (0, False), (None, False), ("", False), ("yes", True)):
            self.engine.messages.clear()
            with self.subTest(value=value):
                self._fill(_Invoice(taxes=[SimpleNamespace(included_in_print_rate=value)]))
                self.assertEqual(self.engine.messages, [warned] if warns else [])
        self.engine.messages.clear()  # anything unreadable: the general warning, never an error
        self._fill(_Invoice(advances=[SimpleNamespace(allocated_amount="a lot")]))
        self.assertEqual(self.engine.messages, [DOCUMENT_LABELS["uae_invoice_posts_but_will_not_print"][1]])

    def test_an_invoice_more_than_14_days_after_the_supply_is_warned_not_refused(self):
        self._fill(_Invoice(**{SUPPLY: "2026-12-06"}))
        self.assertEqual(self.engine.messages, [])
        self._fill(_Invoice(**{SUPPLY: "2026-12-05"}))
        self.assertEqual(self.engine.messages, [LATE])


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

    def test_an_invoice_with_every_fact_answered_posts(self):
        doc = self._post(_Invoice(**ANSWERED))
        self.assertEqual(facts.posting_refusals(doc), [])
        self.assertEqual(self.engine.messages, [])

    def test_posting_fills_nothing_and_names_each_blank_field(self):
        for field in facts.ANSWER_FIELDS:
            with self.subTest(field=field):
                doc = _Invoice(docstatus=1, **{**ANSWERED, field: None})
                message = self._refusal(doc)
                if field == REG:
                    self.assertEqual(message, DOCUMENT_LABELS["uae_buyer_registration_missing"][1])
                else:
                    self.assertEqual(message, f"{DOCUMENT_LABELS['uae_special_cases_missing'][1]} "
                                              f"({DOCUMENT_LABELS[facts.LABEL_KEYS[field]][1]})")
                self.assertIsNone(getattr(doc, field), "nothing is filled at posting")

    def test_an_answer_in_another_spelling_is_refused_not_read_as_no(self):
        for value in ("yes", "Y", "نعم", "1", "no"):
            with self.subTest(value=value):
                self.assertIn(DOCUMENT_LABELS["uae_special_cases_missing"][1],
                              self._refusal(_Invoice(**{**ANSWERED, RC: value})))

    def test_dates_are_read_as_the_print_reads_them(self):
        for supplied in ("2026-12-10", date(2026, 12, 20)):
            with self.subTest(supplied=supplied):
                self._post(_Invoice(**{**ANSWERED, SUPPLY: supplied}))
        for supplied in ("20/12/2026", "2026-12-20T00:00:00", datetime(2026, 12, 20), "2026-1-5"):
            with self.subTest(supplied=supplied):
                self.assertEqual(self._refusal(_Invoice(**{**ANSWERED, SUPPLY: supplied})),
                                 DOCUMENT_LABELS["uae_supply_date_invalid"][1])

    def test_a_late_invoice_posts_with_a_warning(self):
        self._post(_Invoice(**{**ANSWERED, SUPPLY: "2026-11-30"}))
        self.assertEqual(self.engine.messages, [LATE])

    def test_posting_refuses_each_missing_or_contradicting_fact(self):
        label = {code: DOCUMENT_LABELS[code][1] for code in DOCUMENT_LABELS}
        cases = {
            "uae_supply_date_missing": {SUPPLY: None},
            "uae_supply_date_invalid": {SUPPLY: "20/12/2026"},
            "uae_supply_date_after_issue": {SUPPLY: "2026-12-21"},
            "uae_buyer_registration_missing": {REG: ""},
            "uae_buyer_trn_missing": {"tax_id": None, REG: "Yes"},
            "uae_buyer_trn_unexpected": {REG: "No"},
        }
        for code, values in cases.items():
            with self.subTest(code=code):
                self.assertEqual(self._refusal(_Invoice(**{**ANSWERED, **values})), label[code])

    def test_a_customer_abroad_may_be_answered_not_registered_with_a_foreign_number(self):
        # Refused for a customer in the UAE; the page does not print that number as a TRN.
        self._post(_Invoice(customer_address="Riyadh office", **{**ANSWERED, REG: "No"}))
        self._post(_Invoice(customer_address="Paris office", **{**ANSWERED, REG: "No"}))
        self.assertEqual(self._refusal(_Invoice(**{**ANSWERED, REG: "No"})),
                         DOCUMENT_LABELS["uae_buyer_trn_unexpected"][1])

    def test_a_missing_or_unreadable_billing_address_is_not_abroad_and_the_address_is_asked(self):
        # ADR-0142 D13: no address, no country, or no right to read it.
        self.engine.unreadable.add("Paris office")
        for address in (None, "", "gone", "No country office", "Paris office"):
            with self.subTest(address=address):
                self.assertEqual(self._refusal(_Invoice(customer_address=address, **{**ANSWERED, REG: "No"})),
                                 DOCUMENT_LABELS["uae_buyer_country_needed"][1])
                self._post(_Invoice(customer_address=address, **{**ANSWERED, REG: "No", "tax_id": None}))

    def test_every_reason_is_given_at_once(self):
        message = self._refusal(_Invoice(tax_id=None, **{REG: "Yes"}))
        for code in ("uae_supply_date_missing", "uae_buyer_trn_missing", "uae_special_cases_missing"):
            self.assertIn(DOCUMENT_LABELS[code][1], message)

    def test_a_site_without_the_fields_cannot_post_a_uae_invoice(self):
        # The last one: without the rules stamp's field the stamp cannot be written (ADR-0177).
        for installed in (facts.ALL_FIELDS[:-1], facts.ALL_FIELDS, facts.INSTALLED_FIELDS[:-1]):
            with self.subTest(installed=len(installed)):
                self.assertEqual(self._refusal(_Invoice(installed=installed, **ANSWERED)),
                                 DOCUMENT_LABELS["uae_invoice_facts_not_installed"][1])

    def test_a_special_case_answered_yes_posts_and_the_page_refuses_it(self):
        self._post(_Invoice(**{**ANSWERED, RC: "Yes"}))

    def test_other_companies_and_notes_post_unchecked(self):
        for doc in (_Invoice(company="Riyadh Co"), _Invoice(is_return=1), _Invoice(is_debit_note=1),
                    _Invoice(company="Riyadh Co", installed=())):
            self._post(doc)


class TestFieldsAndInstall(unittest.TestCase):
    def test_six_answers_and_a_hidden_source_locked_after_posting_and_not_copied(self):
        rows = {row["fieldname"]: row for row in facts.field_definitions()}
        self.assertEqual(tuple(rows), facts.INSTALLED_FIELDS)
        self.assertEqual(facts.INSTALLED_FIELDS, (*facts.ALL_FIELDS, SOURCE, STAMP))
        self.assertEqual(rows[SUPPLY]["fieldtype"], "Date")
        self.assertEqual(rows[SUPPLY]["description"], DOCUMENT_LABELS["uae_field_supply_date_help"][1])
        self.assertEqual(rows[REG]["description"], DOCUMENT_LABELS["uae_field_buyer_vat_registered_help"][1])
        for field in facts.ANSWER_FIELDS:
            self.assertEqual((rows[field]["fieldtype"], rows[field]["options"]), ("Select", "\nYes\nNo"))
        self.assertEqual((rows[SOURCE]["fieldtype"], rows[SOURCE]["hidden"], rows[SOURCE]["read_only"]),
                         ("Data", 1, 1))
        # ADR-0177: the rules stamp, hidden, read-only, not copied, locked after posting (the loop below).
        self.assertEqual((rows[STAMP]["fieldtype"], rows[STAMP]["hidden"], rows[STAMP]["read_only"]),
                         ("Long Text", 1, 1))
        self.assertEqual(rows[STAMP]["label"], "Tax rules record at posting")
        for row in rows.values():
            self.assertIsNone(row["default"], "never '': it makes the engine plan a MODIFY of the column")
            self.assertEqual((row["allow_on_submit"], row["no_copy"], row["print_hide"], row["reqd"]), (0, 1, 1, 0))
            self.assertEqual(row["label"], DOCUMENT_LABELS[facts.LABEL_KEYS[row["fieldname"]]][1])

    def test_the_installed_columns_plan_no_change_when_the_next_field_is_added(self):
        # The engine compares each existing column with its field at every table sync; a difference is a
        # MODIFY, which the DDL gate refuses for every later field on Sales Invoice (storage_not_additive).
        def plan(default):
            table = SimulatedMariaDBTable("Sales Invoice")
            for row in facts.field_definitions():
                column = SimulatedDbColumn(table, row["fieldname"], row["fieldtype"], default=default(row))
                table.columns[row["fieldname"]] = column
                table.current_columns[row["fieldname"]] = ColumnDesc(
                    name=row["fieldname"], type=column.get_column_type(), default=None)
            table.columns["custom_next"] = SimulatedDbColumn(table, "custom_next", "Data")
            return table.alter()
        statements = plan(lambda row: row["default"])
        self.assertEqual(len(statements), 1)
        self.assertNotIn("MODIFY", statements[0])
        self.assertIn("MODIFY", " ".join(plan(lambda row: "")), "the round-1 default would change them")

    def test_the_router_reads_the_same_fields(self):
        self.assertEqual((routing.SUPPLY_DATE_FIELD, routing.BUYER_REGISTERED_FIELD, routing.FLAG_FIELDS),
                         (SUPPLY, REG, facts.FLAG_FIELDS))
        self.assertTrue(all(f.startswith("custom_uae_") for f in facts.INSTALLED_FIELDS))

    def test_every_new_label_has_arabic_and_english_and_waits_for_the_native_review(self):
        group = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))["groups"]["documents"]
        keys = [*facts.LABEL_KEYS.values(), *facts.HELP_KEYS.values(), "uae_supply_date_after_issue",
                "uae_invoice_facts_not_installed", "uae_invoice_late_after_supply",
                "uae_advance_allocated_unsupported", "uae_several_deliveries_unsupported",
                "uae_invoice_posts_but_will_not_print", "uae_buyer_country_needed"]
        for key in keys:
            with self.subTest(key=key):
                self.assertIs(group[key]["reviewed"], False)
                self.assertTrue(group[key]["ar"].strip() and group[key]["en"].strip())

    def _engine_with_meta(self, held, tables=True, columns=None):
        meta = SimpleNamespace(get_field=lambda name: held.get(name))
        columns = set(held) if columns is None else columns
        db = SimpleNamespace(table_exists=lambda doctype: tables, updatedb=mock.Mock(),
                             has_column=lambda doctype, name: name in columns)
        return SimpleNamespace(clear_cache=mock.Mock(), get_meta=lambda doctype: meta, db=db,
                               local=SimpleNamespace(site="t-cmp046.localhost"))

    def _custom_field_module(self, create):
        names = ("frappe.custom", "frappe.custom.doctype", "frappe.custom.doctype.custom_field",
                 "frappe.custom.doctype.custom_field.custom_field")
        modules = {name: ModuleType(name) for name in names}
        modules[names[-1]].create_custom_fields = create
        return modules

    def _held(self, **broken):
        return {row["fieldname"]: SimpleNamespace(**{**row, **broken.get(row["fieldname"], {})})
                for row in facts.field_definitions()}

    def test_install_writes_every_field_syncs_the_table_and_checks_what_the_engine_holds(self):
        create = mock.Mock()
        engine = self._engine_with_meta(self._held())
        with mock.patch.dict(sys.modules, self._custom_field_module(create)):
            facts.install_fields(engine)
        create.assert_called_once_with({"Sales Invoice": facts.field_definitions()}, update=True)
        engine.db.updatedb.assert_called_once_with("Sales Invoice")
        engine.clear_cache.assert_called_once_with(doctype="Sales Invoice")

    def test_install_refuses_a_missing_or_different_field(self):
        for broken in ({RC: {"options": "\nNo\nYes"}}, {SUPPLY: {"allow_on_submit": 1}},
                       {REG: {"fieldtype": "Check"}}, {AGENT: {"no_copy": 0}}, {RBB: {"default": ""}},
                       {IS: {"default": "No"}}, {SOURCE: {"hidden": 0}}, {STAMP: {"allow_on_submit": 1}},
                       {STAMP: {"read_only": 0}}, {STAMP: {"no_copy": 0}}, {STAMP: {"fieldtype": "Data"}}):
            with self.subTest(broken=broken), mock.patch.dict(sys.modules, self._custom_field_module(mock.Mock())):
                with self.assertRaises(facts.InvoiceFactsError):
                    facts.install_fields(self._engine_with_meta(self._held(**broken)))
        held = self._held()
        del held[IS]
        with mock.patch.dict(sys.modules, self._custom_field_module(mock.Mock())):
            with self.assertRaises(facts.InvoiceFactsError):
                facts.install_fields(self._engine_with_meta(held))

    def test_a_field_record_without_its_column_is_refused(self):
        # The table change failed on an earlier run: the records exist and the columns do not.
        held = self._held()
        with mock.patch.dict(sys.modules, self._custom_field_module(mock.Mock())):
            with self.assertRaises(facts.InvoiceFactsError) as caught:
                facts.install_fields(self._engine_with_meta(held, columns=set(held) - {AGENT}))
        self.assertIn(AGENT, str(caught.exception))

    def test_a_table_change_that_failed_once_is_repaired_by_the_next_run(self):
        # First run: the records commit, the table change fails, the patch stops. Second run: the records
        # are already there (create changes nothing), and the table is synced again all the same.
        held, columns, calls = self._held(), set(), []
        engine = self._engine_with_meta(held, columns=columns)

        def updatedb(doctype):
            calls.append(doctype)
            if len(calls) == 1:
                raise RuntimeError("table change failed")
            columns.update(held)
        engine.db.updatedb.side_effect = updatedb
        with mock.patch.dict(sys.modules, self._custom_field_module(mock.Mock())):
            with self.assertRaises(RuntimeError):
                facts.install_fields(engine)
            facts.install_fields(engine)
        self.assertEqual(calls, ["Sales Invoice", "Sales Invoice"])
        self.assertEqual(columns, set(held))

    def test_install_without_the_accounting_app_writes_nothing(self):
        create = mock.Mock()
        with mock.patch.dict(sys.modules, self._custom_field_module(create)):
            with self.assertRaises(facts.InvoiceFactsError):
                facts.install_fields(self._engine_with_meta({}, tables=False))
        create.assert_not_called()

    def test_the_patch_names_the_site_the_cause_and_the_repair(self):
        engine = self._engine_with_meta({})
        with mock.patch.dict(sys.modules, {"frappe": engine, **self._custom_field_module(mock.Mock())}):
            with self.assertRaises(RuntimeError) as caught:
                patch_module.execute()
        text = str(caught.exception)
        for part in ("t-cmp046.localhost", "InvoiceFactsError", f"run-patch --force {patch_module.PATCH}"):
            self.assertIn(part, text)

    def test_install_and_migration_run_the_patch(self):
        self.assertIn(f"{patch_module.PATCH}.execute", hooks.after_install)
        self.assertIn(patch_module.PATCH, hooks.never_skip_patches, "migrate --skip-failing must stop at it")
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
        # ADR-0177: a cancel puts back the stored stamp; nothing after posting writes it.
        self.assertEqual(events["before_cancel"], "change_engine.print_formats.uae_invoice_facts.keep_stamp_on_cancel")
        self.assertNotIn("before_update_after_submit", events)
        self.assertNotIn("uae_invoice_facts", str(hooks.doc_events["*"]))

    def test_existing_sites_get_the_stamp_field_and_a_migration_cannot_skip_it(self):
        # The engine logs a patch by its whole line and runs and never skips it by its first word
        # (patch_handler.py, execute_patch and should_never_skip, 15.131.0).
        lines = (CATALOGUE_PATH.parents[1] / "patches.txt").read_text(encoding="utf-8").splitlines()
        again = f"{patch_module.PATCH} #rules-stamp"
        self.assertGreater(lines.index(again), lines.index(patch_module.PATCH))
        self.assertIn(again.split(maxsplit=1)[0], hooks.never_skip_patches)


class TestTheStampIsOnlyTheServers(unittest.TestCase):
    """ADR-0177: only posting writes the stamp; every other save empties or keeps it."""

    FORGED = '{"rateCheck":"checked"}'

    def setUp(self):
        self.engine = _Engine()

    def test_a_draft_save_empties_a_sent_stamp_for_every_invoice(self):
        for changes in ({}, {"company": "Riyadh Co"}, {"is_return": 1}, {"is_debit_note": 1},
                        {"amended_from": "SINV-1"}, {"installed": facts.ALL_FIELDS + (STAMP,)}):
            with self.subTest(changes=changes):
                doc = _Invoice(**{STAMP: self.FORGED, **changes})
                facts.fill_defaults(doc, frappe_module=self.engine)
                self.assertEqual(getattr(doc, STAMP), "")

    def test_posting_a_note_or_another_country_empties_a_sent_stamp(self):
        for changes in ({"company": "Riyadh Co"}, {"is_return": 1}, {"is_debit_note": 1}):
            with self.subTest(changes=changes):
                doc = _Invoice(docstatus=1, **{STAMP: self.FORGED, **ANSWERED, **changes})
                facts.check_before_posting(doc, frappe_module=self.engine)
                self.assertEqual(getattr(doc, STAMP), "")
        facts.check_before_posting(_Invoice(company="Riyadh Co", installed=()), frappe_module=self.engine)

    def test_posting_overwrites_a_sent_stamp(self):
        doc = _Invoice(docstatus=1, **{STAMP: self.FORGED, **ANSWERED})
        facts.check_before_posting(doc, frappe_module=self.engine)
        self.assertNotEqual(getattr(doc, STAMP), self.FORGED)
        self.assertEqual(json.loads(getattr(doc, STAMP))["rateCheck"], "not_checked_rate_file_unsigned")

    def test_a_cancel_puts_back_the_stored_stamp(self):
        stored = _Invoice(docstatus=1, **{STAMP: '{"stored":1}'})
        doc = _Invoice(before=stored, docstatus=2, **{STAMP: self.FORGED})
        facts.keep_stamp_on_cancel(doc)
        self.assertEqual(getattr(doc, STAMP), '{"stored":1}')
        orphan = _Invoice(docstatus=2, **{STAMP: self.FORGED})
        facts.keep_stamp_on_cancel(orphan)
        self.assertEqual(getattr(orphan, STAMP), "")
        facts.keep_stamp_on_cancel(_Invoice(installed=(), docstatus=2))  # no field: nothing to do

    def test_a_stamp_that_cannot_be_built_refuses_posting(self):
        doc = _Invoice(docstatus=1, **ANSWERED)
        with mock.patch.object(facts.rules_stamp, "build", side_effect=ValueError("x")), \
                self.assertRaises(_Refused) as caught:
            facts.check_before_posting(doc, frappe_module=self.engine)
        self.assertEqual(str(caught.exception), DOCUMENT_LABELS["uae_rules_stamp_not_written"][1])
        self.assertIsNone(getattr(doc, STAMP))

    def test_the_cause_of_a_stamp_not_built_is_logged_without_a_path(self):
        # Review L3 (c301): logged before the refusal, at ERROR; a fixed cause in full, any other
        # error by its kind only (its text may hold a path or a value).
        logged = []
        self.engine.logger = lambda name: SimpleNamespace(error=lambda *args: logged.append((name, args)))
        refusal = DOCUMENT_LABELS["uae_rules_stamp_not_written"][1]
        for error, cause in ((facts.rules_stamp.StampNotWritten("rateFile.version: not a known form"),
                              "rateFile.version: not a known form"),
                             (OSError("/srv/bench/secret-file"), "OSError")):
            with self.subTest(cause=cause):
                logged.clear()
                with mock.patch.object(facts.rules_stamp, "build", side_effect=error), \
                        self.assertRaises(_Refused) as caught:
                    facts.check_before_posting(_Invoice(docstatus=1, **ANSWERED), frappe_module=self.engine)
                self.assertEqual(str(caught.exception), refusal)
                self.assertEqual(len(logged), 1)
                name, (form, text) = logged[0]
                self.assertEqual((name, form), ("change_engine", "CMP-046: rules stamp not written: %s"))
                self.assertTrue(text.startswith(cause), text)
                self.assertNotIn("/", text)
                self.assertNotIn("secret", text)
        self.engine.logger = None  # a log that fails never replaces the refusal
        with mock.patch.object(facts.rules_stamp, "build", side_effect=ValueError("x")), \
                self.assertRaises(_Refused) as caught:
            facts.check_before_posting(_Invoice(docstatus=1, **ANSWERED), frappe_module=self.engine)
        self.assertEqual(str(caught.exception), refusal)

    def test_a_cancel_puts_back_the_stored_six_facts(self):
        # Review L6 (c301, pre-existing): a cancel kept the caller's values for the six facts.
        stored_values = {**ANSWERED, SUPPLY: date(2026, 12, 20), AGENT: None}
        stored = _Invoice(docstatus=1, **stored_values)
        forged = dict.fromkeys(facts.ALL_FIELDS, "Yes") | {SUPPLY: "2027-01-31"}
        doc = _Invoice(before=stored, docstatus=2, **forged)
        facts.keep_stamp_on_cancel(doc)
        self.assertEqual({f: getattr(doc, f) for f in facts.ALL_FIELDS},
                         {f: stored_values[f] for f in facts.ALL_FIELDS})
        self.assertIs(type(doc.custom_uae_supply_date), date)  # as stored, never turned into text
        orphan = _Invoice(docstatus=2, **forged)  # no stored invoice (cannot happen at a cancel)
        facts.keep_stamp_on_cancel(orphan)
        self.assertEqual({f: getattr(orphan, f) for f in facts.ALL_FIELDS}, forged)
        partial = _Invoice(before=stored, installed=facts.ALL_FIELDS, docstatus=2, **forged)
        facts.keep_stamp_on_cancel(partial)  # facts installed, the stamp field not yet
        self.assertEqual(partial.custom_uae_supply_date, date(2026, 12, 20))
        bare = _Invoice(before=stored, installed=(), docstatus=2, **forged)
        facts.keep_stamp_on_cancel(bare)  # no field installed: nothing is put back
        self.assertEqual({f: getattr(bare, f) for f in facts.ALL_FIELDS}, forged)


if __name__ == "__main__":
    unittest.main()
