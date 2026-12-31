"""CMP-046 slice 2 (ADR-0142): the UAE tax invoice facts on the Sales Invoice, offline.

The fields, their suggested defaults on a UAE company's draft, the checks at posting, the install
patch, the hooks and the labels. The engine is a small fake: Company and Address countries,
``throw`` and ``msgprint``.
"""

from __future__ import annotations

import contextlib
from datetime import date, datetime, timedelta, timezone
import io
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
RC, RBB, AGENT, IS = (facts.FLAG_FIELDS[k] for k in (
    "reverse_charge", "raised_by_buyer", "agent_supply", "implementing_state_supply"))
PM = "custom_uae_profit_margin_scheme"  # ADR-0142 point 7; a literal, so the test is red without the field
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
                                                                     "Abu Dhabi office": "United Arab Emirates",
                                                                     "Paris office": "France",
                                                                     "Riyadh office": "Saudi Arabia",
                                                                     "No country office": None}).items()})
        self.db = SimpleNamespace(get_value=self._get_value,
                                  exists=lambda doctype, name: (doctype, name) in self.rows,
                                  get_single_value=lambda doctype, field: 0)  # tax rounding per row off
        self.unreadable = set()
        self.messages = []
        self.edited = {}  # an Address's ``modified``, by name: the last time its record was saved
        self.time_reads = []  # the Address records whose ``modified`` was read
        self.broken_reads = False  # every read of an Address's ``modified`` raises

    def _get_value(self, doctype, name, field):
        """The country for any other field (as before); an Address's ``modified`` from ``edited``."""
        if field == "modified":
            self.time_reads.append(name)
            if self.broken_reads:
                raise RuntimeError("the database read failed")
            return self.edited.get(name)
        return self.rows.get((doctype, name))

    session = SimpleNamespace(user="Administrator")

    def has_permission(self, doctype, ptype="read", doc=None, throw=False):
        name = doc if isinstance(doc, str) else getattr(doc, "name", None)  # a name, or a loaded record
        if doctype != "Customer" and (doctype, name) not in self.rows:
            self.messages.append(f"{doctype} {name} not found")  # the engine's throw shows it, also when caught
            raise LookupError("the engine loads the record and fails on a missing one")
        return ptype == "read" and name not in self.unreadable

    def get_doc(self, doctype, name):
        """The records the posting check copies the parties from (ADR-0142 point 8); any customer exists.
        Every company has a valid TRN: a draft whose UAE page would refuse it is warned (#1161 review M1)."""
        if doctype != "Customer" and (doctype, name) not in self.rows:
            raise LookupError(name)
        return SimpleNamespace(name=name, company_name=name, address_line1=f"{name} street",
                               country=self.rows.get((doctype, name)), tax_id=TRN if doctype == "Company" else None)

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
                "tax_id": TRN, "company_tax_id": TRN,  # as the engine fills it from the Company on a draft save
                "customer_address": "Dubai office", "shipping_address_name": "Dubai office",
                "company_address": "Dubai office",
                "posting_date": "2026-12-20", "is_return": 0, "is_debit_note": 0, "amended_from": None,
                **{f: None for f in facts.INSTALLED_FIELDS}}
        super().__init__(**{**base, **values})
        self.meta, self._before = _Meta(installed), before

    def get_doc_before_save(self):
        return self._before


def _answers(doc):
    return {f: getattr(doc, f) for f in facts.ANSWER_FIELDS}


def _stored(doc):
    """The values of an invoice, as the before-copy of its next save."""
    return {k: v for k, v in vars(doc).items() if not k.startswith("_") and k != "meta"}


# Every fact answered by a person, as at posting.
ANSWERED = {SUPPLY: "2026-12-20", REG: "Yes", RC: "No", RBB: "No", AGENT: "No", IS: "No", PM: "No"}
LATE = DOCUMENT_LABELS["uae_invoice_late_after_supply"][1]


