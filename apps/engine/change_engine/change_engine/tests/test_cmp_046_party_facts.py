"""CMP-046 (ADR-0142 point 8): the parties of a UAE tax invoice are copied when it is posted, and the page
prints them from that copy; every record is still read with the reader's own rights. Synthetic data only.
"""

from __future__ import annotations

import json
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

from change_engine import hooks
from change_engine.i18n.document_label_catalogue import CATALOGUE_PATH
from change_engine.print_formats import render_frappe_sales_invoice_html as print_page  # the engine's, no copy made
from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats import uae_invoice_routing as routing
from change_engine.print_formats import uae_party_facts as parties
from change_engine.print_formats.bilingual_tax_invoice import InvoiceReadRefused, sales_invoice_to_zatca_dict
from change_engine.print_formats.document_labels import DOCUMENT_LABELS
from change_engine.tests import test_cmp_046_invoice_facts as facts_tests  # a module: its tests run there
from change_engine.tests import test_cmp_046_vat_rate_print as print_tests  # a module: its tests run there
from change_engine.tests.test_cmp_046_invoice_facts import ANSWERED, _Engine, _Invoice, _Refused
from change_engine.tests.test_cmp_046_uae_tax_invoice import _ENV_PATCH, _Site, _pack, _posted
from change_engine.tests.test_cmp_046_vat_rate_file import use_signed_vat_copy

F = parties.PARTY_FACTS_FIELD
HEAD = "uae_invoice_posts_but_will_not_print"
STOPS = "uae_invoice_will_not_post"


def _words(*codes):
    return " ".join(DOCUMENT_LABELS[code][1] for code in codes)


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


class _Edited(_Site):
    """The same site after the owner renamed the company and moved both addresses."""

    def __init__(self, *args, name="Renamed & Co", **kwargs):
        super().__init__(*args, **kwargs)
        self.name = name

    def get_doc(self, doctype, name):
        record = super().get_doc(doctype, name)
        if doctype == "Company":
            record.company_name, record.company_name_in_arabic = self.name, "اسم جديد"
        if doctype == "Address":
            record.address_line1 = "New <street>"
        return record


class _Denied(_Site):
    """A reader who may not read one kind of record."""

    def __init__(self, doctype):
        super().__init__()
        self.denied = doctype

    def has_permission(self, doctype, ptype="read", doc=None, throw=False):
        return doc is not None and doctype != self.denied


class _Moved(_Site):
    """A customer whose primary address is ``primary``; a reader who may not read the address ``denied``.
    Every record read is kept in ``read``."""

    def __init__(self, primary="OLD", denied=None):
        super().__init__()
        self.primary, self.denied, self.read = primary, denied, []

    def get_doc(self, doctype, name):
        self.read.append((doctype, name))
        if doctype == "Customer":
            return SimpleNamespace(name=name, customer_primary_address=self.primary)
        record = super().get_doc(doctype, name)
        if doctype == "Address":
            record.name, record.address_line1 = name, f"{name} street"
        return record

    def has_permission(self, doctype, ptype="read", doc=None, throw=False):
        return doc is not None and not (doctype == "Address" and getattr(doc, "name", None) == self.denied)


class _BadTrn(_Engine):
    """The posting fakes' site, with a company TRN that the AE pattern refuses."""

    def get_doc(self, doctype, name):
        record = super().get_doc(doctype, name)
        if doctype == "Company":
            record.tax_id = "12345"
        return record


class _Rounding(_Engine):
    """The posting fakes' site, with tax rounding per row on."""

    def __init__(self):
        super().__init__()
        self.db.get_single_value = lambda doctype, field: 1


class _AddressAbroad(_Site):
    """The print fakes' site, with the company's address in France and the company in the UAE."""

    def get_doc(self, doctype, name):
        record = super().get_doc(doctype, name)
        if doctype == "Address" and name == "SELLER":
            record.country = "France"
        return record


# What the UAE page refuses for good and posting now refuses, each with its own code (the partner's answer
# of 2026-12-29 to #1161 review M1): the posting fakes' site, the invoice's changes, the code.
STOPPED = ((_BadTrn, {"company_tax_id": "12345"}, "uae_supplier_trn_invalid"),
           (_Engine, {"company_address": None}, "uae_supplier_details_missing"),
           (_Engine, {"customer_address": None}, "uae_buyer_details_missing"),
           (_Engine, {"company_address": "Paris office"}, "uae_supplier_address_not_in_uae"),
           (_Engine, {"tax_id": "12345"}, "uae_buyer_trn_invalid"),
           (_Rounding, {}, "uae_row_tax_rounding_unsupported"))