def ANSWERED_BUT(field):
    """Every fact answered as at posting, except ``field``, which keeps the value it has."""
    return {k: v for k, v in ANSWERED.items() if k != field}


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
        self.assertEqual(_answers(doc), {REG: "Yes", RC: "", RBB: "No", AGENT: "No", IS: "No", PM: "No"})
        self.assertEqual(doc.custom_uae_answer_source, "c-cccc")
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
        self.assertEqual(_answers(doc), {REG: "No", RC: "Yes", IS: "yes", AGENT: "1", RBB: "نعم", PM: "No"})
        self.assertEqual(doc.custom_uae_answer_source, "pppppc")
        self.assertEqual(doc.custom_uae_supply_date, "2026-12-01")

    def test_a_suggestion_is_renewed_on_every_save_and_may_become_blank(self):
        first = self._fill(_Invoice())
        doc = self._fill(self._saved(first, tax_id=None, shipping_address_name="Paris office"))
        self.assertEqual(_answers(doc), {REG: "", RC: "", RBB: "No", AGENT: "No", IS: "", PM: "No"})
        # The address record itself changed country: the suggestion follows; nobody's answer is taken.
        self.engine.rows[("Address", "Dubai office")] = "France"
        doc = self._fill(self._saved(first))
        self.assertEqual((doc.custom_uae_buyer_vat_registered, doc.custom_uae_implementing_state_supply), ("", ""))

    def test_an_answer_a_person_changed_or_cleared_is_kept(self):
        first = self._fill(_Invoice())
        doc = self._fill(self._saved(first, **{IS: "Yes", AGENT: ""}))
        self.assertEqual((doc.custom_uae_implementing_state_supply, doc.custom_uae_agent_supply), ("Yes", ""))
        self.assertEqual(doc.custom_uae_answer_source, "c-cppc")
        doc = self._fill(self._saved(doc, tax_id=None))
        self.assertEqual((doc.custom_uae_implementing_state_supply, doc.custom_uae_agent_supply), ("Yes", ""),
                         "kept while the facts the answer rests on stand; a cleared answer stays blank")
        doc = self._fill(self._saved(doc, shipping_address_name="Paris office"))
        self.assertEqual((doc.custom_uae_implementing_state_supply, doc.custom_uae_agent_supply), ("", ""),
                         "the delivery address changed: asked again (ADR-0142 addendum 2)")

    def test_a_reverse_charge_suggestion_follows_the_buyer_answer(self):
        first = self._fill(_Invoice(tax_id=None, **{REG: "No"}))
        self.assertEqual(first.custom_uae_reverse_charge, "No")
        doc = self._fill(self._saved(first, **{REG: "Yes"}))
        self.assertEqual(doc.custom_uae_reverse_charge, "", "a registered buyer is asked again")

    def test_a_new_customer_or_an_amendment_asks_all_five_again(self):
        first = self._fill(_Invoice(**{REG: "Yes", RC: "No", IS: "Yes"}))
        doc = self._fill(self._saved(first, customer="CUST-2", tax_id=None))
        self.assertEqual(_answers(doc), {REG: "", RC: "", RBB: "No", AGENT: "No", IS: "No", PM: "No"})
        amended = self._fill(_Invoice(amended_from="SINV-1", **{**ANSWERED, SOURCE: "pppppp"}))
        self.assertEqual(_answers(amended), {REG: "Yes", RC: "", RBB: "No", AGENT: "No", IS: "No", PM: "No"})
        self.assertEqual(amended.custom_uae_supply_date, "2026-12-20", "the supply date is the user's to correct")

    def test_the_save_that_posts_clears_a_suggestion_whose_facts_changed_and_fills_nothing(self):
        first = self._fill(_Invoice())
        doc = self._fill(self._saved(first, docstatus=1, tax_id=None, shipping_address_name="Paris office"))
        self.assertEqual(_answers(doc), {REG: "", RC: "", RBB: "No", AGENT: "No", IS: "", PM: "No"})
        kept = self._fill(self._saved(first, docstatus=1, **{RC: "No"}))
        self.assertEqual(_answers(kept), {REG: "Yes", RC: "No", RBB: "No", AGENT: "No", IS: "No", PM: "No"})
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
        self.assertEqual(_answers(doc), {REG: "No", RC: "", RBB: "No", AGENT: "No", IS: "", PM: "No"})
        self.assertEqual(self._fill(_Invoice()).custom_uae_buyer_vat_registered, "")
        self.engine.unreadable.clear()
        self.assertEqual(self._fill(_Invoice()).custom_uae_buyer_vat_registered, "Yes")

    def test_a_record_of_who_answered_sent_by_the_client_is_ignored(self):
        # ADR-0142 D9: the engine keeps a value a client sends for a read-only field, so the hook never reads it.
        first = self._fill(_Invoice())
        self.assertEqual(first.custom_uae_answer_source, "c-cccc")
        # A forged "a person answered" over code's suggestions: they are still renewed when the facts change.
        doc = self._fill(self._saved(first, shipping_address_name="Paris office", **{SOURCE: "pppppp"}))
        self.assertEqual((doc.custom_uae_implementing_state_supply, doc.custom_uae_answer_source), ("", "c-cc-c"))
        # A forged "code suggested" over a person's answers: they are kept, never replaced by a suggestion.
        person = self._fill(self._saved(first, **{REG: "No", IS: "Yes"}))
        self.assertEqual(person.custom_uae_answer_source, "pcccpc")
        doc = self._fill(self._saved(person, **{SOURCE: "cccccc"}))
        self.assertEqual((doc.custom_uae_buyer_vat_registered, doc.custom_uae_implementing_state_supply), ("No", "Yes"))
        self.assertEqual(doc.custom_uae_answer_source, "pcccpc")
        # The save that posts: a forged "a person answered" does not keep a suggestion whose facts changed.
        posted = self._fill(self._saved(first, docstatus=1, shipping_address_name="Paris office", **{SOURCE: "pppppp"}))
        self.assertEqual(posted.custom_uae_implementing_state_supply, "", "cleared, so posting refuses it")

    def test_a_new_invoice_with_answers_is_judged_against_code_s_own_suggestion(self):
        # No stored record: a value equal to code's suggestion is code's; any other is a person's, whatever is sent.
        doc = self._fill(_Invoice(**{REG: "Yes", RBB: "Yes", IS: "No", SOURCE: "cccccc"}))
        self.assertEqual(doc.custom_uae_answer_source, "c-pccc")
        self.assertEqual(self._fill(_Invoice(**{SOURCE: "pppppp"})).custom_uae_answer_source, "c-cccc")

    def test_a_save_that_skips_the_defaults_stores_the_record_it_found(self):
        first = self._fill(_Invoice())
        for changes in ({"company": "Riyadh Co"}, {"is_return": 1}, {"docstatus": 2}):
            with self.subTest(changes=changes):
                doc = self._fill(self._saved(first, **{**changes, SOURCE: "pppppp"}))
                self.assertEqual(doc.custom_uae_answer_source, "c-cccc")
        self.assertEqual(self._fill(_Invoice(company="Riyadh Co", **{SOURCE: "pppppp"})).custom_uae_answer_source, "")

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

    def test_an_answer_changed_in_a_save_that_skips_the_defaults_stays_the_persons(self):
        # ADR-0142 point 1: code renews only its own suggestions. A person's answer to a question whose suggestion is
        # always "No" is kept on saves that skip the defaults.
        first = _Invoice()
        self._fill(first)
        self.assertEqual((getattr(first, RBB), getattr(first, SOURCE)), ("No", "c-cccc"))
        for field in (RBB, AGENT, PM):
            changed = "".join("p" if f == field else c for f, c in zip(facts.ANSWER_FIELDS, "c-cccc"))
            for away in ({"company": "Riyadh Co"}, {"is_return": 1}):
                for answer, record in (("Yes", changed), ("", changed), ("No", "c-cccc")):
                    with self.subTest(field=field, away=away, answer=answer):
                        moved = _Invoice(before=_Invoice(**_stored(first)),
                                         **{**_stored(first), **away, field: answer})
                        self._fill(moved)
                        self.assertEqual(getattr(moved, SOURCE), record)
                        back = _Invoice(before=_Invoice(**_stored(moved)),
                                        **{**_stored(moved), "company": "Gulf LLC", "is_return": 0})
                        self._fill(back)
                        self.assertEqual(getattr(back, field), answer)
        # A record that cannot be read stays as stored, as before.
        broken = _Invoice(before=_Invoice(**{**_stored(first), SOURCE: "c-c"}),
                          **{**_stored(first), SOURCE: "c-c", "company": "Riyadh Co", RBB: "Yes"})
        self._fill(broken)
        self.assertEqual(getattr(broken, SOURCE), "c-c")

    def test_an_answer_is_cleared_when_the_facts_it_rests_on_change(self):
        # Registration rests on the TRN and the billing address; Implementing State on both addresses; reverse charge on
        # both addresses and the buyer's answer. A cleared answer is asked at posting. On every save that suggests
        # nothing.
        first = self._fill(_Invoice())
        self.assertEqual((getattr(first, REG), getattr(first, IS), getattr(first, SOURCE)), ("Yes", "No", "c-cccc"))
        for no_defaults in ({"company": "Riyadh Co"}, {"is_return": 1}):
            for facts_changed, cleared in (({"tax_id": "100000000000011"}, (REG,)),
                                           ({"customer_address": "Abu Dhabi office"}, (REG, IS)),
                                           ({"shipping_address_name": "Abu Dhabi office"}, (IS,)), ({}, ())):
                with self.subTest(save=no_defaults, facts=facts_changed):
                    answers = {REG: "No", IS: "Yes"}
                    saved = self._fill(self._saved(first, **no_defaults, **answers, **facts_changed))
                    record = "".join("p" if f in cleared else c for f, c in zip(facts.ANSWER_FIELDS, "c-cccc"))
                    self.assertEqual(getattr(saved, SOURCE), record)
                    for field, answer in answers.items():
                        self.assertEqual(getattr(saved, field), "" if field in cleared else answer)
        # Code's own value stays as stored: renewed at the next UAE draft save, asked again by the save that posts.
        same = self._fill(self._saved(first, company="Riyadh Co", tax_id="100000000000011"))
        self.assertEqual((getattr(same, REG), getattr(same, SOURCE)), ("Yes", "c-cccc"))
        # Reverse charge and the buyer's answer.
        unregistered = self._fill(self._saved(self._fill(_Invoice(tax_id="")), **{REG: "No"}))
        self.assertEqual((getattr(unregistered, RC), getattr(unregistered, SOURCE)), ("No", "pccccc"))
        saved = self._fill(self._saved(unregistered, company="Riyadh Co", **{REG: "", RC: "Yes"}))
        self.assertEqual((getattr(saved, RC), getattr(saved, SOURCE)), ("", "ppcccc"))
        # Asked at posting: not suggested again.
        cleared = self._fill(self._saved(first, is_return=1, tax_id="100000000000011", **{REG: "No"}))
        draft = self._fill(self._saved(cleared, is_return=0))
        self.assertEqual((getattr(draft, REG), getattr(draft, SOURCE)), ("", "p-cccc"))
        with self.assertRaises(_Refused):
            facts.check_before_posting(self._fill(self._saved(draft, docstatus=1)), frappe_module=self.engine)
        # Not on a save that is not a draft's.
        cancelled = self._fill(self._saved(first, docstatus=2, tax_id="", **{REG: "No"}))
        self.assertEqual((getattr(cancelled, REG), getattr(cancelled, SOURCE)), ("No", "c-cccc"))

    def test_an_answer_is_kept_while_its_facts_stand(self):
        # A person's answer under code's letter is kept while its facts stand and its suggestion holds; checked at
        # posting.
        first = self._fill(_Invoice())
        saved = self._fill(self._saved(first, company="Riyadh Co", **{IS: "Yes"}))
        draft = self._fill(self._saved(saved, company="Gulf LLC"))
        self.assertEqual((getattr(draft, IS), getattr(draft, SOURCE)), ("Yes", "c-cccc"))
        again = self._fill(self._saved(draft))
        self.assertEqual(getattr(again, IS), "Yes")
        for delivery in ("Abu Dhabi office", "Paris office"):
            with self.subTest(delivery=delivery):
                moved = self._fill(self._saved(again, shipping_address_name=delivery))
                self.assertEqual((getattr(moved, IS), getattr(moved, SOURCE)), ("", "c-ccpc"))
                moved = self._fill(self._saved(moved))
                self.assertEqual(getattr(moved, IS), "")
                with self.assertRaises(_Refused):
                    facts.check_before_posting(self._fill(self._saved(moved, docstatus=1, **ANSWERED_BUT(IS))),
                                               frappe_module=self.engine)
        # Registration the same way, with the TRN and the billing address unchanged: kept, and posting refuses it.
        saved = self._fill(self._saved(first, is_return=1, **{REG: "No"}))
        draft = self._fill(self._saved(saved, is_return=0, **{SUPPLY: "2026-12-20"}))
        self.assertEqual((getattr(draft, REG), getattr(draft, SOURCE)), ("No", "cccccc"))
        with self.assertRaises(_Refused):
            facts.check_before_posting(self._fill(self._saved(draft, docstatus=1)), frappe_module=self.engine)

    def test_a_cleared_answer_is_refused_at_posting(self):
        # The save that posts keeps such an answer only when the stored invoice was a UAE draft that is not a note.
        first = self._fill(_Invoice())
        saved = self._fill(self._saved(first, company="Riyadh Co", **{IS: "Yes"}))
        posted = self._fill(self._saved(saved, company="Gulf LLC", docstatus=1, **ANSWERED_BUT(IS)))
        self.assertEqual((getattr(posted, IS), getattr(posted, SOURCE)), ("", "cpccpc"))
        with self.assertRaises(_Refused):
            facts.check_before_posting(posted, frappe_module=self.engine)
        draft = self._fill(self._saved(saved, company="Gulf LLC", **{SUPPLY: "2026-12-20", RC: "No"}))
        posted = self._fill(self._saved(draft, docstatus=1))
        self.assertEqual((getattr(posted, IS), getattr(posted, SOURCE)), ("Yes", "cpcccc"))
        facts.check_before_posting(posted, frappe_module=self.engine)

    def test_reverse_charge_is_cleared_when_either_address_changes_alone(self):
        # Its suggestion rests on the billing and the delivery address (and the buyer's answer), each on its own.
        unregistered = self._fill(self._saved(self._fill(_Invoice(tax_id="")), **{REG: "No"}))
        self.assertEqual((getattr(unregistered, RC), getattr(unregistered, SOURCE)), ("No", "pccccc"))
        for no_defaults in ({"company": "Riyadh Co"}, {"is_return": 1}):
            for moved, cleared in (({"customer_address": "Abu Dhabi office"}, True),
                                   ({"shipping_address_name": "Abu Dhabi office"}, True), ({}, False)):
                with self.subTest(save=no_defaults, moved=moved):
                    saved = self._fill(self._saved(unregistered, **no_defaults, **moved, **{RC: "Yes"}))
                    self.assertEqual((getattr(saved, RC), getattr(saved, SOURCE)),
                                     ("", "ppcccc") if cleared else ("Yes", "pccccc"))

    def test_a_kept_answer_is_cleared_when_its_suggestion_turns_blank(self):
        # The address record keeps its name and its country changes: the suggestion no longer holds, so it is asked.
        first = self._fill(_Invoice())
        saved = self._fill(self._saved(first, company="Riyadh Co", **{IS: "Yes"}))
        self.engine.rows[("Address", "Dubai office")] = "France"
        draft = self._fill(self._saved(saved, company="Gulf LLC"))
        self.assertEqual((getattr(draft, IS), getattr(draft, SOURCE)[4]), ("", "p"))

    def test_the_save_that_posts_keeps_such_an_answer_only_from_a_uae_draft_that_is_not_a_note(self):
        first = self._fill(_Invoice())
        given = self._fill(self._saved(first, company="Riyadh Co", **{IS: "Yes"}))
        self.assertEqual((getattr(given, IS), getattr(given, SOURCE)[4]), ("Yes", "c"))
        for stored, back, kept in (({}, {}, True), ({"is_return": 1}, {"is_return": 0}, False),
                                   ({"is_debit_note": 1}, {"is_debit_note": 0}, False), ({"docstatus": 1}, {}, False)):
            with self.subTest(stored=stored):
                saved = _Invoice(**{**_stored(given), "company": "Gulf LLC", **stored})
                posted = self._fill(self._saved(saved, docstatus=1, **back, **ANSWERED_BUT(IS)))
                self.assertEqual((getattr(posted, IS), getattr(posted, SOURCE)[4]), ("Yes", "c") if kept else ("", "p"))
                if not kept:
                    with self.assertRaises(_Refused):
                        facts.check_before_posting(posted, frappe_module=self.engine)

    def test_a_new_customer_asks_all_six_again_on_every_save(self):
        # ADR-0142 point 1: "When the customer changes, all five answers are asked again" (six today), also on a save
        # that suggests nothing; an answer typed in that same save too. Never on a posted or cancelled invoice.
        first = self._fill(self._saved(self._fill(_Invoice()),
                                       **{REG: "No", IS: "Yes", RBB: "Yes", SUPPLY: "2026-12-20"}))
        self.assertEqual(getattr(first, SOURCE), "pcpcpc")
        for no_defaults in ({"company": "Riyadh Co"}, {"is_return": 1}, {"is_debit_note": 1}):
            with self.subTest(save=no_defaults):
                saved = self._fill(self._saved(first, **no_defaults, customer="CUST-2", **{AGENT: "Yes"}))
                self.assertEqual((set(_answers(saved).values()), getattr(saved, SOURCE)), ({""}, "------"))
                self.assertEqual(getattr(saved, SUPPLY), "2026-12-20")
                with self.assertRaises(_Refused):  # straight to posting: nothing was suggested, so it is asked
                    facts.check_before_posting(self._fill(self._saved(saved, docstatus=1, is_return=0, is_debit_note=0,
                                                                      company="Gulf LLC")), frappe_module=self.engine)
                draft = self._fill(self._saved(saved, is_return=0, is_debit_note=0, company="Gulf LLC"))
                self.assertEqual((_answers(draft), getattr(draft, SOURCE)),
                                 ({REG: "Yes", RC: "", RBB: "No", AGENT: "No", IS: "No", PM: "No"}, "c-cccc"))
        # Two saves, and changed back: the first customer's answers do not return.
        for second in ({"customer": "CUST-2"}, {"customer": "CUST-1"}):
            with self.subTest(second=second):
                one = self._fill(self._saved(first, company="Riyadh Co", **({} if second["customer"] == "CUST-2"
                                                                            else {"customer": "CUST-2"})))
                two = self._fill(self._saved(one, **second))
                self.assertEqual((set(_answers(two).values()), getattr(two, SOURCE)), ({""}, "------"))
        # An invoice first saved for another company; a new customer still clears what it carries.
        other = self._fill(_Invoice(company="Riyadh Co", **ANSWERED))
        self.assertEqual(getattr(other, SOURCE), "cc--c-")
        other = self._fill(self._saved(other, customer="CUST-2"))
        self.assertEqual((set(_answers(other).values()), getattr(other, SOURCE)), ({""}, "------"))
        # The save that posts for another company clears them too; a posted or a cancelled invoice is not touched.
        posting = self._fill(self._saved(first, company="Riyadh Co", docstatus=1, customer="CUST-2"))
        self.assertEqual((set(_answers(posting).values()), getattr(posting, SOURCE)), ({""}, "------"))
        posted = _Invoice(**{**_stored(first), "company": "Riyadh Co", "docstatus": 1})
        for status in (1, 2):
            with self.subTest(status=status):
                doc = self._fill(self._saved(posted, docstatus=status, customer="CUST-2"))
                self.assertEqual((_answers(doc), getattr(doc, SOURCE)), (_answers(first), "pcpcpc"))

    def test_an_amendment_asks_all_six_again_on_its_first_save(self):
        # ADR-0142 point 1: "code asks all five answers again on its first save" (six today), also on a save that
        # suggests nothing; the date of supply stays as copied. Then suggested afresh on the next UAE draft save.
        for no_defaults in ({"company": "Riyadh Co"}, {"is_return": 1}, {"is_debit_note": 1}):
            with self.subTest(save=no_defaults):
                amended = self._fill(_Invoice(amended_from="SINV-1", **no_defaults, **{**ANSWERED, IS: "Yes",
                                                                                         SOURCE: "pppppp"}))
                self.assertEqual((set(_answers(amended).values()), getattr(amended, SOURCE)), ({""}, "------"))
                self.assertEqual(getattr(amended, SUPPLY), "2026-12-20")
                with self.assertRaises(_Refused):
                    facts.check_before_posting(self._fill(self._saved(amended, docstatus=1, is_return=0, is_debit_note=0,
                                                                      company="Gulf LLC")),
                                               frappe_module=self.engine)
                draft = self._fill(self._saved(amended, is_return=0, is_debit_note=0, company="Gulf LLC"))
                self.assertEqual((_answers(draft), getattr(draft, SOURCE)),
                                 ({REG: "Yes", RC: "", RBB: "No", AGENT: "No", IS: "No", PM: "No"}, "c-cccc"))
                # Only the first save: an answer given after it is kept while its facts stand.
                later = self._fill(self._saved(amended, **{IS: "Yes"}))
                back = self._fill(self._saved(later, is_return=0, is_debit_note=0, company="Gulf LLC"))
                self.assertEqual((getattr(back, IS), getattr(back, SOURCE)[4]), ("Yes", "c"))
        # Not an amendment: a new invoice for another company keeps what it carries.
        plain = self._fill(_Invoice(company="Riyadh Co", **ANSWERED))
        self.assertEqual((getattr(plain, REG), getattr(plain, SOURCE)), ("Yes", "cc--c-"))

    def test_an_answer_given_where_nothing_is_suggested_stays_tied_to_its_facts(self):
        # Registration, reverse charge and Implementing State given on a note or another company's draft, also after
        # being cleared there, are cleared or renewed when one of their facts changes later; posting then asks for them.
        first = self._fill(_Invoice())
        for no_defaults, back in (({"is_return": 1}, {"is_return": 0}),
                                  ({"company": "Riyadh Co"}, {"company": "Gulf LLC"})):
            with self.subTest(save=no_defaults):
                cleared = self._fill(self._saved(first, **no_defaults, shipping_address_name="Abu Dhabi office",
                                                 **{IS: "Yes"}))
                self.assertEqual((getattr(cleared, IS), getattr(cleared, SOURCE)[4]), ("", "p"))
                given = self._fill(self._saved(cleared, **{IS: "No"}))
                self.assertEqual(getattr(given, SOURCE)[4], "c")
                posted = self._fill(self._saved(given, docstatus=1, **back, shipping_address_name="Paris office",
                                                **ANSWERED_BUT(IS)))
                self.assertEqual(getattr(posted, IS), "")
                with self.assertRaises(_Refused):
                    facts.check_before_posting(posted, frappe_module=self.engine)
                # Registration: given again after being cleared, then the billing address moves abroad.
                cleared = self._fill(self._saved(first, **no_defaults, tax_id="100000000000011", **{REG: "No"}))
                self.assertEqual((getattr(cleared, REG), getattr(cleared, SOURCE)[0]), ("", "p"))
                given = self._fill(self._saved(cleared, **{REG: "Yes"}))
                posted = self._fill(self._saved(given, docstatus=1, **back, customer_address="Paris office",
                                                **ANSWERED_BUT(REG)))
                self.assertEqual(getattr(posted, REG), "")
                with self.assertRaises(_Refused):
                    facts.check_before_posting(posted, frappe_module=self.engine)
                # A first answer there, nobody's before: the same.
                blank = self._fill(self._saved(self._fill(_Invoice(shipping_address_name="Paris office")),
                                               **no_defaults, **{IS: "Yes"}))
                self.assertEqual(getattr(blank, SOURCE)[4], "c")
                moved = self._fill(self._saved(blank, shipping_address_name="Abu Dhabi office"))
                self.assertEqual((getattr(moved, IS), getattr(moved, SOURCE)[4]), ("", "p"))

    def test_an_answer_field_not_installed_keeps_the_stored_record(self):  # PR 1193 review Low 4
        first = self._fill(_Invoice())
        missing = _Invoice(before=_Invoice(**_stored(first)), installed=set(facts.INSTALLED_FIELDS) - {RBB},
                           **{**_stored(first), "company": "Riyadh Co", RBB: None})
        self._fill(missing)
        self.assertEqual(getattr(missing, SOURCE), "c-cccc")


def _label(field):
    return DOCUMENT_LABELS[facts.LABEL_KEYS[field]][1]


# The words that name the answers asked again; a fallback so that the other tests still run without the key.
ASKED_AGAIN = DOCUMENT_LABELS.get("uae_answers_asked_again", ("", "uae_answers_asked_again"))[1]


class TestAskedAgain(unittest.TestCase):
    """ADR-0142 addendum 2: an answer a person gave on a UAE draft is cleared and asked again when a fact it rests
    on changes afterwards, also on the save that posts; one given again in that same save is kept."""

    def setUp(self):
        self.engine = _Engine()

    def _fill(self, doc):
        facts.fill_defaults(doc, frappe_module=self.engine)
        return doc

    def _saved(self, doc, **changes):
        return self._fill(_Invoice(before=_Invoice(**_stored(doc)), **{**_stored(doc), **changes}))

    def _asked(self):
        return [m for m in self.engine.messages if ASKED_AGAIN in m]

    def _refusal(self, doc):
        with self.assertRaises(_Refused) as caught:
            facts.check_before_posting(doc, frappe_module=self.engine)
        return str(caught.exception)

    def test_a_person_s_answer_is_asked_again_when_a_fact_it_rests_on_changes(self):
        # Each answer's facts: registration the TRN and the billing address; reverse charge both addresses and the
        # buyer's answer; Implementing State both addresses. Another address record counts as a change.
        paris = self._fill(_Invoice(tax_id=None, customer_address="Paris office",
                                    shipping_address_name="Paris office"))
        dubai = self._fill(_Invoice())
        no_delivery = self._fill(_Invoice(shipping_address_name=None))
        abroad_billing = self._fill(_Invoice(customer_address="Paris office"))
        routes = (
            ("billing moved", paris, {RC: "No", IS: "No"}, {"customer_address": "Dubai office"}, (RC, IS)),
            ("both addresses moved", dubai, {IS: "Yes"},
             {"customer_address": "Abu Dhabi office", "shipping_address_name": "Abu Dhabi office"}, (IS,)),
            ("TRN changed", abroad_billing, {REG: "Yes"}, {"tax_id": "100000000000011"}, (REG,)),
            ("delivery set", no_delivery, {IS: "No"}, {"shipping_address_name": "Paris office"}, (IS,)),
        )
        for name, first, answers, moved, cleared in routes:
            with self.subTest(route=name):
                self.engine.messages.clear()
                given = self._saved(first, **answers)
                self.assertEqual({f: getattr(given, f) for f in answers}, answers)
                self.assertEqual(self._asked(), [])
                after = self._saved(given, **moved)
                for field in cleared:
                    self.assertEqual((getattr(after, field), getattr(after, SOURCE)[facts.ANSWER_FIELDS.index(field)]),
                                     ("", "p"), field)
                self.assertEqual(self._asked(), [ASKED_AGAIN + " " + ", ".join(_label(f) for f in facts.ANSWER_FIELDS
                                                                              if f in cleared)])
                again = self._saved(after)  # not suggested again: a person answers
                self.assertEqual({getattr(again, f) for f in cleared}, {""})
                refusal = self._refusal(self._saved(again, docstatus=1, **{SUPPLY: "2026-12-20"}))
                self.assertTrue(DOCUMENT_LABELS["uae_buyer_registration_missing"][1] in refusal if REG in cleared
                                else _label(cleared[-1]) in refusal)

    def test_a_person_s_answer_is_asked_again_even_when_code_would_now_suggest_the_same(self):
        # "No" typed while the invoice had no delivery address; a UAE delivery address is then chosen. Code would suggest
        # "No" on a new invoice, but the answer is the person's: it is cleared and asked again, never taken over.
        given = self._saved(self._fill(_Invoice(shipping_address_name=None)), **{IS: "No"})
        moved = self._saved(given, shipping_address_name="Abu Dhabi office")
        self.assertEqual((getattr(moved, IS), getattr(moved, SOURCE)[4], self._asked()),
                         ("", "p", [ASKED_AGAIN + " " + _label(IS)]))

    def test_a_cleared_buyer_answer_asks_reverse_charge_again_too(self):
        first = self._fill(_Invoice(tax_id=None))
        given = self._saved(first, **{REG: "No", RC: "Yes"})
        self.assertEqual(getattr(given, SOURCE), "ppcccc")
        after = self._saved(given, tax_id=TRN)
        self.assertEqual((getattr(after, REG), getattr(after, RC), getattr(after, IS), getattr(after, SOURCE)),
                         ("", "", "No", "ppcccc"))

    def test_an_answer_given_again_in_the_same_save_as_its_facts_is_kept(self):
        given = self._saved(self._fill(_Invoice(tax_id=None)), **{REG: "No", RC: "Yes"})
        both = self._saved(given, tax_id=TRN, **{REG: "Yes", RC: "No"})
        self.assertEqual((getattr(both, REG), getattr(both, RC), getattr(both, SOURCE)), ("Yes", "No", "ppcccc"))
        state = self._saved(self._fill(_Invoice()), **{IS: "Yes"})
        moved = self._saved(state, shipping_address_name="Paris office", **{IS: "No"})
        self.assertEqual((getattr(moved, IS), getattr(moved, SOURCE)[4]), ("No", "p"))
        # An answer a person cleared stays blank and is not named again.
        blank = self._saved(self._saved(self._fill(_Invoice()), **{IS: ""}), shipping_address_name="Paris office")
        self.assertEqual((getattr(blank, IS), getattr(blank, SOURCE)[4]), ("", "p"))
        self.assertEqual(self._asked(), [])

    def test_an_answer_typed_where_nothing_is_suggested_is_named_when_a_uae_draft_clears_it(self):
        typed = self._saved(self._fill(_Invoice()), is_return=1, **{IS: "Yes"})
        self.assertEqual(getattr(typed, SOURCE)[4], "c")
        home = self._saved(typed, is_return=0, shipping_address_name="Paris office")
        self.assertEqual((getattr(home, IS), self._asked()), ("", [ASKED_AGAIN + " " + _label(IS)]))

    def test_an_answer_cleared_with_no_fact_changed_is_not_named(self):
        # Reverse charge "Yes" typed on a note for a registered buyer: back on a UAE draft code has no suggestion for
        # it, so it is cleared as before; no fact changed, so the message does not say one did.
        typed = self._saved(self._fill(_Invoice()), is_return=1, **{RC: "Yes"})
        home = self._saved(typed, is_return=0)
        self.assertEqual((getattr(home, RC), self._asked()), ("", []))

    def test_a_fact_changed_by_the_save_that_posts_clears_the_answer_and_posting_is_refused(self):
        given = self._saved(self._fill(_Invoice()), **{IS: "Yes", RC: "No", SUPPLY: "2026-12-20"})
        facts.check_before_posting(self._saved(given, docstatus=1), frappe_module=self.engine)  # facts stand: posts
        posting = self._saved(given, docstatus=1, shipping_address_name="Abu Dhabi office")
        self.assertEqual((getattr(posting, IS), getattr(posting, SOURCE)[4]), ("", "p"))
        self.assertIn(_label(IS), self._refusal(posting))
        self.assertEqual(self._asked(), [ASKED_AGAIN + " " + _label(RC) + ", " + _label(IS)])

    def test_code_s_own_value_that_still_holds_is_not_asked_again(self):
        first = self._fill(_Invoice())
        moved = self._saved(first, tax_id="100000000000011", customer_address="Abu Dhabi office",
                            shipping_address_name="Abu Dhabi office")
        self.assertEqual((_answers(moved), getattr(moved, SOURCE)),
                         ({REG: "Yes", RC: "", RBB: "No", AGENT: "No", IS: "No", PM: "No"}, "c-cccc"))
        # The answers whose suggestion rests on no fact of the invoice are kept; a new customer asks them again.
        person = self._saved(first, **{RBB: "Yes", AGENT: "", PM: "Yes"})
        moved = self._saved(person, tax_id="", customer_address="Paris office", shipping_address_name="Paris office")
        self.assertEqual((getattr(moved, RBB), getattr(moved, AGENT), getattr(moved, PM)), ("Yes", "", "Yes"))
        self.assertEqual(self._asked(), [])

    def test_an_amendment_s_later_answer_is_asked_again_when_its_facts_change(self):
        amended = self._fill(_Invoice(amended_from="SINV-1", **{**ANSWERED, IS: "Yes", SOURCE: "pppppp"}))
        self.assertEqual(getattr(amended, IS), "No")
        given = self._saved(amended, **{IS: "Yes"})
        self.assertEqual(getattr(given, SOURCE)[4], "p")
        moved = self._saved(given, shipping_address_name="Paris office")
        self.assertEqual((getattr(moved, IS), getattr(moved, SOURCE)[4]), ("", "p"))

    def test_a_fact_changed_on_a_note_or_another_company_s_draft_still_asks_again(self):
        given = self._saved(self._fill(_Invoice()), **{IS: "Yes", REG: "Yes", SUPPLY: "2026-12-20"})
        self.assertEqual(getattr(given, SOURCE), "c-ccpc")
        for away, back in (({"is_return": 1}, {"is_return": 0}), ({"is_debit_note": 1}, {"is_debit_note": 0}),
                           ({"company": "Riyadh Co"}, {"company": "Gulf LLC"})):
            with self.subTest(away=away):
                kept = self._saved(given, **away)
                self.assertEqual((getattr(kept, IS), getattr(kept, SOURCE)), ("Yes", "c-ccpc"), "facts stand")
                moved = self._saved(given, **away, shipping_address_name="Abu Dhabi office")
                self.assertEqual((getattr(moved, IS), getattr(moved, SOURCE)), ("", "c-ccpc"))
                home = self._saved(moved, **back)
                self.assertEqual((getattr(home, IS), getattr(home, REG)), ("", "Yes"))
                self.assertIn(_label(IS), self._refusal(self._saved(home, docstatus=1, **ANSWERED_BUT(IS))))
                # A posted or cancelled invoice is never changed.
                posted = _Invoice(**{**_stored(given), **away, "docstatus": 1})
                cancelled = self._saved(posted, docstatus=2, shipping_address_name="Abu Dhabi office")
                self.assertEqual(getattr(cancelled, IS), "Yes")
        self.assertEqual(self._asked(), [], "said on a UAE draft only")