class TestCopyAtPosting(unittest.TestCase):
    def setUp(self):
        self.engine = _Engine()

    def _post(self, doc):
        facts.check_before_posting(doc, frappe_module=self.engine)
        return doc

    def test_posting_writes_the_copy_once_every_check_passed(self):
        data = json.loads(getattr(self._post(_Invoice(**ANSWERED)), F))
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["seller"]["name"], "Gulf LLC")
        self.assertEqual(data["seller"]["country_code"], "AE")
        self.assertEqual(data["buyer"]["address"]["country_code"], "AE")
        self.assertNotIn("vat_number", data["buyer"], "the buyer's TRN is the invoice's own tax_id")

    def test_a_refused_invoice_a_note_or_another_company_gets_no_copy(self):
        with self.assertRaises(_Refused):
            self._post(doc := _Invoice(**{**ANSWERED, facts.SUPPLY_DATE_FIELD: None}))
        self.assertIsNone(getattr(doc, F))
        for doc in (_Invoice(company="Riyadh Co", **ANSWERED), _Invoice(is_return=1), _Invoice(is_debit_note=1)):
            with self.subTest(doc=(doc.company, doc.is_return, doc.is_debit_note)):
                self.assertIsNone(getattr(self._post(doc), F))

    def test_a_record_the_posting_user_may_not_read_refuses_posting(self):
        self.engine.unreadable.add("Dubai office")
        with self.assertRaises(_Refused) as caught:
            self._post(doc := _Invoice(**ANSWERED))
        self.assertEqual(str(caught.exception), DOCUMENT_LABELS[parties.NOT_READABLE][1])
        self.assertIsNone(getattr(doc, F))

    def test_a_copy_the_print_would_not_read_back_refuses_posting_and_nothing_is_written(self):
        with self.assertRaises(_Refused) as caught:
            self._post(doc := _Invoice(customer_name="x" * parties.MAX_CHARS, **ANSWERED))
        self.assertEqual(str(caught.exception), DOCUMENT_LABELS[parties.TOO_LONG][1])
        self.assertIsNone(getattr(doc, F))

    def test_the_longest_copy_of_standard_fields_is_read_back(self):
        # #1161 review Low 5: the size limit never refuses what posting writes from fields of the engine's
        # standard lengths (140 characters, address lines 240; frappe at the pinned commit, address.json and
        # database.py VARCHAR_LEN), even when every character must be escaped.
        long, line = "\x01" * 140, "\x01" * 240
        card = SimpleNamespace(company_name=long, company_name_in_arabic=long, custom_company_name_ar=long,
                               tax_id=long, customer_name=long, customer_name_in_arabic=long, address_line1=line,
                               custom_building_no=line, pincode=long, city=long, custom_district=line, country=long)
        doc = _posted(customer_name=long, company_tax_id=long)
        with mock.patch.object(_Site, "get_doc", lambda site, doctype, name: SimpleNamespace(
                **{**vars(card), "country": "United Arab Emirates" if doctype == "Company" else long})):
            value = parties.party_copy(_Site(), doc)
        self.assertLess(len(value), parties.MAX_CHARS // 3)
        self.assertEqual(parties.stored_copy(SimpleNamespace(**{F: value}))["buyer"]["name"], long)

    def test_a_lost_database_is_raised_again_never_a_refusal(self):
        lost = type("OperationalError", (Exception,), {})
        self.engine.db.OperationalError = lost
        self.engine.get_doc = mock.Mock(side_effect=lost("gone"))
        with self.assertRaises(lost):
            self._post(_Invoice(**ANSWERED))


class TestEverySaveClearsTheCopy(unittest.TestCase):
    """The engine keeps a value a client sends for a read-only field, and Amend copies it: only posting writes it."""

    def test_a_copy_sent_with_a_save_is_dropped(self):
        engine = _Engine()
        for doc in (_Invoice(), _Invoice(docstatus=1, **ANSWERED), _Invoice(company="Riyadh Co"),
                    _Invoice(is_return=1), _Invoice(amended_from="SINV-1")):
            setattr(doc, F, '{"version": 1, "seller": {"name": "Someone else"}, "buyer": null}')
            with self.subTest(doc=(doc.docstatus, doc.company, doc.is_return)):
                facts.fill_defaults(doc, frappe_module=engine)
                self.assertEqual(getattr(doc, F), "")
        cancelled = _Invoice(docstatus=2, **{F: "kept"})
        facts.fill_defaults(cancelled, frappe_module=engine)
        self.assertEqual(getattr(cancelled, F), "kept")


class TestTheDraftIsWarned(unittest.TestCase):
    """#1161 review M1: the copy fixes the supplier's and the buyer's details for good. By the partner's
    answer of 2026-12-29 posting refuses each one the UAE page would refuse, and the rounding setting, with
    its own code, and writes nothing; the draft is warned of the same codes under their own heading."""

    def setUp(self):
        patcher = mock.patch.object(routing, "_load_ae_pack", return_value=_pack())
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def _warned(doc, engine=None):
        engine = engine or _Engine()
        facts.fill_defaults(doc, frappe_module=engine)
        return engine.messages

    def test_each_detail_the_page_refuses_is_warned_and_refused_at_posting_with_nothing_written(self):
        for engine, changes, code in STOPPED:
            with self.subTest(code=code):
                self.assertEqual(self._warned(_Invoice(**changes), engine()), [_words(STOPS, code)])
                with self.assertRaises(_Refused) as caught:
                    facts.check_before_posting(doc := _Invoice(**{**ANSWERED, **changes}), frappe_module=engine())
                self.assertEqual(str(caught.exception), _words(code))
                self.assertIsNone(getattr(doc, F))
        every = _Invoice(company_address=None, customer_address=None, advances=[SimpleNamespace(allocated_amount=5)])
        self.assertEqual(self._warned(every, _BadTrn()), [_words(  # never "can be posted" beside the list
            "uae_invoice_will_not_print", "uae_advance_allocated_unsupported", STOPS, "uae_supplier_details_missing",
            "uae_supplier_trn_invalid", "uae_buyer_details_missing")])
        with self.assertRaises(_Refused) as caught:  # every reason at once
            facts.check_before_posting(_Invoice(**{**ANSWERED, "company_address": "Paris office", "tax_id": "1"}),
                                       frappe_module=_Rounding())
        self.assertEqual(str(caught.exception), _words(
            "uae_supplier_address_not_in_uae", "uae_buyer_trn_invalid", "uae_row_tax_rounding_unsupported"))

    def test_what_the_page_prints_still_posts(self):
        # A customer abroad answered not registered: its foreign VAT number is not printed, so not judged. A
        # company address without a country takes the company's. Another company and a note are not judged.
        for engine, doc in ((_Engine(), _Invoice(**{**ANSWERED, "customer_address": "Paris office",
                                                     facts.BUYER_REGISTERED_FIELD: "No", "tax_id": "FR123"})),
                            (_Engine(), _Invoice(company_address="No country office", **ANSWERED)),
                            (_Rounding(), _Invoice(company="Riyadh Co", company_address=None, **ANSWERED)),
                            (_Rounding(), _Invoice(is_return=1, company_address=None))):
            with self.subTest(doc=(doc.company, doc.company_address, doc.is_return)):
                facts.check_before_posting(doc, frappe_module=engine)
                self.assertEqual(bool(getattr(doc, F)), doc.company == "Gulf LLC" and not doc.is_return)

    def test_a_foreign_number_is_not_called_invalid_before_the_registration_is_answered(self):
        abroad = {"customer_address": "Paris office", "tax_id": "FR123"}
        self.assertEqual(self._warned(_Invoice(**abroad)), [])
        self.assertEqual(self._warned(_Invoice(**abroad, **{facts.BUYER_REGISTERED_FIELD: "Yes"})),
                         [_words(STOPS, "uae_buyer_trn_invalid")])

    def test_the_rounding_setting_is_named_even_for_a_user_who_may_not_read_a_record(self):
        engine = _Rounding()
        engine.unreadable.add("Dubai office")
        self.assertEqual(self._warned(_Invoice(), engine), [_words(STOPS, "uae_row_tax_rounding_unsupported")])
        with self.assertRaises(_Refused) as caught:
            facts.check_before_posting(_Invoice(**ANSWERED), frappe_module=engine)
        self.assertEqual(str(caught.exception), _words(parties.NOT_READABLE))

    def test_posting_refuses_when_the_country_pack_cannot_be_read(self):
        with mock.patch.object(routing, "_load_ae_pack", side_effect=OSError("no pack")), \
                self.assertRaises(_Refused) as caught:
            facts.check_before_posting(doc := _Invoice(**ANSWERED), frappe_module=_Engine())
        self.assertEqual(str(caught.exception), _words("uae_country_pack_unavailable"))
        self.assertIsNone(getattr(doc, F))

    def test_a_complete_draft_another_company_and_a_posting_save_are_not_warned(self):
        for doc in (_Invoice(), _Invoice(company="Riyadh Co", company_address=None),
                    _Invoice(docstatus=1, company_address=None, **ANSWERED)):
            with self.subTest(doc=(doc.company, doc.docstatus)):
                self.assertEqual(self._warned(doc), [])

    def test_a_record_the_user_may_not_read_never_stops_the_save_and_adds_no_reason(self):
        engine = _Engine()
        engine.unreadable.add("Dubai office")  # posting refuses this user (NOT_READABLE), so not "can be posted"
        self.assertEqual(self._warned(_Invoice(), engine), [])

    def test_a_failure_says_the_checks_did_not_run_and_keeps_the_other_reasons(self):
        advance = [SimpleNamespace(allocated_amount=5)]
        checks = "uae_invoice_checks_not_run"
        with mock.patch.object(parties, "print_refusals", side_effect=RuntimeError("lost")):
            self.assertEqual(self._warned(_Invoice()), [_words(checks)])
            self.assertEqual(self._warned(_Invoice(advances=advance)),
                             [_words(HEAD, "uae_advance_allocated_unsupported", checks)])
        with mock.patch.object(routing, "_load_ae_pack", side_effect=OSError("no pack")):
            self.assertEqual(self._warned(_Invoice()), [_words(checks)])


class TestPrintFromTheCopy(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(routing, "_load_ae_pack", return_value=_pack())
        patcher.start()
        self.addCleanup(patcher.stop)
        use_signed_vat_copy(self)

    def _posted_on(self, site, **changes):
        doc = _posted(**changes)
        setattr(doc, F, parties.party_copy(site, doc))
        return doc

    def _codes(self, doc, site=None):
        with self.assertRaises(routing.UaeInvoiceNotPrintable) as caught:
            print_page(doc, frappe_module=site or _Site())
        return caught.exception.codes

    def test_a_reprint_after_the_records_changed_is_the_same_page(self):
        doc = self._posted_on(_Site())
        first = print_page(doc, frappe_module=_Site())
        self.assertEqual(print_page(doc, frappe_module=_Edited()), first)
        self.assertIn("Synthetic Trading LLC", first)
        self.assertNotIn("Renamed", first)

    def test_the_tax_rounding_setting_is_the_one_of_the_day_of_posting(self):
        off = self._posted_on(_Site(row_rounding=0))
        self.assertEqual(print_page(off, frappe_module=_Site(row_rounding=1)), print_page(off, frappe_module=_Site()))
        for posted_with in (1, "1", RuntimeError("unreadable")):  # unreadable at posting counts as on
            with self.subTest(posted_with=posted_with):
                on = self._posted_on(_Site(row_rounding=posted_with))
                self.assertIs(json.loads(getattr(on, F))["rounds_tax_per_row"], True)
                self.assertEqual(self._codes(on, _Site(row_rounding=0)), ("uae_row_tax_rounding_unsupported",))

    def test_the_router_called_on_its_own_prints_the_copy_too(self):
        doc = self._posted_on(_Site())
        invoice, _mode = sales_invoice_to_zatca_dict(doc, frappe_module=_Edited())
        self.assertEqual(routing.render_uae_sales_invoice_html(doc, invoice, frappe_module=_Site()),
                         print_page(doc, frappe_module=_Site()))

    def test_a_company_whose_country_changed_after_posting_still_prints_its_uae_page(self):
        doc = self._posted_on(_Site())
        self.assertEqual(print_page(doc, frappe_module=_Site("Saudi Arabia")), print_page(doc, frappe_module=_Site()))

    def test_no_copy_or_a_broken_one_is_refused_and_never_read_from_the_records(self):
        good = json.loads(parties.party_copy(_Site(), _posted()))
        broken = ["", "not json", "[]", json.dumps({**good, "version": 2}), json.dumps({**good, "extra": 1}),
                  json.dumps({**good, "seller": ["a"]}), json.dumps({**good, "buyer": {"vat_number": "1"}}),
                  json.dumps({**good, "seller": {**good["seller"], "address": {"city": 5}}}),
                  json.dumps({**good, "rounds_tax_per_row": 0}), json.dumps({k: v for k, v in good.items()
                                                                          if k != "rounds_tax_per_row"}), 7,
                  # #1161 review Low 3 and Low 5: a text that is not one, a version that is not the integer 1,
                  # a supplier outside the UAE, a copy over the size limit, and nesting too deep to read.
                  json.dumps({**good, "seller": {**good["seller"], "name": 5}}),
                  json.dumps({**good, "buyer": {**good["buyer"], "name_ar": ["x"]}}),
                  json.dumps({**good, "version": True}), json.dumps({**good, "version": 1.0}),
                  json.dumps({**good, "seller": {**good["seller"], "country_code": "SA"}}),
                  json.dumps({**good, "seller": {**good["seller"], "name": "x" * parties.MAX_CHARS}}),
                  "[" * 30000 + "]" * 30000]
        for value in broken:
            with self.subTest(value=value):
                self.assertEqual(self._codes(_posted(**{F: value})), (parties.MISSING,))
        self.assertEqual(self._codes(_posted()), (parties.MISSING,), "posted before the copy existed")
        self.assertIs(parties.stored_rounding(_posted(**{F: ""})), True)
        with self.assertRaises(ValueError):  # the router refused it before it asks (with_fixed_parties)
            parties.stored_rounding(_posted(**{F: "not json"}))

    def test_a_draft_warned_of_a_party_detail_is_refused_at_print_with_the_same_code(self):
        # The copy is written here by hand: posting refuses each of these (TestTheDraftIsWarned).
        for site, changes, code in ((_Site(trn="12345"), {}, "uae_supplier_trn_invalid"),
                                    (_Site(), {"company_address": None}, "uae_supplier_details_missing"),
                                    (_Site(), {"customer_address": None}, "uae_buyer_details_missing"),
                                    (_AddressAbroad(), {}, "uae_supplier_address_not_in_uae"),
                                    (_Site(), {"tax_id": "12345"}, "uae_buyer_trn_invalid"),
                                    (_Site(row_rounding=1), {}, "uae_row_tax_rounding_unsupported")):
            with self.subTest(code=code):
                doc = _posted(**changes)
                self.assertEqual(parties.print_refusals(site, doc), [code])
                setattr(doc, F, parties.party_copy(site, doc))
                self.assertIn(code, self._codes(doc, site))
        self.assertEqual(parties.print_refusals(_Site(), _posted()), [])

    def test_without_a_customer_address_on_the_invoice_no_address_is_copied_and_the_print_refuses(self):
        # #1161 review Low 2: the print's rights check reads the customer's primary address of the day, so the
        # copy never holds one; it holds only the address the invoice names.
        site, engine = _Moved(), print_tests._Engine()
        engine.get_doc, engine.db.get_single_value = site.get_doc, site.db.get_single_value  # rounding off
        doc = print_tests.TestPostingComparesTheRateOnceTheFileIsReviewed._invoice(None, customer_address=None)
        with self.assertRaises(ValueError) as caught:  # refused at posting: the page would refuse it for good
            facts.check_before_posting(doc, frappe_module=engine)
        self.assertEqual(str(caught.exception), _words("uae_buyer_details_missing"))
        self.assertNotIn(("Address", "OLD"), site.read, "the primary address is not read at posting")
        setattr(doc, F, parties.party_copy(engine, doc))  # as if it had posted, to show the print
        self.assertNotIn("address", parties.stored_parties(doc)[1])
        doc.docstatus = 1
        for reader in (_Moved(), _Moved(primary="NEW", denied="OLD")):
            with self.subTest(primary=reader.primary, denied=reader.denied):
                self.assertIn("uae_buyer_details_missing", self._codes(doc, reader))
        with self.assertRaises(InvoiceReadRefused):  # the primary address of the day, read with the reader's rights
            print_page(doc, frappe_module=_Moved(primary="NEW", denied="NEW"))
        named = print_tests.TestPostingComparesTheRateOnceTheFileIsReviewed._invoice(None)  # customer_address "BUYER"
        facts.check_before_posting(named, frappe_module=engine)
        named.docstatus = 1
        self.assertIn("BUYER street", print_page(named, frappe_module=_Moved(denied="OLD")))
        with self.assertRaises(InvoiceReadRefused):
            print_page(named, frappe_module=_Moved(denied="BUYER"))

    def test_a_reader_who_may_not_read_a_record_is_refused_although_the_copy_has_it(self):
        doc = self._posted_on(_Site())
        for doctype in ("Company", "Customer", "Address", "Sales Invoice"):
            with self.subTest(doctype=doctype), self.assertRaises(InvoiceReadRefused):
                print_page(doc, frappe_module=_Denied(doctype))

    def test_names_with_markup_quotes_and_arabic_are_kept_and_escaped(self):
        name = 'A & B <b>"C"</b> شركة'
        doc = self._posted_on(_Edited(name=name))
        self.assertEqual(parties.stored_parties(doc)[0]["name"], name)
        page = print_page(doc, frappe_module=_Site())
        self.assertIn("A &amp; B &lt;b&gt;", page)
        self.assertIn("شركة", page)
        self.assertNotIn("<b>", page)
        self.assertIn("New &lt;street&gt;", page)

    def test_the_copy_holds_what_the_page_reads_from_the_records_and_nothing_more(self):
        doc = _posted()
        invoice, _mode = sales_invoice_to_zatca_dict(doc, frappe_module=_Site())
        seller, buyer = parties.stored_parties(SimpleNamespace(**{F: parties.party_copy(_Site(), doc)}))
        self.assertEqual(seller, {k: v for k, v in invoice["seller"].items() if k != "cr_number"})
        self.assertEqual(buyer, {k: v for k, v in invoice["buyer"].items() if k != "vat_number"})


class TestFieldAndPatch(unittest.TestCase):
    def test_a_hidden_read_only_text_locked_after_posting_and_not_copied(self):
        self.assertEqual(facts.INSTALLED_FIELDS[-1], F)
        row = {r["fieldname"]: r for r in facts.field_definitions()}[F]
        self.assertEqual((row["fieldtype"], row["hidden"], row["read_only"], row["no_copy"], row["allow_on_submit"],
                          row["print_hide"], row["default"]), ("Long Text", 1, 1, 1, 0, 1, None))
        group = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))["groups"]["documents"]
        for key in (facts.LABEL_KEYS[F], parties.MISSING, parties.NOT_READABLE, parties.TOO_LONG):
            with self.subTest(key=key):
                self.assertIs(group[key]["reviewed"], False)
                self.assertTrue(group[key]["ar"].strip() and group[key]["en"].strip())

    def test_a_site_without_the_field_cannot_post_a_uae_invoice(self):
        with self.assertRaises(_Refused) as caught:
            # Named, not sliced: the test turns red if the field leaves INSTALLED_FIELDS (#1161 review Low 3).
            facts.check_before_posting(_Invoice(installed=tuple(f for f in facts.INSTALLED_FIELDS if f != F),
                                                **ANSWERED), frappe_module=_Engine())
        self.assertEqual(str(caught.exception), DOCUMENT_LABELS["uae_invoice_facts_not_installed"][1])

    def test_its_own_patch_runs_at_migration_and_names_its_repair(self):
        from change_engine.patches import cmp_046_uae_party_facts as patch

        self.assertIn(patch.PATCH, hooks.never_skip_patches)
        lines = (CATALOGUE_PATH.parents[1] / "patches.txt").read_text(encoding="utf-8").splitlines()
        self.assertGreater(lines.index(patch.PATCH), lines.index("change_engine.patches.cmp_046_uae_profit_margin"))
        install = facts_tests.TestFieldsAndInstall
        engine = install._engine_with_meta(None, {})
        with mock.patch.dict(sys.modules, {"frappe": engine, **install._custom_field_module(None, mock.Mock())}):
            with self.assertRaises(RuntimeError) as caught:
                patch.execute()
        self.assertIn(f"run-patch --force {patch.PATCH}", str(caught.exception))


class _Corrected(_Engine):
    """The posting fakes' site after the owner corrected the customer's TRN too (the company's is valid)."""

    def get_doc(self, doctype, name):
        record = super().get_doc(doctype, name)
        if doctype == "Customer":
            record.tax_id = facts_tests.TRN
        return record


class TestTheWayOut(unittest.TestCase):
    """#1161 Eldon's side Lows 1 and 4: each refusal says what to do, in both languages."""

    # The way out, as words each language must hold (Arabic wording not checked by a native reader).
    WAY_OUT = {"uae_supplier_trn_invalid": (("سجل الشركة", "واحفظها", "الرقم المصحّح"),
                                            ("company's record", "save it", "takes the corrected TRN")),
               "uae_buyer_trn_invalid": (("سجل العميل", "واحفظها", "الرقم المصحّح"),
                                         ("customer's record", "save it", "takes the corrected TRN")),
               parties.MISSING: (("محاسب الشركة", "إلغاءها وتعديلها"), ("company's accountant", "cancel and amend")),
               parties.NOT_READABLE: (("أن يرحّلها", "المسؤول"), ("to post it", "an administrator")),
               parties.TRN_NOT_CURRENT: (("سجل الشركة", "عدّل مسودة الفاتورة واحفظها", "رحّلها من جديد"),
                                         ("company's record", "edit the draft invoice and save it", "post it again"))}

    def test_each_refusal_names_the_way_out_in_both_languages(self):
        group = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))["groups"]["documents"]
        for key, (arabic, english) in self.WAY_OUT.items():
            for language, words in (("ar", arabic), ("en", english)):
                for word in words:
                    with self.subTest(key=key, language=language, word=word):
                        self.assertIn(word, group[key][language])

    def test_posting_judges_the_company_record_and_refuses_a_draft_that_holds_another_trn(self):
        # The engine fetches both TRNs into the draft on each save of a draft, not on the posting save
        # (frappe Document.get_invalid_links at the pinned commit: neither field is fetch_if_empty, and
        # posting sets docstatus 1 first). The supplier's TRN is judged on the Company record at posting
        # (#1182 review High): a draft holding another one is told to save the draft again. The buyer's TRN
        # is still the draft's own: correcting the customer's record alone does not lift its refusal.
        stale = _Invoice(company_tax_id="12345", tax_id="12345", **ANSWERED)
        with self.assertRaises(_Refused) as caught:
            facts.check_before_posting(stale, frappe_module=_Corrected())
        self.assertEqual(str(caught.exception), _words(parties.TRN_NOT_CURRENT, "uae_buyer_trn_invalid"))
        self.assertIsNone(getattr(stale, F))
        # The draft saved again holds the records' numbers, and posts.
        saved = _Invoice(company_tax_id=facts_tests.TRN, tax_id=facts_tests.TRN, **ANSWERED)
        facts.check_before_posting(saved, frappe_module=_Corrected())
        self.assertEqual(json.loads(getattr(saved, F))["seller"]["vat_number"], facts_tests.TRN)