class TestAddressRecordEdited(unittest.TestCase):
    """ADR-0142 addendum 2: an address counts as changed also when its record was edited after the invoice was last
    saved; a person's answer that rests on it is asked again once after any edit of it, on every path. Times as the
    engine gives them: the stored invoice's as read from the database (a datetime), this save's own as set before the
    hooks run (a text), the Address's as read (a datetime)."""

    START = datetime(2026, 12, 31, 9, 0, 0)

    def setUp(self):
        self.engine = _Engine()
        self.seconds = 0

    def _tick(self):
        self.seconds += 1
        return self.START + timedelta(seconds=self.seconds)

    def _edit(self, address):
        """Any edit of the record (a phone number too): only its time moves, its country stays."""
        self.engine.edited[address] = self._tick()

    def _saved(self, doc, **changes):
        stored = _stored(doc)
        when = stored.get("modified")
        before = _Invoice(**{**stored, "modified": datetime.fromisoformat(when) if isinstance(when, str) else when})
        current = _Invoice(before=before, **{**stored, "modified": self._tick().isoformat(" "), **changes})
        facts.fill_defaults(current, frappe_module=self.engine)
        return current

    def _first(self, **values):
        doc = _Invoice(modified=self._tick().isoformat(" "), **values)
        facts.fill_defaults(doc, frappe_module=self.engine)
        return doc

    def _asked(self):
        return [m for m in self.engine.messages if ASKED_AGAIN in m]

    def _refusal(self, doc):
        with self.assertRaises(_Refused) as caught:
            facts.check_before_posting(doc, frappe_module=self.engine)
        return str(caught.exception)

    def _given(self, **answers):
        """A UAE draft, billing in Dubai and delivery in Abu Dhabi, every fact answered by a person or by code."""
        first = self._first(shipping_address_name="Abu Dhabi office")
        return self._saved(first, **{SUPPLY: "2026-12-20", **answers})

    def test_each_answer_resting_on_the_edited_address_is_asked_again_once(self):
        cases = (("Abu Dhabi office", (RC, IS)), ("Dubai office", (REG, RC, IS)))  # delivery; billing
        for address, cleared in cases:
            with self.subTest(edited=address):
                self.engine.messages.clear()
                given = self._saved(self._given(**{REG: ""}), **{REG: "Yes", RC: "Yes", IS: "Yes"})
                self.assertEqual(getattr(given, SOURCE), "ppccpc")
                self._edit(address)
                after = self._saved(given)
                self.assertEqual({f: getattr(after, f) for f in (REG, RC, IS)},
                                 {f: "" if f in cleared else getattr(given, f) for f in (REG, RC, IS)})
                self.assertEqual(getattr(after, SOURCE), "ppccpc", "still the person's to give")
                self.assertEqual(self._asked(), [ASKED_AGAIN + " " + ", ".join(_label(f) for f in cleared)])
                again = self._saved(after, **{REG: "Yes", RC: "Yes", IS: "Yes"})  # answered again: kept
                kept = self._saved(again)  # once per edit: the next saves keep the answers
                self.assertEqual((getattr(kept, REG), getattr(kept, RC), getattr(kept, IS)), ("Yes", "Yes", "Yes"))
                self.assertEqual(len(self._asked()), 1)
                facts.check_before_posting(self._saved(kept, docstatus=1), frappe_module=self.engine)  # posts

    def test_answers_that_rest_on_no_address_stay_and_code_s_own_values_follow_the_record(self):
        given = self._given(**{RBB: "Yes", AGENT: "", PM: "Yes", IS: "Yes"})
        self._edit("Abu Dhabi office")
        self._edit("Dubai office")
        after = self._saved(given)
        self.assertEqual((getattr(after, RBB), getattr(after, AGENT), getattr(after, PM)), ("Yes", "", "Yes"))
        self.assertEqual((getattr(after, IS), getattr(after, REG)), ("", "Yes"), "IS was a person's; REG code's")
        code = self._saved(self._given())  # code's own answers: renewed from the record, never asked
        self._edit("Dubai office")
        self.assertEqual(_answers(self._saved(code)), _answers(code))
        self.assertEqual(self._asked(), [ASKED_AGAIN + " " + _label(IS)])

    def test_an_answer_given_in_the_save_that_notices_the_edit_is_a_new_answer_and_stays(self):
        given = self._given(**{IS: "Yes"})
        self._edit("Abu Dhabi office")
        changed = self._saved(given, **{IS: "No"})
        self.assertEqual((getattr(changed, IS), self._asked()), ("No", []))
        # On a note's save too: given there, it is tied to its facts from then on and stays.
        note = self._saved(self._given(**{IS: "Yes"}), is_return=1)
        self._edit("Abu Dhabi office")
        typed = self._saved(note, **{IS: "No"})
        self.assertEqual((getattr(typed, IS), getattr(typed, SOURCE)[4]), ("No", "c"))
        blank = self._saved(self._saved(self._given(**{IS: ""})), is_return=1)  # cleared by a person
        self._edit("Abu Dhabi office")
        typed = self._saved(blank, **{IS: "Yes"})
        self.assertEqual((getattr(typed, IS), getattr(typed, SOURCE)[4]), ("Yes", "c"))

    def test_the_save_that_posts_notices_the_edit_and_one_round_of_draft_saves_lets_it_post(self):
        given = self._given(**{IS: "Yes", RC: "No"})
        self._edit("Abu Dhabi office")
        posting = self._saved(given, docstatus=1)
        self.assertEqual((getattr(posting, IS), getattr(posting, RC)), ("", ""))
        self.assertIn(_label(IS), self._refusal(posting))
        # A refused posting is rolled back: the stored draft is still ``given``. The way out: save the draft.
        cleared = self._saved(given)
        self.assertEqual(getattr(cleared, IS), "")
        answered = self._saved(cleared, **{IS: "Yes", RC: "No"})
        facts.check_before_posting(self._saved(answered, docstatus=1), frappe_module=self.engine)
        # Or give another answer in that draft save: it is new and stays.
        other = self._saved(given, **{IS: "No"})
        facts.check_before_posting(self._saved(other, docstatus=1, **{RC: "No"}), frappe_module=self.engine)

    def test_a_note_s_or_another_company_s_save_notices_the_edit_too(self):
        for away in ({"is_return": 1}, {"is_debit_note": 1}, {"company": "Riyadh Co"}):
            with self.subTest(away=away):
                given = self._given(**{IS: "Yes", RC: "No"})
                kept = self._saved(given, **away)
                self.assertEqual(getattr(kept, IS), "Yes", "no edit: kept")
                self._edit("Abu Dhabi office")
                moved = self._saved(kept, **away)
                letters = getattr(moved, SOURCE)[1] + getattr(moved, SOURCE)[4]
                self.assertEqual((getattr(moved, IS), getattr(moved, RC), letters), ("", "", "pp"))
                home = self._saved(moved, is_return=0, is_debit_note=0, company="Gulf LLC")
                self.assertEqual(getattr(home, IS), "")
                self.assertIn(_label(IS), self._refusal(self._saved(home, docstatus=1)))
        # An answer given on a UAE company's note is recorded under code's letter; an edit after it asks it again.
        typed = self._saved(self._given(), is_return=1, **{IS: "Yes"})
        self.assertEqual(getattr(typed, SOURCE)[4], "c")
        self._edit("Abu Dhabi office")
        self.assertEqual(getattr(self._saved(typed), IS), "")
        self.assertEqual(self._asked(), [], "said on a UAE draft only")
        # Back on the UAE draft straight after the edit: cleared there, and named.
        home = self._saved(typed, is_return=0)
        self.assertEqual((getattr(home, IS), getattr(home, SOURCE)[4]), ("", "p"))
        self.assertEqual(self._asked(), [ASKED_AGAIN + " " + _label(IS)])

    def test_times_that_cannot_be_compared_count_as_not_edited_so_nobody_is_stuck(self):
        given = self._given(**{IS: "Yes"})
        stamp = datetime.fromisoformat(given.modified)
        for name, edited, invoice in (("same time", stamp, {}), ("before the last save", stamp.replace(second=0), {}),
                                      ("not a time", "yesterday", {}), ("no time", None, {}),
                                      ("text", (stamp.replace(microsecond=1)).isoformat(" "), {"modified": None})):
            with self.subTest(name):
                self.engine.edited["Abu Dhabi office"] = edited
                self.assertEqual(getattr(self._saved(_Invoice(**{**_stored(given), **invoice})), IS), "Yes")
        self.engine.edited["Abu Dhabi office"] = stamp.replace(microsecond=1, tzinfo=timezone.utc)
        self.assertEqual(getattr(self._saved(given), IS), "Yes", "a time with a zone cannot be compared")
        self.engine.edited["Abu Dhabi office"] = stamp.replace(microsecond=1).isoformat(" ")
        self.assertEqual(getattr(self._saved(given), IS), "", "a time given as text is read")
        # A record that no longer exists has no time: nothing is asked (the engine itself refuses a link to it).
        engine = self.engine = _Engine()
        given = self._given(**{IS: "Yes", RC: "No"})
        self._edit("Abu Dhabi office")
        del engine.rows[("Address", "Abu Dhabi office")]
        saved = self._saved(self._saved(given))
        self.assertEqual(getattr(saved, IS), "Yes")
        self.assertNotIn(_label(IS), " ".join(engine.messages))
        self.assertNotIn("not found", " ".join(engine.messages))
        # A time later than this save's own (a clock set back) is used only once that time has passed: asked once.
        self.engine = _Engine()
        given = self._given(**{IS: "Yes"})
        self.engine.edited["Abu Dhabi office"] = datetime.fromisoformat(given.modified).replace(minute=30)
        early = self._saved(given)
        self.assertEqual(getattr(early, IS), "Yes")
        self.seconds += 40 * 60
        late = self._saved(early)
        self.assertEqual((getattr(late, IS), getattr(self._saved(late, **{IS: "Yes"}), IS)), ("", "Yes"))

    def test_one_read_per_address_and_save_and_none_without_a_person_s_answer_to_protect(self):
        same = self._saved(self._first(), **{IS: "Yes", RC: "No"})  # billing and delivery: one record
        self.engine.time_reads.clear()
        self._saved(same)
        self.assertEqual(self.engine.time_reads, ["Dubai office"])
        code = self._given()  # code's own answers only
        self.engine.time_reads.clear()
        self._saved(code)
        self._saved(code, docstatus=1)
        self._saved(code, is_return=1)
        self._saved(code, shipping_address_name="Paris office", **{IS: "Yes"})  # a fact changed: no time needed
        cleared = self._saved(code, is_return=1, **{IS: ""})  # code's value cleared on a note: blank, code's letter
        self.assertEqual((getattr(cleared, IS), getattr(cleared, SOURCE)[4]), ("", "c"))
        self._edit("Abu Dhabi office")
        self.assertEqual(getattr(self._saved(cleared, is_return=0), SOURCE)[4], "c")
        self._saved(_Invoice(**{**_stored(same), "modified": None}))  # no time of the stored invoice: no comparison
        self.assertEqual(self.engine.time_reads, [])
        # Another market's draft: no read, and a typed answer stays as before.
        riyadh = self._first(company="Riyadh Co", **{IS: "Yes"})
        self._edit("Dubai office")
        self.engine.time_reads.clear()
        self.assertEqual(getattr(self._saved(self._saved(riyadh)), IS), "Yes")
        self.assertEqual(self.engine.time_reads, [])

    def test_an_address_the_saving_user_may_not_read_is_asked_again_once_and_nothing_of_it_is_shown(self):
        # The delivery address: posting needs no right to read it (the billing address is refused at posting to a user
        # who may not read it, ADR-0142 point 8). Its time is compared on the server; the message is the one any
        # change of a fact gives, word for word the one a user who may read it gets.
        said = []
        for hidden in (False, True):
            with self.subTest(hidden=hidden):
                self.engine = _Engine()
                given = self._given(**{IS: "Yes", RC: "No"})
                if hidden:
                    self.engine.unreadable.add("Abu Dhabi office")  # from here on the saving user may not read it
                quiet = self._saved(given)  # not edited: nothing asked
                self.assertEqual((getattr(quiet, IS), getattr(quiet, RC)), ("Yes", "No"))
                self.assertEqual(self._asked(), [])
                self._edit("Abu Dhabi office")
                after = self._saved(quiet)
                self.assertEqual((getattr(after, IS), getattr(after, RC)), ("", ""))
                self.assertEqual(self._asked(), [ASKED_AGAIN + " " + ", ".join(_label(f) for f in (RC, IS))])
                kept = self._saved(self._saved(after, **{IS: "Yes", RC: "No"}))  # answered again, saved: kept
                self.assertEqual((getattr(kept, IS), getattr(kept, RC)), ("Yes", "No"))
                self._edit("Abu Dhabi office")  # edited again, then posted straight away: refused
                self.assertIn(_label(IS), self._refusal(self._saved(kept, docstatus=1)))
                way_out = self._saved(kept)  # save the draft, answer again, save, post
                again = self._saved(way_out, **{IS: "Yes", RC: "No"})
                facts.check_before_posting(self._saved(again, docstatus=1), frappe_module=self.engine)
                said.append(list(self.engine.messages))
                for part in ("Abu Dhabi", "United Arab Emirates", "France", "Address", "not found", "read"):
                    self.assertNotIn(part, " ".join(self.engine.messages))
        self.assertEqual(said[0], said[1], "the user who may not read it is told nothing more or less")

    def test_a_read_that_fails_stops_a_uae_draft_save_and_asks_again_on_a_save_that_skips_the_defaults(self):
        given = self._given(**{IS: "Yes", RC: "No"})
        self._edit("Abu Dhabi office")
        self.engine.broken_reads = True
        for state in ({}, {"docstatus": 1}):  # a UAE draft save, the save that posts: fail closed
            with self.subTest(state=state), self.assertRaises(RuntimeError):
                self._saved(given, **state)
        for away in ({"company": "Riyadh Co"}, {"is_return": 1}):  # the stored invoice is a UAE company's draft
            with self.subTest(away=away):
                self.engine.messages.clear()
                saved = self._saved(given, **away)  # never stops this save
                self.assertEqual(getattr(saved, IS), "", "asked again")
                self.assertEqual(self._asked(), [], "quietly, as on every save that skips the defaults")
                self.assertEqual(getattr(saved, SOURCE), getattr(given, SOURCE), "still the person's to give")
                # Nobody is stuck: back on the UAE draft, answered again, saved, posted.
                self.engine.broken_reads = False
                back = self._saved(saved, **{"company": "Gulf LLC", "is_return": 0})
                again = self._saved(back, **{IS: "Yes", RC: "No"})
                facts.check_before_posting(self._saved(again, docstatus=1), frappe_module=self.engine)
                self.engine.broken_reads = True
        # A draft that was never a UAE company's: a failed read changes nothing.
        self.engine.broken_reads = False
        riyadh = self._saved(self._first(company="Riyadh Co"), **{IS: "Yes"})
        self._edit("Dubai office")
        self.engine.broken_reads = True
        self.assertEqual(getattr(self._saved(riyadh), IS), "Yes")
        # An answer a person gave while the draft was a UAE company's is asked again after a failed read on every
        # later save, also once the draft is saved for another company, and one round then posts.
        self.engine.broken_reads = False
        moved = self._saved(self._given(**{IS: "Yes", RC: "No"}), company="Riyadh Co")
        self.assertEqual(getattr(moved, IS), "Yes")
        self._edit("Abu Dhabi office")
        self.engine.broken_reads = True
        self.engine.messages.clear()
        again = self._saved(moved)
        self.assertEqual((getattr(again, IS), getattr(again, SOURCE)), ("", getattr(moved, SOURCE)))
        self.assertEqual(self._asked(), [])
        self.engine.broken_reads = False
        back = self._saved(self._saved(again, company="Gulf LLC"), **{IS: "Yes", RC: "No"})
        facts.check_before_posting(self._saved(back, docstatus=1), frappe_module=self.engine)
        # A note of another market with an answer typed on it: a failed read of its company counts as not the UAE's.
        self.engine.broken_reads = False
        note = self._saved(self._first(company="Riyadh Co", is_return=1), **{IS: "Yes"})
        self._edit("Dubai office")
        self.engine.db.get_value = mock.Mock(side_effect=RuntimeError("the database read failed"))
        self.assertEqual(getattr(self._saved(note), IS), "Yes")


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
                doc = _Invoice(customer_address=address, **{**ANSWERED, REG: "No", "tax_id": None})
                if address in ("gone", "Paris office"):  # its parties cannot be copied (ADR-0142 point 8)
                    self.assertEqual(self._refusal(doc), DOCUMENT_LABELS["uae_party_facts_not_readable"][1])
                elif not address:  # the UAE page would refuse it for good (the partner's answer of 2026-12-29)
                    self.assertEqual(self._refusal(doc), DOCUMENT_LABELS["uae_buyer_details_missing"][1])
                else:
                    self._post(doc)

    def test_every_reason_is_given_at_once(self):
        message = self._refusal(_Invoice(tax_id=None, **{REG: "Yes"}))
        for code in ("uae_supply_date_missing", "uae_buyer_trn_missing", "uae_special_cases_missing"):
            self.assertIn(DOCUMENT_LABELS[code][1], message)

    def test_a_site_without_the_fields_cannot_post_a_uae_invoice(self):
        for installed in (facts.ALL_FIELDS[:-1], facts.ALL_FIELDS):
            with self.subTest(installed=len(installed)):
                self.assertEqual(self._refusal(_Invoice(installed=installed, **ANSWERED)),
                                 DOCUMENT_LABELS["uae_invoice_facts_not_installed"][1])

    def test_a_special_case_answered_yes_posts_and_the_page_refuses_it(self):
        self._post(_Invoice(**{**ANSWERED, RC: "Yes"}))

    def test_other_companies_and_notes_post_unchecked(self):
        for doc in (_Invoice(company="Riyadh Co"), _Invoice(is_return=1), _Invoice(is_debit_note=1),
                    _Invoice(company="Riyadh Co", installed=())):
            self._post(doc)