class _NoTrn(_Engine):
    """The posting fakes' site, with no TRN on the company's record (``tax_id``): ``""`` or None."""

    def __init__(self, trn=""):
        super().__init__()
        self.trn = trn

    def get_doc(self, doctype, name):
        record = super().get_doc(doctype, name)
        if doctype == "Company":
            record.tax_id = self.trn
        return record


NEEDS_TRN = facts.SUPPLIER_TRN_NEEDED
# What makes an invoice carry VAT for a company without a TRN (card 32, the partner's A of 2026-12-29),
# read strictly: any tax or charge row, a total of taxes and charges, any rate key on a line (0 and N/A
# too), a zero-rated or exempt mark or a stated VAT category on a line, reverse charge, raised by the
# buyer, an agent's supply or an Implementing State's supply answered Yes, a tax refund to tourists
# other than 0 (the engine's VAT return reads it as VAT), and anything unreadable.
CARRIES_VAT = {
    "a VAT row": {"taxes": [SimpleNamespace(rate=5, tax_amount=5, account_head="VAT - G")]},
    "a freight row": {"taxes": [SimpleNamespace(rate=0, tax_amount=20, account_head="Freight - G")]},
    "a row of nothing": {"taxes": [SimpleNamespace(rate=0, tax_amount=0, account_head="VAT - G")]},
    "a total of taxes": {"total_taxes_and_charges": 5},
    "an unreadable total": {"total_taxes_and_charges": "five"},
    "a zero rate on a line": {"items": [SimpleNamespace(item_tax_rate='{"VAT - G": 0}')]},
    "N/A on a line": {"items": [SimpleNamespace(item_tax_rate='{"VAT - G": "N/A"}')]},
    "an unreadable line rate": {"items": [SimpleNamespace(item_tax_rate="{5")]},
    "a zero-rated line": {"items": [SimpleNamespace(is_zero_rated=1)]},
    "an exempt line": {"items": [SimpleNamespace(is_exempt=1)]},
    "a stated line category": {"items": [SimpleNamespace(custom_vat_category="Z")]},
    "the engine's line category": {"items": [SimpleNamespace(vat_category="E")]},
    "reverse charge": {facts.FLAG_FIELDS["reverse_charge"]: "Yes"},
    "raised by the buyer": {facts.FLAG_FIELDS["raised_by_buyer"]: "Yes"},
    "an agent's supply": {facts.FLAG_FIELDS["agent_supply"]: "Yes"},
    "an Implementing State's supply": {facts.FLAG_FIELDS["implementing_state_supply"]: "Yes"},
    "a tax refund to tourists": {"tourist_tax_return": 25},
    "a negative tax refund to tourists": {"tourist_tax_return": "-25"},
    "an unreadable tax refund to tourists": {"tourist_tax_return": "some"},
}
# The first mark the refusal names for each case (#1182 review Low 2), in the catalogue's English words.
FIRST_MARK = {
    "a VAT row": "tax or charge row 1", "a freight row": "tax or charge row 1",
    "a row of nothing": "tax or charge row 1", "a total of taxes": "a total of taxes and charges",
    "an unreadable total": "a value that cannot be read", "a zero rate on a line": "a VAT rate on item line 1",
    "N/A on a line": "a VAT rate on item line 1", "an unreadable line rate": "a value that cannot be read on item line 1",
    "a zero-rated line": "a zero-rated mark on item line 1", "an exempt line": "an exempt mark on item line 1",
    "a stated line category": "a VAT category on item line 1",
    "the engine's line category": "a VAT category on item line 1",
    "reverse charge": "Yes to: Reverse charge applies", "raised by the buyer": "Yes to: Invoice raised by the buyer",
    "an agent's supply": "Yes to: Supply made by an agent",
    "an Implementing State's supply": "Yes to: Supply treated as made in an Implementing State",
    "a tax refund to tourists": "a tax refund to tourists", "a negative tax refund to tourists": "a tax refund to tourists",
    "an unreadable tax refund to tourists": "a value that cannot be read",
}


def _needs_trn(mark):
    return _words(NEEDS_TRN) + " The first VAT mark found: " + mark + "."


def _without_trn(**changes):
    """A draft of the company without a TRN, saved while it had none: its own company TRN is blank too."""
    return _Invoice(**{"company_tax_id": "", **changes})


class TestACompanyWithoutTrn(unittest.TestCase):
    """Card 32 (the partner's A, 2026-12-29): a UAE company without a TRN posts an invoice that carries no
    VAT; one that carries VAT stays refused. The UAE tax invoice page never prints such an invoice."""

    def _post(self, doc, engine=None):
        facts.check_before_posting(doc, frappe_module=engine or _NoTrn())
        return doc

    def test_an_invoice_without_vat_posts_and_its_copy_holds_no_trn(self):
        for trn in ("", None, "  "):
            with self.subTest(trn=trn):
                doc = self._post(_without_trn(**ANSWERED, company_tax_id=trn,
                                          items=[SimpleNamespace(item_tax_rate="{}", is_zero_rated=0)]),
                                 _NoTrn(trn))
                self.assertFalse((json.loads(getattr(doc, F))["seller"].get("vat_number") or "").strip())

    def test_an_invoice_that_carries_vat_is_refused_and_says_both_ways_out(self):
        for case, changes in CARRIES_VAT.items():
            with self.subTest(case=case):
                doc = _without_trn(**{**ANSWERED, **changes})
                with self.assertRaises(_Refused) as caught:
                    self._post(doc)
                self.assertEqual(str(caught.exception), _needs_trn(FIRST_MARK[case]))
                self.assertIsNone(getattr(doc, F))

    def test_a_tax_refund_to_tourists_of_nothing_carries_no_vat(self):
        for refund in (0, 0.0, "0", "0.00", "", None):  # the engine's default is "0"
            with self.subTest(refund=refund):
                doc = self._post(_without_trn(**ANSWERED, tourist_tax_return=refund))
                self.assertFalse((json.loads(getattr(doc, F))["seller"].get("vat_number") or "").strip())

    def test_a_trn_in_the_wrong_format_stays_refused_without_vat(self):
        doc = _without_trn(**ANSWERED, company_tax_id="12345")
        self.assertFalse(facts.carries_vat(doc))
        with self.assertRaises(_Refused) as caught:
            self._post(doc, _BadTrn())
        self.assertEqual(str(caught.exception), _words("uae_supplier_trn_invalid"))

    def test_the_other_posting_questions_are_still_asked(self):
        doc = _without_trn(**{**ANSWERED, facts.SUPPLY_DATE_FIELD: None, facts.BUYER_REGISTERED_FIELD: None})
        with self.assertRaises(_Refused) as caught:
            self._post(doc)
        self.assertEqual(str(caught.exception), _words("uae_supply_date_missing", "uae_buyer_registration_missing"))
        with self.assertRaises(_Refused) as caught:
            self._post(_without_trn(**ANSWERED, customer_address=None))
        self.assertEqual(str(caught.exception), _words("uae_buyer_details_missing"))

    def test_the_draft_is_not_told_it_will_not_print_it_prints_as_a_plain_invoice(self):
        engine = _NoTrn()
        facts.fill_defaults(_without_trn(), frappe_module=engine)
        self.assertEqual(engine.messages, [])
        engine = _NoTrn()
        facts.fill_defaults(_without_trn(total_taxes_and_charges=5), frappe_module=engine)
        self.assertEqual(engine.messages, [_words(STOPS, NEEDS_TRN)])

    def test_a_trn_hidden_from_the_poster_is_not_read_as_no_trn(self):
        class _HiddenTrn(_Engine):  # a person whose field levels hide the company's TRN, which holds one
            session = SimpleNamespace(user="accounts.user@example.test")

            def get_meta(self, doctype):
                levels = ("tax_id",) if doctype == "Company" else ()
                return SimpleNamespace(fields=[SimpleNamespace(fieldname=f, permlevel=1) for f in levels],
                                       get_table_fields=lambda: [])

            def get_doc(self, doctype, name):
                record = super().get_doc(doctype, name)
                record.get_permlevel_access = lambda ptype: [0]
                return record

        doc = _without_trn(**ANSWERED)
        with self.assertRaises(_Refused) as caught:
            self._post(doc, _HiddenTrn())
        self.assertEqual(str(caught.exception), _words(parties.NOT_READABLE))
        self.assertIsNone(getattr(doc, F))

    def test_it_prints_as_a_plain_invoice_not_a_tax_invoice(self):  # the page: test_cmp_046_plain_invoice
        patcher = mock.patch.object(routing, "_load_ae_pack", return_value=_pack())
        patcher.start()
        self.addCleanup(patcher.stop)
        use_signed_vat_copy(self)
        doc = _posted(taxes=[], total_taxes_and_charges=0.0, grand_total=200.0)
        page = print_tests.render_frappe_sales_invoice_html(doc, frappe_module=_Site(trn=""))
        self.assertIn('data-document-kind="plain_invoice_ae"', page)
        self.assertNotIn("Tax Invoice", page)
        self.assertFalse(json.loads(getattr(doc, F))["seller"]["vat_number"])