class TestProfitMarginScheme(unittest.TestCase):
    """ADR-0142 point 7: a further Yes / No answer, default ``No``; ``Yes`` is refused (Executive Regulation
    Art. 29(7) asks for an invoice without the VAT amount; its wording is still a question for the lawyer)."""

    def setUp(self):
        self.engine = _Engine()

    def _fill(self, doc):
        facts.fill_defaults(doc, frappe_module=self.engine)
        return doc

    def _refusal(self, doc):
        with self.assertRaises(_Refused) as caught:
            facts.check_before_posting(doc, frappe_module=self.engine)
        return str(caught.exception)

    def test_it_is_the_last_special_case_and_code_suggests_no_on_a_draft_only(self):
        self.assertEqual(facts.ANSWER_FIELDS[-1], PM)
        self.assertIn(PM, facts.FLAG_FIELDS.values())
        self.assertEqual(self._fill(_Invoice()).custom_uae_profit_margin_scheme, "No")
        for doc in (_Invoice(docstatus=1), _Invoice(company="Riyadh Co"), _Invoice(is_return=1)):
            with self.subTest(doc=(doc.docstatus, doc.company, doc.is_return)):
                self.assertIsNone(self._fill(doc).custom_uae_profit_margin_scheme, "nothing filled")

    def test_a_person_s_yes_or_blank_is_kept_and_a_new_customer_asks_again(self):
        first = self._fill(_Invoice())
        for value in ("Yes", ""):
            with self.subTest(value=value):
                doc = self._fill(TestDefaults._saved(None, first, **{PM: value}))
                self.assertEqual((doc.custom_uae_profit_margin_scheme, doc.custom_uae_answer_source[-1]), (value, "p"))
        person = self._fill(TestDefaults._saved(None, first, **{PM: "Yes"}))
        renewed = self._fill(TestDefaults._saved(None, person, customer="CUST-2"))
        self.assertEqual((renewed.custom_uae_profit_margin_scheme, renewed.custom_uae_answer_source[-1]), ("No", "c"))

    def test_a_record_stored_before_this_answer_keeps_who_gave_the_other_five(self):
        # A draft saved before the patch: five letters, the new column blank. Code's suggestions are still
        # renewed, a cleared answer stays cleared, and only the new answer is suggested.
        stored = _Invoice(**{REG: "Yes", RC: "", RBB: "No", AGENT: "", IS: "No", PM: None, SOURCE: "c-cpc"})
        values = {k: v for k, v in vars(stored).items() if not k.startswith("_") and k != "meta"}
        doc = self._fill(_Invoice(before=stored, **{**values, "shipping_address_name": "Paris office"}))
        self.assertEqual(_answers(doc), {REG: "Yes", RC: "", RBB: "No", AGENT: "", IS: "", PM: "No"})
        self.assertEqual(doc.custom_uae_answer_source, "c-cp-c")
        for broken in ("c-c", "c-cpcxx", "c-cpz"):
            with self.subTest(broken=broken):
                old = _Invoice(**{**values, SOURCE: broken})
                again = self._fill(_Invoice(before=old, **{**values, SOURCE: broken}))
                # Read as nobody's: the cleared agent answer is filled again (what the five-letter rule prevents above).
                self.assertEqual(again.custom_uae_answer_source, "p-pcpc")

    def test_a_five_letter_record_reads_the_sixth_answer_as_nobody_s_never_code_s(self):
        # #1160 review Low c: a sixth answer stored beside a five-letter record (written while the old code
        # still ran on a worker) is a person's; read as code's, the person's Yes would become code's No.
        stored = {**_stored(_Invoice()), REG: "Yes", RC: "", RBB: "No", AGENT: "No", IS: "No", PM: "Yes",
                  SOURCE: "c-ccc"}
        doc = self._fill(_Invoice(before=_Invoice(**stored), **stored))
        self.assertEqual((doc.custom_uae_profit_margin_scheme, doc.custom_uae_answer_source), ("Yes", "c-cccp"))

    def test_posting_refuses_a_blank_and_a_yes(self):
        self.assertEqual(self._refusal(_Invoice(docstatus=1, **{**ANSWERED, PM: None})),
                         f"{DOCUMENT_LABELS['uae_special_cases_missing'][1]} "
                         f"({DOCUMENT_LABELS['uae_field_profit_margin_scheme'][1]})")
        for value in ("Yes", "yes", "نعم"):
            with self.subTest(value=value):
                expected = ("uae_profit_margin_scheme_unsupported" if value == "Yes" else "uae_special_cases_missing")
                self.assertIn(DOCUMENT_LABELS[expected][1], self._refusal(_Invoice(**{**ANSWERED, PM: value})))
        facts.check_before_posting(_Invoice(**ANSWERED), frappe_module=self.engine)
        self.assertEqual(facts.posting_refusals(_Invoice(**{**ANSWERED, PM: "Yes"})),
                         ["uae_profit_margin_scheme_unsupported"])

    def test_the_words_name_the_scheme_in_both_languages_and_wait_for_the_native_review(self):
        group = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))["groups"]["documents"]
        for key in ("uae_field_profit_margin_scheme", "uae_profit_margin_scheme_unsupported"):
            with self.subTest(key=key):
                self.assertIs(group[key]["reviewed"], False)
                self.assertTrue(group[key]["ar"].strip() and group[key]["en"].strip())
        self.assertIn("profit margin", group["uae_special_cases_missing"]["en"])
        self.assertIn("هامش الربح", group["uae_special_cases_missing"]["ar"])

    def test_its_own_patch_adds_it_to_sites_that_already_ran_the_first_one(self):
        from change_engine.patches import cmp_046_uae_profit_margin as second

        self.assertEqual(second.PATCH, "change_engine.patches.cmp_046_uae_profit_margin")
        self.assertIn(second.PATCH, hooks.never_skip_patches)
        lines = (CATALOGUE_PATH.parents[1] / "patches.txt").read_text(encoding="utf-8").splitlines()
        self.assertGreater(lines.index(second.PATCH), lines.index(patch_module.PATCH))
        # A fresh install runs the first patch, which installs every field; the second is then marked done.
        self.assertIn(PM, [row["fieldname"] for row in facts.field_definitions()])
        engine = TestFieldsAndInstall._engine_with_meta(None, {})
        with mock.patch.dict(sys.modules, {"frappe": engine, **TestFieldsAndInstall._custom_field_module(
                None, mock.Mock())}):
            with self.assertRaises(RuntimeError) as caught:
                second.execute()
        self.assertIn(f"run-patch --force {second.PATCH}", str(caught.exception))