class _WithTrn(_Engine):
    """The posting fakes' site, with ``trn`` on the company's record (``tax_id``)."""

    def __init__(self, trn):
        super().__init__()
        self.trn = trn

    def get_doc(self, doctype, name):
        record = super().get_doc(doctype, name)
        if doctype == "Company":
            record.tax_id = self.trn
        return record


OTHER_TRN = "100000000000011"  # well formed, not the company's
STALE = parties.TRN_NOT_CURRENT


PLAIN_HEAD = "uae_plain_invoice_posts_but_will_not_print"
PLAIN_STOP_HEAD = "uae_plain_invoice_will_not_print"


class TestThePlainDraftIsTold(unittest.TestCase):
    """PR 1186 review M2: the draft of an invoice that prints as a plain invoice is warned of the plain list
    (``facts.plain_blockers``) under the plain invoice's heading, and posting still allows it (a warning, not a
    refusal at posting: a founders' question). The page refuses the same codes (``test_cmp_046_plain_invoice``)."""

    @staticmethod
    def _doc(changes):
        from change_engine.tests.test_cmp_046_plain_invoice import _no_vat  # its tests run there

        here = {"docstatus": 0, "company": "Gulf LLC", "company_address": "Dubai office",
                "customer_address": "Dubai office"}  # the posting fakes' company, without a TRN
        return _Invoice(**{**vars(_no_vat(**changes)), **here})

    def test_each_case_is_warned_on_the_draft_and_still_posts(self):
        from change_engine.tests.test_cmp_046_plain_invoice import PLAIN_CASES

        for code, changes in PLAIN_CASES.items():
            if code == "uae_plain_invoice_rounded_total_unsupported":
                continue  # refused at posting since ADR-0188 (TestTheTotalIsJudgedAtPosting)
            with self.subTest(code=code):
                engine = _NoTrn()
                facts.fill_defaults(self._doc(changes), frappe_module=engine)
                self.assertEqual(engine.messages, [_words(PLAIN_HEAD, code)])
                doc = self._doc(changes)
                facts.check_before_posting(doc, frappe_module=_NoTrn())  # posts: nothing refused
                self.assertFalse(json.loads(getattr(doc, F))["seller"]["vat_number"])

    def test_a_clean_plain_draft_is_not_told_anything(self):
        engine = _NoTrn()
        facts.fill_defaults(self._doc({}), frappe_module=engine)
        self.assertEqual(engine.messages, [])

    def test_beside_what_stops_posting_it_keeps_the_plain_heading(self):
        engine = _NoTrn()
        facts.fill_defaults(_without_trn(customer_address=None, terms="<p>Pay in 30 days</p>"), frappe_module=engine)
        self.assertEqual(engine.messages, [_words(PLAIN_STOP_HEAD, "uae_plain_invoice_terms_unsupported",
                                                  STOPS, "uae_buyer_details_missing")])

    def test_a_company_with_a_trn_keeps_the_tax_invoice_heading(self):
        engine = _Engine()
        facts.fill_defaults(_Invoice(advances=[SimpleNamespace(allocated_amount=50.0)]), frappe_module=engine)
        self.assertEqual(engine.messages, [_words(HEAD, "uae_advance_allocated_unsupported")])

    def test_a_draft_that_carries_vat_reads_no_record_for_the_plain_question(self):  # #1182 review Nit 5
        with mock.patch.object(parties, "copied_parties", side_effect=AssertionError("read")):
            self.assertFalse(parties.plain_sale(_NoTrn(), _without_trn(total_taxes_and_charges=5)))
        self.assertTrue(parties.plain_sale(_NoTrn(), _without_trn()))
        self.assertFalse(parties.plain_sale(_Engine(), _Invoice(company_tax_id="")))  # the record's TRN decides


ROUNDED, AFTER_VAT = facts.ROUNDED_TOTAL_NOT_POSTABLE, facts.DISCOUNT_AFTER_VAT_NOT_POSTABLE
GRAND_TOTAL_DISCOUNT = {"apply_discount_on": "Grand Total", "discount_amount": 20.0}


class TestTheTotalIsJudgedAtPosting(unittest.TestCase):
    """ADR-0188: a total still rounded is refused at posting for every UAE company, and a discount after VAT when the
    invoice goes to the tax invoice page; the draft is told under the heading of what stops posting."""

    def _refused(self, doc, engine):
        with self.assertRaises(_Refused) as caught:
            facts.check_before_posting(doc, frappe_module=engine)
        return str(caught.exception)

    def test_a_rounded_total_is_refused_with_its_reason_and_way_out(self):
        for name, doc, engine in (("with a TRN", lambda **c: _Invoice(**ANSWERED, **c), _Engine),
                                  ("without a TRN", lambda **c: TestThePlainDraftIsTold._doc(c), _NoTrn)):
            for value in (0.5, -0.35, "0.01", "not a number"):
                with self.subTest(name, value=value):
                    self.assertEqual(self._refused(doc(rounding_adjustment=value), engine()), _words(ROUNDED))
            for value in (0, 0.0, "", None):
                with self.subTest(name, value=value):
                    facts.check_before_posting(doc(rounding_adjustment=value), frappe_module=engine())  # posts
        self.assertIn("could never be printed", _words(ROUNDED))
        self.assertIn("Switch off the rounding of the total on this invoice", _words(ROUNDED))

    def test_a_discount_after_vat_is_refused_for_the_tax_invoice_only(self):
        self.assertEqual(self._refused(_Invoice(**ANSWERED, **GRAND_TOTAL_DISCOUNT), _Engine()), _words(AFTER_VAT))
        self.assertIn("Apply the discount to the total before VAT", _words(AFTER_VAT))
        padded = {**GRAND_TOTAL_DISCOUNT, "apply_discount_on": " Grand Total "}  # the converter trims it too
        self.assertEqual(self._refused(_Invoice(**ANSWERED, **padded), _Engine()), _words(AFTER_VAT))
        for changes in ({"apply_discount_on": "Grand Total", "discount_amount": 0.0},
                        {"apply_discount_on": "Grand Total"}, {**GRAND_TOTAL_DISCOUNT, "apply_discount_on": "Net Total"}):
            with self.subTest(changes=changes):
                facts.check_before_posting(_Invoice(**ANSWERED, **changes), frappe_module=_Engine())  # posts
        # Without a TRN the plain page prints it (Eldon's answer on #1186): test_cmp_046_plain_invoice posts one.
        with mock.patch.object(parties, "plain_sale", side_effect=RuntimeError("unreadable")):  # fail closed
            self.assertEqual(self._refused(TestThePlainDraftIsTold._doc(GRAND_TOTAL_DISCOUNT), _NoTrn()),
                             _words(AFTER_VAT))

    def test_the_draft_is_told_that_it_will_not_post(self):
        engine = _Engine()
        facts.fill_defaults(_Invoice(rounding_adjustment=0.4, **GRAND_TOTAL_DISCOUNT), frappe_module=engine)
        self.assertEqual(engine.messages, [_words(STOPS, ROUNDED, AFTER_VAT)])
        engine = _Engine()  # beside a print blocker, the tax invoice heading no longer says that it posts
        facts.fill_defaults(_Invoice(rounding_adjustment=0.4, advances=[SimpleNamespace(allocated_amount=50.0)]),
                            frappe_module=engine)
        self.assertEqual(engine.messages, [_words("uae_invoice_will_not_print", "uae_advance_allocated_unsupported",
                                                  STOPS, ROUNDED)])
        engine = _NoTrn()  # the plain list does not say "posts" of a rounded total any more
        facts.fill_defaults(TestThePlainDraftIsTold._doc({"rounding_adjustment": 0.5}), frappe_module=engine)
        self.assertEqual(engine.messages, [_words(STOPS, ROUNDED)])
        engine = _NoTrn()
        facts.fill_defaults(TestThePlainDraftIsTold._doc({"rounding_adjustment": 0.5, "terms": "<p>30 days</p>"}),
                            frappe_module=engine)
        self.assertEqual(engine.messages, [_words(PLAIN_STOP_HEAD, "uae_plain_invoice_terms_unsupported", STOPS,
                                                  ROUNDED)])


class TestTheCompanyRecordIsTheTrnAtPosting(unittest.TestCase):
    """#1182 review High: the supplier's TRN is the one on the Company record at posting. The engine fills the
    invoice's own ``company_tax_id`` from the record on a draft save and on an insert, not on the posting save
    of a saved draft, and keeps a value a caller sends then (frappe 15.131.0 ``Document.get_invalid_links``,
    ``_submit``). An invoice whose own field says another TRN (spaces taken away; a blank one too) is refused
    and told to save the draft again; nothing is written. The copy holds the record's TRN and nothing else."""

    def _refused(self, doc, engine):
        with self.assertRaises(_Refused) as caught:
            facts.check_before_posting(doc, frappe_module=engine)
        self.assertIsNone(getattr(doc, F), "nothing is written")
        return str(caught.exception)

    def _copied_trn(self, doc, engine):
        facts.check_before_posting(doc, frappe_module=engine)
        return json.loads(getattr(doc, F))["seller"].get("vat_number")

    def test_a_number_removed_from_the_record_after_the_draft_was_saved_is_refused(self):
        removed = _NoTrn()
        self.assertEqual(self._refused(_Invoice(**ANSWERED), removed), _words(STALE))
        self.assertEqual(self._refused(_Invoice(**ANSWERED, total_taxes_and_charges=5), removed),
                         _words(STALE) + " " + _needs_trn("a total of taxes and charges"))
        # Saved again, the draft holds no TRN: without VAT it posts with none; with VAT the true reason is left.
        self.assertIsNone(self._copied_trn(_Invoice(**ANSWERED, company_tax_id=""), removed))
        self.assertEqual(self._refused(_Invoice(**ANSWERED, company_tax_id="", total_taxes_and_charges=5), removed),
                         _needs_trn("a total of taxes and charges"))

    def test_a_trn_a_caller_sends_is_refused(self):
        for record, sent in (("", facts_tests.TRN), ("", OTHER_TRN), (facts_tests.TRN, OTHER_TRN)):
            for vat in ({}, {"total_taxes_and_charges": 5}):
                with self.subTest(record=record, sent=sent, vat=bool(vat)):
                    message = self._refused(_Invoice(**ANSWERED, company_tax_id=sent, **vat), _WithTrn(record))
                    self.assertTrue(message.startswith(_words(STALE)))
        for sent in (5, ["x"]):  # not a text: refused (fail closed)
            with self.subTest(sent=sent):
                self.assertEqual(self._refused(_Invoice(**ANSWERED, company_tax_id=sent), _Engine()), _words(STALE))

    def test_the_words_are_true_also_when_the_record_holds_no_number(self):  # #1182 review Nit
        # The record has none and the invoice holds one: saving takes the blank, so the words never promise a number.
        message = self._refused(_Invoice(**ANSWERED), _NoTrn())
        self.assertEqual(message, _words(STALE))
        self.assertIn("another number, or none", message)
        self.assertIn("so that it takes what the record holds", message)
        self.assertNotIn("takes that TRN", message)

    def test_a_first_number_added_while_drafts_wait(self):
        doc = _Invoice(**ANSWERED, company_tax_id="")
        self.assertEqual(self._refused(doc, _Engine()), _words(STALE))
        doc.company_tax_id = facts_tests.TRN  # the draft saved again takes the record's TRN
        self.assertEqual(self._copied_trn(doc, _Engine()), facts_tests.TRN)

    def test_a_number_corrected_by_one_digit(self):
        doc = _Invoice(**ANSWERED, company_tax_id="100000000000004")
        self.assertEqual(self._refused(doc, _Engine()), _words(STALE))
        doc.company_tax_id = facts_tests.TRN
        self.assertEqual(self._copied_trn(doc, _Engine()), facts_tests.TRN)

    def test_spaces_count_as_blank_and_around_a_number_change_nothing(self):  # #1182 review Low 1
        # One space in the field, a number on the record: refused, never posted without a number.
        for vat in ({}, {"total_taxes_and_charges": 5}):
            with self.subTest(vat=bool(vat)):
                self.assertEqual(self._refused(_Invoice(**ANSWERED, company_tax_id=" ", **vat), _Engine()),
                                 _words(STALE))
        # Spaces on both sides of no number: no TRN, and with VAT the message that the company has none is true.
        self.assertIsNone(self._copied_trn(_Invoice(**ANSWERED, company_tax_id=" "), _WithTrn("   ")))
        self.assertEqual(self._refused(_Invoice(**ANSWERED, company_tax_id=" ", total_taxes_and_charges=5),
                                       _WithTrn("   ")), _needs_trn("a total of taxes and charges"))
        # Spaces around the same number: it posts, and the copy holds the record's number without them.
        padded = f"  {facts_tests.TRN} "
        self.assertEqual(self._copied_trn(_Invoice(**ANSWERED, company_tax_id=padded), _Engine()), facts_tests.TRN)
        self.assertEqual(self._copied_trn(_Invoice(**ANSWERED), _WithTrn(padded)), facts_tests.TRN)

    def test_also_when_the_country_pack_cannot_be_read(self):
        with mock.patch.object(routing, "_load_ae_pack", side_effect=OSError("no pack")):
            self.assertEqual(self._refused(_Invoice(**ANSWERED, company_tax_id=OTHER_TRN), _Engine()),
                             _words(STALE, "uae_country_pack_unavailable"))

    def test_a_point_of_sale_opening_or_amended_invoice_is_judged_the_same(self):
        for changes in ({"is_pos": 1}, {"is_opening": "Yes"}, {"amended_from": "SINV-1"}):
            with self.subTest(changes=changes):
                self.assertEqual(self._refused(_Invoice(**ANSWERED, company_tax_id=OTHER_TRN, **changes), _Engine()),
                                 _words(STALE))
                self.assertEqual(self._copied_trn(_Invoice(**ANSWERED, **changes), _Engine()), facts_tests.TRN)

    def test_the_draft_warning_and_the_copy_judge_the_record(self):
        # A draft save has just filled the field from the record, so the draft is not told to save again; the
        # questions are asked of the record's TRN, whatever the field holds, and the copy (which chooses the
        # plain page, point 6) holds the record's TRN.
        engine = _NoTrn()
        facts.fill_defaults(_Invoice(total_taxes_and_charges=5), frappe_module=engine)  # field: the old TRN
        self.assertEqual(engine.messages, [_words(STOPS, NEEDS_TRN)])
        engine = _NoTrn()
        facts.fill_defaults(_Invoice(), frappe_module=engine)  # field: the old TRN, no VAT: prints plain
        self.assertEqual(engine.messages, [])
        self.assertFalse(parties.copied_parties(_NoTrn(), _Invoice())[0].get("vat_number"))
        self.assertEqual(parties.copied_parties(_Engine(), _Invoice(company_tax_id=""))[0]["vat_number"],
                         facts_tests.TRN)
        engine = _Engine()
        facts.fill_defaults(_Invoice(company_tax_id="12345", total_taxes_and_charges=5), frappe_module=engine)
        self.assertEqual(engine.messages, [])  # judged on the field first, this would be warned of a bad TRN
        self.assertEqual(parties.print_refusals(_Engine(), _Invoice(company_tax_id="12345")), [])

    def test_a_saudi_invoice_reads_its_own_field_as_before(self):
        # Only the UAE copy reads the record alone; the Saudi and neutral prints keep the invoice's own field
        # first, and posting checks nothing for a company outside the UAE.
        doc = _posted(currency="SAR", company_tax_id="310122393500003")
        invoice, mode = sales_invoice_to_zatca_dict(doc, frappe_module=_Site(None, trn="399999999900003"))
        self.assertEqual((invoice["seller"]["vat_number"], mode), ("310122393500003", "zatca_sa"))
        saudi = _Invoice(company="Riyadh Co", company_tax_id="310122393500003", **ANSWERED)
        facts.check_before_posting(saudi, frappe_module=_Engine())
        self.assertIsNone(getattr(saudi, F))