class TestMessagesInThePersonsLanguage(unittest.TestCase):
    """CMP-046: every message of this module in the person's language, from the catalogue: Arabic when the engine's
    language for the request starts with "ar", English otherwise (as ``i18n.hijri_fields``). In Arabic a name or
    number inside the words is isolated and a list takes the Arabic comma; the English words stay as they were."""

    def _engine(self, lang):
        engine = _Engine()
        engine.local = SimpleNamespace(lang=lang)
        return engine

    def test_the_language_is_the_engine_s_language_for_the_request(self):
        for lang, arabic in (("ar", True), ("ar-AE", True), ("AR", True), (" ar ", True), ("en", False),
                             ("en-US", False), ("fr", False), ("", False), (None, False), (1, False)):
            with self.subTest(lang=lang):
                self.assertIs(facts._Words(self._engine(lang)).arabic, arabic)
        self.assertFalse(facts._Words(_Engine()).arabic, "no language: English")
        self.assertFalse(facts._Words(None).arabic)

    def test_the_answers_asked_again_are_named_in_arabic(self):
        for lang, index, comma in (("ar", 0, "\u060c "), ("en", 1, ", ")):
            with self.subTest(lang=lang):
                engine = self._engine(lang)
                first = _Invoice(**{SUPPLY: "2026-12-20", REG: "Yes", RC: "Yes", IS: "Yes"})
                facts.fill_defaults(first, frappe_module=engine)
                moved = _Invoice(before=_Invoice(**_stored(first)), **{**_stored(first),
                                                                         "shipping_address_name": "Paris office"})
                facts.fill_defaults(moved, frappe_module=engine)
                self.assertEqual(engine.messages, [DOCUMENT_LABELS["uae_answers_asked_again"][index] + " " + comma.join(
                    DOCUMENT_LABELS[facts.LABEL_KEYS[f]][index] for f in (RC, IS))])

    def test_a_refusal_at_posting_names_each_blank_answer_in_arabic(self):
        engine = self._engine("ar")
        with self.assertRaises(_Refused) as caught:
            facts.check_before_posting(_Invoice(docstatus=1, **{**ANSWERED, RC: None, IS: None}), frappe_module=engine)
        names = "\u060c ".join(DOCUMENT_LABELS[facts.LABEL_KEYS[f]][0] for f in (RC, IS))
        self.assertEqual(str(caught.exception), DOCUMENT_LABELS["uae_special_cases_missing"][0] + f" ({names})")

    def test_the_draft_warnings_are_in_arabic(self):
        engine = self._engine("ar-AE")
        facts.fill_defaults(_Invoice(**{SUPPLY: "2026-12-05"}), frappe_module=engine)
        self.assertEqual(engine.messages, [DOCUMENT_LABELS["uae_invoice_late_after_supply"][0]])
        engine.messages.clear()
        facts.fill_defaults(_Invoice(advances=[SimpleNamespace(allocated_amount=50.0)]), frappe_module=engine)
        self.assertEqual(engine.messages, [DOCUMENT_LABELS["uae_invoice_posts_but_will_not_print"][0] + " "
                                           + DOCUMENT_LABELS["uae_advance_allocated_unsupported"][0]])

    def test_a_name_or_number_inside_arabic_words_is_isolated_and_the_english_is_unchanged(self):
        from change_engine.print_formats.uae_note_compare import CHARGE_EXCEEDS
        from change_engine.print_formats.uae_vat_account import NUMBERED, OTHER_TAX

        def words(key, index):
            return DOCUMENT_LABELS[key][index]

        numbered = sorted(NUMBERED)[0]
        rows = ['"City Fee"', "#2"]
        accounts = ['"Output VAT"', '"Fees"']
        cases = (
            ([numbered], {"named_number": "2300"}, None,
             lambda i, v, j: f"{words(numbered, i)} {words('uae_vat_account_number', i)} {v('2300')}"),
            ([OTHER_TAX], {"typed_row_names": rows}, None,
             lambda i, v, j: f"{words(OTHER_TAX, i)} {words('uae_tax_row_typed_rows', i)} {j(v(r) for r in rows)}"),
            ([CHARGE_EXCEEDS], {}, accounts,
             lambda i, v, j: f"{words(CHARGE_EXCEEDS, i)} {j(v(a) for a in accounts)}"),
            ([facts.SUPPLIER_TRN_NEEDED], {"vat_mark": ("uae_vat_mark_tax_row", 2)}, None,
             lambda i, v, j: (f"{words(facts.SUPPLIER_TRN_NEEDED, i)} {words('uae_vat_mark_found', i)} "
                              f"{words('uae_vat_mark_tax_row', i)} {v(2)}.")),
            ([facts.SUPPLIER_TRN_NEEDED], {"vat_mark": ("uae_vat_mark_yes_to", RC)}, None,
             lambda i, v, j: (f"{words(facts.SUPPLIER_TRN_NEEDED, i)} {words('uae_vat_mark_found', i)} "
                              f"{words('uae_vat_mark_yes_to', i)} {words(facts.LABEL_KEYS[RC], i)}.")),
        )
        for codes, patched, named, expected in cases:
            for lang, index, value, join in (
                    ("ar", 0, lambda t: f"\u2068{t}\u2069", "\u060c ".join), ("en", 1, str, ", ".join)):
                with self.subTest(code=codes[0], lang=lang), contextlib.ExitStack() as stack:
                    for name, result in patched.items():
                        stack.enter_context(mock.patch.object(facts, name, return_value=result))
                    with self.assertRaises(_Refused) as caught:
                        facts._refuse(self._engine(lang), _Invoice(**ANSWERED), codes, ([], [], []), named)
                    self.assertEqual(str(caught.exception), expected(index, value, join))

    def test_a_message_that_cannot_be_put_together_never_stops_a_save(self):
        engine = self._engine("ar")
        facts._say(engine, ["no_such_code"])
        facts._warn_asked_again(engine, ["no_such_field"])
        self.assertEqual(engine.messages, [])

    def test_every_arabic_word_of_a_uae_message_is_there_names_no_engine_and_no_english_answer(self):
        group = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))["groups"]["documents"]
        keys = [key for key in group if key.startswith("uae_")]
        self.assertGreater(len(keys), 100)
        for key in keys:
            with self.subTest(key=key):
                arabic = group[key]["ar"]
                self.assertTrue(arabic.strip())
                for word in ("Frappe", "ERPNext", "frappe", "erpnext", "Yes", "No "):
                    self.assertNotIn(word, arabic)
        self.assertIn("«نعم»", group["uae_vat_mark_yes_to"]["ar"])