class TestTheFirstMarkIsNamed(unittest.TestCase):
    """#1182 review Low 2: the refusal names the first VAT mark it found, and its row or line."""

    def _message(self, **changes):
        with self.assertRaises(_Refused) as caught:
            facts.check_before_posting(_without_trn(**{**ANSWERED, **changes}), frappe_module=_NoTrn())
        return str(caught.exception)

    def test_the_line_is_the_engine_row_number_else_the_place(self):
        plain = SimpleNamespace(item_tax_rate="{}")
        self.assertEqual(self._message(items=[plain, SimpleNamespace(idx=7, is_exempt=1)]),
                         _needs_trn("an exempt mark on item line 7"))
        self.assertEqual(self._message(items=[plain, plain, SimpleNamespace(vat_category="Z")]),
                         _needs_trn("a VAT category on item line 3"))
        self.assertEqual(self._message(taxes=[SimpleNamespace(idx=2, rate=5)]), _needs_trn("tax or charge row 2"))

    def test_the_first_in_order_is_named(self):
        self.assertEqual(self._message(items=[SimpleNamespace(is_exempt=1)], total_taxes_and_charges=5,
                                       **{facts.FLAG_FIELDS["reverse_charge"]: "Yes"}),
                         _needs_trn("a total of taxes and charges"))
        self.assertEqual(self._message(items=[SimpleNamespace(item_tax_rate='{"VAT - G": 0}', is_zero_rated=1)]),
                         _needs_trn("a VAT rate on item line 1"))

    def test_each_word_is_in_both_languages(self):
        group = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))["groups"]["documents"]
        keys = [k for k in group if k.startswith("uae_vat_mark_")]
        self.assertEqual(len(keys), 11)
        for key in keys:
            with self.subTest(key=key):
                self.assertTrue(group[key]["ar"].strip() and group[key]["en"].strip())
                self.assertFalse(group[key]["reviewed"])


class TestTheNewWords(unittest.TestCase):
    """#1161 review Low L1 and card 32: each message names the way out, in both languages."""

    WAY_OUT = {"uae_buyer_trn_missing": (("سجل العميل", "واحفظها", "لتأخذ الرقم", "«لا»"),
                                         ("customer's record", "save it", "takes the TRN", "answer No")),
               NEEDS_TRN: (("سجل الشركة", "واحفظها", "غير مسجلة", "احذف", "أجب «لا»", "مبلغ ضريبة مسترد للسياح", "سجل الصنف",
                            "ثم احفظ المسودة", "ثم أزل العلامة من البند",
                            "«لا» صحيحة"),
                           ("company's record", "save it", "not registered", "remove", "raised by the buyer",
                            "tourists", "change the item's record", "then save the draft",
                            "then untick the mark on the line", "Answer No to a question only where No is true"))}

    def test_each_names_the_way_out_and_never_the_engine(self):
        group = json.loads(CATALOGUE_PATH.read_text(encoding="utf-8"))["groups"]["documents"]
        for key, (arabic, english) in self.WAY_OUT.items():
            self.assertFalse(group[key]["reviewed"])
            for language, words in (("ar", arabic), ("en", english)):
                self.assertNotRegex(group[key][language].lower(), "frappe|erpnext")
                for word in words:
                    with self.subTest(key=key, language=language, word=word):
                        self.assertIn(word, group[key][language])


if __name__ == "__main__":
    unittest.main()