# The code is on the site, the second patch has not run: every field but the profit margin answer.
WINDOW = tuple(f for f in facts.INSTALLED_FIELDS if f != PM)


class TestHalfInstalled(unittest.TestCase):
    """#1160 review M1: while a field is not installed yet, a draft keeps who gave each installed answer, and a
    record of who answered that a client sends is never stored, whatever the save."""

    # A UAE draft saved by the code before this answer: five letters, the sixth column not there.
    OLD = {**_stored(_Invoice()), REG: "Yes", RC: "", RBB: "No", AGENT: "No", IS: "No", PM: None, SOURCE: "c-ccc"}

    def setUp(self):
        self.engine = _Engine()

    def _save(self, stored, installed=facts.INSTALLED_FIELDS, **changes):
        """Save the invoice whose stored values are ``stored`` again, with ``changes``, on a site holding
        ``installed``; return what the site then holds: a field without a column keeps nothing."""
        doc = _Invoice(before=_Invoice(installed=installed, **stored), installed=installed, **{**stored, **changes})
        facts.fill_defaults(doc, frappe_module=self.engine)
        return {k: None if k in facts.INSTALLED_FIELDS and k not in installed else v for k, v in _stored(doc).items()}

    def test_a_person_s_answer_given_before_the_patch_is_kept_after_it(self):
        # A person's Yes given before the patch keeps the person's letter, so the patch never turns it into No.
        for field in (AGENT, RBB):
            with self.subTest(field=field):
                window = self._save(self.OLD, WINDOW, **{field: "Yes"})
                self.assertEqual((window[field], window[SOURCE][facts.ANSWER_FIELDS.index(field)], window[SOURCE][-1]),
                                 ("Yes", "p", "-"))
                after = self._save(window)
                self.assertEqual((after[field], after[PM], after[SOURCE][-1]), ("Yes", "No", "c"))

    def test_a_record_a_client_sends_before_the_patch_is_never_stored(self):
        # A sent "a person answered" over code's suggestions is not stored; they are still renewed after the patch.
        window = self._save(self.OLD, WINDOW, **{SOURCE: "ppppp"})
        self.assertEqual(window[SOURCE], "c-ccc-")
        after = self._save(window, shipping_address_name="Paris office")
        self.assertEqual((after[IS], after[SOURCE]), ("", "c-cc-c"))
        # A sent "code suggested" over a person's Yes is not stored; the Yes stays the person's.
        person = {**self.OLD, AGENT: "Yes", SOURCE: "c-cpc"}
        window = self._save(person, WINDOW, **{SOURCE: "ccccc"})
        self.assertEqual((window[AGENT], window[SOURCE]), ("Yes", "c-cpc-"))
        self.assertEqual((self._save(window)[AGENT], self._save(window)[SOURCE]), ("Yes", "c-cpcc"))
        # A save that skips the defaults stores the record it found, here too.
        for changes in ({"company": "Riyadh Co"}, {"is_return": 1}, {"docstatus": 2}):
            with self.subTest(changes=changes):
                self.assertEqual(self._save(self.OLD, WINDOW, **{**changes, SOURCE: "ppppp"})[SOURCE], "c-ccc")

    def test_a_record_of_the_wrong_length_reads_as_nobody_s_before_and_after_the_patch(self):
        # Every filled answer is kept as a person's (ADR-0142 point 1); the record is rewritten with six letters.
        for broken in ("c-cc", "c-cccc-c", "c-czc"):
            with self.subTest(broken=broken):
                window = self._save({**self.OLD, SOURCE: broken}, WINDOW, **{SOURCE: broken})
                self.assertEqual(window[SOURCE], "p-ppp-")
                after = self._save(window)
                self.assertEqual((after[PM], after[SOURCE]), ("No", "p-pppc"))

    def test_an_answer_sent_for_the_field_not_installed_is_not_read(self):
        window = self._save(self.OLD, WINDOW, **{PM: "Yes"})
        self.assertEqual((window[PM], window[SOURCE]), (None, "c-ccc-"))
        self.assertEqual(self._save(window)[PM], "No")

    def test_without_the_record_s_column_nothing_is_filled_and_posting_is_refused_in_every_state(self):
        fresh = _stored(_Invoice())
        for installed in ((), facts.ALL_FIELDS, facts.ALL_FIELDS[:3]):
            with self.subTest(installed=len(installed)):
                self.assertEqual({self._save(fresh, installed)[f] for f in facts.ANSWER_FIELDS}, {None})
        refused = DOCUMENT_LABELS["uae_invoice_facts_not_installed"][1]
        for installed in ((), facts.ALL_FIELDS, WINDOW):
            with self.subTest(installed=len(installed)), self.assertRaises(_Refused) as caught:
                facts.check_before_posting(_Invoice(installed=installed, docstatus=1, **ANSWERED),
                                           frappe_module=self.engine)
            self.assertEqual(str(caught.exception), refused)


class TestFieldsAndInstall(unittest.TestCase):
    def test_six_answers_and_a_hidden_source_locked_after_posting_and_not_copied(self):
        rows = {row["fieldname"]: row for row in facts.field_definitions()}
        self.assertEqual(tuple(rows), facts.INSTALLED_FIELDS)
        self.assertEqual(facts.INSTALLED_FIELDS, (*facts.ALL_FIELDS, SOURCE, facts.PARTY_FACTS_FIELD))
        self.assertEqual(rows[SUPPLY]["fieldtype"], "Date")
        self.assertEqual(rows[SUPPLY]["description"], DOCUMENT_LABELS["uae_field_supply_date_help"][1])
        self.assertEqual(rows[REG]["description"], DOCUMENT_LABELS["uae_field_buyer_vat_registered_help"][1])
        for field in facts.ANSWER_FIELDS:
            self.assertEqual((rows[field]["fieldtype"], rows[field]["options"]), ("Select", "\nYes\nNo"))
        self.assertEqual((rows[SOURCE]["fieldtype"], rows[SOURCE]["hidden"], rows[SOURCE]["read_only"]),
                         ("Data", 1, 1))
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
                "uae_invoice_posts_but_will_not_print", "uae_buyer_country_needed", "uae_answers_asked_again"]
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
                       {IS: {"default": "No"}}, {SOURCE: {"hidden": 0}},
                       # #1160 review Low b: kept by create_custom_fields(update=True), so checked after it.
                       {PM: {"permlevel": 1}}, {SOURCE: {"fetch_from": "customer.tax_id"}},
                       {REG: {"depends_on": "eval:0"}},
                       {RC: {"read_only_depends_on": "eval:1"}}, {SUPPLY: {"set_only_once": 1}},
                       {AGENT: {"ignore_user_permissions": 1}}, {IS: {"print_hide": 0}}, {PM: {"reqd": 1}}):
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



class _Currencies:
    """A site's Currency records, only the smallest fraction (ADR-0188); ``sticks=False`` loses every write."""

    def __init__(self, fractions, sticks=True, drafts=None, count_fails=False):
        self.fractions, self.sticks, self.cleared, self.count_fails = dict(fractions), sticks, [], count_fails
        self.drafts, self.counted = dict(drafts or {}), []  # {doctype: [(currency, rounding adjustment), ...]}
        self.db = self
        self.local = SimpleNamespace(site="t-cmp046.localhost")

    def count(self, doctype, filters):
        self.counted.append((doctype, filters))
        if self.count_fails:
            raise KeyError(f"no table for {doctype}")
        assert filters["docstatus"] == 0 and filters["rounding_adjustment"] == ["!=", 0]
        assert filters["currency"][0] == "in"
        return sum(1 for currency, adjustment in self.drafts.get(doctype, [])
                   if adjustment != 0 and currency in filters["currency"][1])

    def exists(self, doctype, name):
        return doctype == "Currency" and name in self.fractions

    def get_value(self, doctype, name, field):
        assert (doctype, field) == ("Currency", "smallest_currency_fraction_value")
        return self.fractions[name]

    def set_value(self, doctype, name, field, value):
        if self.sticks:
            self.fractions[name] = value

    def clear_cache(self, doctype=None):
        self.cleared.append(doctype)


class TestExactTotals(unittest.TestCase):
    """ADR-0188: each currency our pages print gets its own smallest fraction where it has none, at install and once at
    migration, so a total is not rounded to whole units; a fraction already set is kept."""

    def test_each_currency_gets_its_own_minor_unit_only_where_none_is_set(self):
        from change_engine.patches import cmp_046_exact_totals as exact

        self.assertEqual(exact.wanted_fractions(), {"SAR": "0.01", "AED": "0.01", "EGP": "0.01", "QAR": "0.01",
                                                    "KWD": "0.001", "BHD": "0.001", "OMR": "0.001", "USD": "0.01",
                                                    "EUR": "0.01"})
        site = _Currencies({"AED": None, "SAR": 0, "EGP": "0", "QAR": 0.0, "KWD": None, "BHD": 0, "OMR": "",
                            "USD": 0.01, "EUR": "0.05", "CHF": 0.05, "JOD": None})  # as shipped; no EUR 0.05 ships
        changed, skipped = exact.apply_exact_totals(site)
        self.assertEqual(changed, {"AED": "0.01", "SAR": "0.01", "EGP": "0.01", "QAR": "0.01", "KWD": "0.001",
                                   "BHD": "0.001", "OMR": "0.001"})
        self.assertEqual(skipped, [])
        self.assertEqual((site.fractions["USD"], site.fractions["EUR"], site.fractions["CHF"], site.fractions["JOD"]),
                         (0.01, "0.05", 0.05, None))  # set already, or a currency our pages do not print
        self.assertEqual(site.cleared, ["Currency"])
        self.assertEqual(exact.apply_exact_totals(site), ({}, []))  # safe to run again
        from change_engine.print_formats import document_reconciliation

        with mock.patch.dict(document_reconciliation.CURRENCY_PLACES, {"JPY": 0}):  # no minor unit: left alone
            self.assertNotIn("JPY", exact.wanted_fractions())

    def test_a_currency_the_site_lacks_is_returned_and_printed(self):
        from change_engine.patches import cmp_046_exact_totals as exact

        site = _Currencies({"AED": None, "SAR": 0.01})  # no record of EGP, QAR, KWD, BHD, OMR, USD or EUR
        self.assertEqual(exact.apply_exact_totals(site),
                         ({"AED": "0.01"}, ["EGP", "QAR", "KWD", "BHD", "OMR", "USD", "EUR"]))
        out = io.StringIO()
        with mock.patch.dict(sys.modules, {"frappe": _Currencies({"AED": None, "SAR": 0.01})}), \
                contextlib.redirect_stdout(out):
            exact.execute()
        self.assertIn("set on t-cmp046.localhost: AED; skipped, no currency record: BHD, EGP, EUR, KWD, OMR, QAR, USD",
                      out.getvalue())

    def test_open_drafts_with_a_rounding_adjustment_are_counted_not_named_and_not_changed(self):
        from change_engine.patches import cmp_046_exact_totals as exact

        drafts = {"Sales Invoice": [("AED", -0.35), ("AED", 0), ("USD", 0.4), ("AED", 0.35)],
                  "Quotation": [("SAR", 0.2)], "Purchase Invoice": [("AED", 0)]}
        site = _Currencies({"AED": None, "SAR": 0, "USD": 0.01}, drafts=drafts)
        out = io.StringIO()
        with mock.patch.dict(sys.modules, {"frappe": site}), contextlib.redirect_stdout(out):
            exact.execute()
        self.assertIn("open drafts with a rounding adjustment on t-cmp046.localhost, whose total changes at their next "
                      "save or posting: Quotation 1, Sales Invoice 2", out.getvalue())  # USD was not changed
        nine = ["Quotation", "Sales Order", "Delivery Note", "Sales Invoice", "POS Invoice", "Supplier Quotation",
                "Purchase Order", "Purchase Receipt", "Purchase Invoice"]  # erpnext 15.129.2, with rounding_adjustment
        self.assertEqual(sorted(exact.ROUNDED_DOCTYPES), sorted(nine))
        self.assertEqual(sorted(doctype for doctype, _ in site.counted), sorted(nine))  # each counted once
        self.assertEqual(site.drafts, drafts)  # nothing changed
        counted = len(site.counted)
        self.assertEqual(exact.open_drafts_with_rounding(site, {}), {})
        self.assertEqual(len(site.counted), counted)  # nothing changed: nothing is counted
        quiet = io.StringIO()
        with mock.patch.dict(sys.modules, {"frappe": _Currencies({"AED": 0.01}, drafts=drafts)}), \
                contextlib.redirect_stdout(quiet):
            exact.execute()  # nothing changed, so no draft changes either
        self.assertNotIn("open drafts", quiet.getvalue())

    def test_a_fraction_that_does_not_stick_stops_the_install_and_names_the_repair(self):
        from change_engine.patches import cmp_046_exact_totals as exact

        with self.assertRaises(LookupError):
            exact.apply_exact_totals(_Currencies({"AED": None}, sticks=False))
        with mock.patch.dict(sys.modules, {"frappe": _Currencies({"AED": None}, sticks=False)}):
            with self.assertRaises(RuntimeError) as caught:
                exact.execute()
        for part in ("t-cmp046.localhost", "LookupError", f"run-patch --force {exact.PATCH}", "whole units",
                     "delete it and create it again", "installing or migrating again succeeds",
                     "the sales discount rule", "the UAE invoice fields",
                     (f"Otherwise run 'bench --site t-cmp046.localhost run-patch --force {exact.PATCH}' and then "
                      "'bench --site t-cmp046.localhost migrate'.")):
            self.assertIn(part, str(caught.exception))

    def test_a_draft_count_that_fails_stops_the_install_and_names_the_repair(self):
        from change_engine.patches import cmp_046_exact_totals as exact

        with mock.patch.dict(sys.modules, {"frappe": _Currencies({"AED": None}, count_fails=True)}), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError) as caught:
            exact.execute()
        message = str(caught.exception)
        for part in ("CMP-046: the open drafts with a rounding adjustment could not be counted on t-cmp046.localhost",
                     "KeyError", "no table for Quotation", "delete it and create it again",
                     (f"Otherwise run 'bench --site t-cmp046.localhost run-patch --force {exact.PATCH}' and then "
                      "'bench --site t-cmp046.localhost migrate'.")):
            self.assertIn(part, message)
        self.assertNotIn("could not be set", message)
        self.assertIsInstance(caught.exception.__cause__, KeyError)

    def test_install_and_migration_run_it(self):
        from change_engine.patches import cmp_046_exact_totals as exact

        self.assertIn(f"{exact.PATCH}.execute", hooks.after_install)
        self.assertIn(exact.PATCH, hooks.never_skip_patches)
        lines = (CATALOGUE_PATH.parents[1] / "patches.txt").read_text(encoding="utf-8").splitlines()
        self.assertGreater(lines.index(exact.PATCH), lines.index("[post_model_sync]"))


if __name__ == "__main__":
    unittest.main()
