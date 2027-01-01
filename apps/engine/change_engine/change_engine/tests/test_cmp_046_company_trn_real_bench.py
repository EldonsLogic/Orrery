"""CMP-046 on the real bench: the company TRN on a UAE invoice, and the plain invoice's half-fils line.

Runs inside the pinned bench through the CE-SEC-005 live connection (RealBenchTestCase): with
``CE_SEC_005_REAL_BENCH=1`` a missing engine or site fails closed; offline it skips. It checks on the engine itself
what the offline suites can only assume (#1182 review Low 2):

- a draft save fills the invoice's own ``company_tax_id`` from the Company record: a changed number, and a blank
  one when the record holds none;
- the save that posts a saved draft does not, and keeps a value a caller sends, so posting compares the invoice
  with the record (``uae_supplier_trn_not_current``); saving the draft again lets it post with the record's TRN;
- a line whose amount the engine rounds half a fils the other way from the plain page (1.5 x 0.29) warns the draft
  of a company without a TRN, and posting still goes ahead (PR 1186 review Low 2).
- the site has the dirham's smallest fraction (0.01) from our install, so AED 105.35 stays 105.35 and posts; with
  the fraction blank the engine rounds it to 105.00, the draft is warned and posting is refused in our words; once
  the fraction is set again a save gives the exact total and it posts (ADR-0188).
- on a save that suggests nothing (here a debit note), a new customer and an amendment's first save ask every answer
  again, and an Implementing State answer given there stays tied to the delivery address (ADR-0142 addendum of
  2026-12-31, Proposed).
- a person's answer is asked again when its facts change, also when the address record it rests on is edited after the
  invoice was last saved (ADR-0142 addendum 2): posting straight away is refused, a save of the customer changes
  nothing, and after one draft save and the answers given again the invoice posts.
- an Arabic user gets those messages in Arabic (ADR-0142 addendum 3). A save or a posting with the own rights of a
  user who may not read the delivery address is refused by the engine itself, before our checks run, and changes
  nothing; after its record is edited, the next save by a user who may read it asks again, and one round then posts.

The company, its addresses, the customer, the items, the invoices and one limited user with its two address rights are
made here and removed at the end (with one Arabic user), except
the company, which stays as other bench classes' companies do; its default tax templates are default again at the end,
and the dirham's fraction is what it was.
The end runs also when the set-up fails, and each removal is tried and committed on its own (PR 1193 review Low 5).
All data is synthetic and the CI site is throwaway.
"""
from __future__ import annotations

import json
from decimal import Decimal

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

from change_engine.patches import cmp_046_exact_totals as exact
from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats import uae_party_facts as parties
from change_engine.print_formats.document_labels import DOCUMENT_LABELS

# Import modules, not classes: a TestCase class bound by name here would be collected again.
from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench
from change_engine.tests import test_erp_037_branded_real_bench as _e37

CO = {"company": "CMP046 Bench Trading UAE", "abbr": "C46B", "country": "United Arab Emirates", "currency": "AED"}
CUSTOMER, OTHER_CUSTOMER = "CMP046 Bench Buyer", "CMP046 Bench Buyer Two"
ITEM, WEIGHED_ITEM = "C046-SVC", "C046-KG"
DAY = "2026-12-20"
TRN, NEW_TRN, SENT_TRN = "100000000000003", "100000000000011", "100000000000099"
STALE = DOCUMENT_LABELS[parties.TRN_NOT_CURRENT][1]
HALF_FILS = DOCUMENT_LABELS["uae_plain_invoice_line_amount_disagrees"][1]
ROUNDED = DOCUMENT_LABELS[facts.ROUNDED_TOTAL_NOT_POSTABLE][1]
FRACTION = "smallest_currency_fraction_value"
IMPLEMENTING = facts.FLAG_FIELDS["implementing_state_supply"]
ASKED = DOCUMENT_LABELS[facts.LABEL_KEYS[IMPLEMENTING]][1]
LIMITED = "cmp046-limited@example.com"  # synthetic
ARABIC = "cmp046-arabic@example.com"  # synthetic


def _set_trn(value: str) -> None:
    frappe.db.set_value("Company", CO["company"], "tax_id", value)
    frappe.db.commit()


def _set_aed_fraction(value) -> None:
    frappe.db.set_value("Currency", "AED", FRACTION, value)
    frappe.db.commit()
    frappe.clear_cache(doctype="Currency")
    frappe.db.value_cache.clear()  # the engine reads the fraction with this connection's own cache


def _messages() -> list[str]:
    out = []
    for entry in getattr(frappe.local, "message_log", None) or []:
        entry = json.loads(entry) if isinstance(entry, str) else entry
        out.append(str(entry.get("message", "")))
    return out


class TestCmp046CompanyTrnRealBench(_sec005_bench.RealBenchTestCase):
    """The engine fills the company TRN on a draft save only; posting compares it with the record."""

    _created: list = []
    _defaults: list = []
    _fraction = None
    _seller = _buyer = _buyer_abu_dhabi = _buyer_paris = _other_buyer = ""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._created, cls._defaults, cls._fraction = [], [], None
        try:
            cls._set_up()
        except BaseException:
            try:
                cls._undo()
            finally:
                super().tearDownClass()
            raise

    @classmethod
    def _set_up(cls) -> None:
        _e37._ensure_company(CO)
        _e37._ensure_fiscal_year(DAY)
        # No VAT on these invoices: no tax template of this company is a default one until the end.
        cls._defaults = frappe.get_all("Sales Taxes and Charges Template",
                                       filters={"company": CO["company"], "is_default": 1}, pluck="name")
        for template in cls._defaults:
            frappe.db.set_value("Sales Taxes and Charges Template", template, "is_default", 0)
        for code, uom in ((ITEM, "Nos"), (WEIGHED_ITEM, "Kg")):
            if not frappe.db.exists("Item", code):
                frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": f"CMP046 {code}",
                                "item_group": _e37._leaf("Item Group"), "stock_uom": uom,
                                "is_stock_item": 0}).insert(ignore_permissions=True)
                cls._created.append(("Item", code))
        for customer in (CUSTOMER, OTHER_CUSTOMER):
            if not frappe.db.exists("Customer", customer):
                frappe.get_doc({"doctype": "Customer", "customer_name": customer, "customer_type": "Company",
                                "customer_group": _e37._leaf("Customer Group"),
                                "territory": _e37._leaf("Territory")}).insert(ignore_permissions=True)
                cls._created.append(("Customer", customer))
        dubai = {"address_line1": "Sheikh Zayed Road", "city": "Dubai", "pincode": "00000",
                 "country": "United Arab Emirates"}
        cls._seller = _e37._address("CMP046 Seller", "Company", CO["company"], is_your_company_address=1, **dubai)
        cls._buyer = _e37._address("CMP046 Buyer", "Customer", CUSTOMER, **dubai)
        cls._buyer_abu_dhabi = _e37._address("CMP046 Buyer Abu Dhabi", "Customer", CUSTOMER, address_type="Shipping",
                                             address_line1="Corniche Road", city="Abu Dhabi", pincode="00000",
                                             country="United Arab Emirates")
        cls._buyer_paris = _e37._address("CMP046 Buyer Paris", "Customer", CUSTOMER, address_type="Shipping",
                                         address_line1="Rue de Rivoli", city="Paris", pincode="75001",
                                         country="France")
        cls._other_buyer = _e37._address("CMP046 Buyer Two", "Customer", OTHER_CUSTOMER, **dubai)
        cls._created += [("Address", cls._seller), ("Address", cls._buyer), ("Address", cls._buyer_abu_dhabi),
                         ("Address", cls._buyer_paris), ("Address", cls._other_buyer)]
        frappe.db.commit()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls._undo()
        finally:
            super().tearDownClass()

    @classmethod
    def _undo(cls) -> None:
        """Each step on its own and committed, so one that fails leaves the others done; the failures are raised."""
        if frappe is None:
            return
        frappe.db.rollback()
        frappe.set_user("Administrator")
        steps = [(f"remove {doctype} {name}", cls._remove, (doctype, name)) for doctype, name in reversed(cls._created)]
        steps += [(f"make {template} default again", frappe.db.set_value,
                   ("Sales Taxes and Charges Template", template, "is_default", 1)) for template in cls._defaults]
        steps.append(("clear the company TRN", _set_trn, ("",)))
        if cls._fraction is not None:
            steps.append(("give the dirham its fraction back", _set_aed_fraction, (cls._fraction,)))
        failed = []
        for what, step, args in steps:
            try:
                step(*args)
                frappe.db.commit()
            except Exception as exc:  # noqa: BLE001 - every step is tried; the failures are raised below
                frappe.db.rollback()
                failed.append(f"{what}: {exc}")
        if failed:
            raise RuntimeError("CMP-046 bench clean-up failed: " + "; ".join(failed))

    @staticmethod
    def _remove(doctype: str, name: str) -> None:
        if not frappe.db.exists(doctype, name):
            return
        if frappe.db.get_value(doctype, name, "docstatus") == 1:
            frappe.get_doc(doctype, name).cancel()
        frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)

    def _draft(self, lines=((ITEM, 1, 100.0),)) -> "frappe.model.document.Document":
        doc = frappe.get_doc({
            "doctype": "Sales Invoice", "company": CO["company"], "customer": CUSTOMER, "currency": CO["currency"],
            "posting_date": DAY, "set_posting_time": 1, "posting_time": "10:00:00", "due_date": DAY,
            "ignore_pricing_rule": 1, "update_stock": 0, "company_address": self._seller,
            "customer_address": self._buyer, "shipping_address_name": self._buyer,
            facts.SUPPLY_DATE_FIELD: DAY, facts.BUYER_REGISTERED_FIELD: "No",  # a person's answer
            "items": [{"item_code": code, "qty": qty, "rate": rate} for code, qty, rate in lines],
        })
        doc.insert(ignore_permissions=True)
        self._created.append(("Sales Invoice", doc.name))
        frappe.db.commit()
        self.assertEqual(doc.get("taxes") or [], [], "the invoice carries no VAT")
        return doc

    def _reloaded(self, doc):
        return frappe.get_doc("Sales Invoice", doc.name)

    def _refused(self, doc) -> str:
        with self.assertRaises(frappe.ValidationError) as caught:
            doc.submit()
        frappe.db.rollback()
        self.assertEqual(frappe.db.get_value("Sales Invoice", doc.name, "docstatus"), 0)
        return str(caught.exception)

    def test_01_a_draft_save_fills_the_company_trn_from_the_record(self) -> None:
        _set_trn(TRN)
        doc = self._draft()
        self.assertEqual(doc.company_tax_id, TRN)
        _set_trn(NEW_TRN)
        doc = self._reloaded(doc)
        self.assertEqual(doc.company_tax_id, TRN)  # stored, until the draft is saved
        doc.save(ignore_permissions=True)
        self.assertEqual(self._reloaded(doc).company_tax_id, NEW_TRN)
        _set_trn("")
        doc = self._reloaded(doc)
        doc.save(ignore_permissions=True)
        self.assertFalse(self._reloaded(doc).company_tax_id)  # a blank record clears it

    def test_02_posting_compares_with_the_record_and_a_save_lets_it_post(self) -> None:
        _set_trn(TRN)
        doc = self._draft()
        _set_trn("")  # the record changed after the draft was saved: posting does not refill the field
        self.assertIn(STALE, self._refused(self._reloaded(doc)))
        _set_trn(TRN)
        sent = self._reloaded(doc)
        sent.company_tax_id = SENT_TRN  # a value a caller sends with posting is kept by the engine
        self.assertIn(STALE, self._refused(sent))
        _set_trn(NEW_TRN)
        again = self._reloaded(doc)
        again.save(ignore_permissions=True)  # the way out the words name: save the draft again
        again = self._reloaded(doc)
        again.submit()
        frappe.db.commit()
        posted = self._reloaded(doc)
        self.assertEqual((posted.docstatus, posted.company_tax_id), (1, NEW_TRN))
        self.assertEqual(json.loads(posted.get(parties.PARTY_FACTS_FIELD))["seller"]["vat_number"], NEW_TRN)

    def test_03_without_a_trn_a_line_half_a_fils_off_is_warned_and_still_posts(self) -> None:
        _set_trn("")
        with _e37._commercial_rounding():
            frappe.local.message_log = []
            doc = self._draft(lines=((WEIGHED_ITEM, 1.5, 0.29), (ITEM, 1, 100.0)))
            low = doc.items[0]
            # The engine multiplies in binary floating point and stores 0.43 for 0.435 (ERP-030 test_08); the
            # plain page rounds 0.435 half away from zero to 0.44 and refuses the line, so the draft is told.
            self.assertEqual(Decimal(str(low.net_amount)), Decimal("0.43"))
            self.assertTrue(any(HALF_FILS in message for message in _messages()), _messages())
            doc = self._reloaded(doc)
            doc.submit()  # a warning, never a refusal
            frappe.db.commit()
        posted = self._reloaded(doc)
        self.assertEqual(posted.docstatus, 1)
        self.assertFalse(json.loads(posted.get(parties.PARTY_FACTS_FIELD))["seller"]["vat_number"])

    def test_04_the_dirham_has_its_fraction_so_a_total_stays_exact_and_a_rounded_one_does_not_post(self) -> None:
        _set_trn("")
        type(self)._fraction = frappe.db.get_value("Currency", "AED", FRACTION)
        self.assertEqual(Decimal(str(self._fraction or 0)), Decimal("0.01"), "set by our install (ADR-0188)")
        exact_doc = self._draft(lines=((ITEM, 1, 105.35),))
        self.assertEqual((Decimal(str(exact_doc.rounded_total)), Decimal(str(exact_doc.rounding_adjustment))),
                         (Decimal("105.35"), Decimal("0")))
        self._reloaded(exact_doc).submit()
        frappe.db.commit()
        self.assertEqual(self._reloaded(exact_doc).docstatus, 1)

        _set_aed_fraction(0)  # as a new site had it before ADR-0188
        frappe.local.message_log = []
        doc = self._draft(lines=((ITEM, 1, 105.35),))
        self.assertEqual((Decimal(str(doc.rounded_total)), Decimal(str(doc.rounding_adjustment))),
                         (Decimal("105"), Decimal("-0.35")))
        self.assertTrue(any(ROUNDED in message for message in _messages()), _messages())
        self.assertIn(ROUNDED, self._refused(self._reloaded(doc)))

        self.assertEqual(exact.apply_exact_totals(frappe), ({"AED": "0.01"}, []))
        frappe.db.commit()
        frappe.db.value_cache.clear()
        again = self._reloaded(doc)
        again.save(ignore_permissions=True)  # the draft takes the exact total at its next save
        again = self._reloaded(doc)
        self.assertEqual(Decimal(str(again.rounding_adjustment)), Decimal("0"))
        again.submit()
        frappe.db.commit()
        self.assertEqual(self._reloaded(doc).docstatus, 1)

    def _answers(self, doc) -> tuple:
        doc = self._reloaded(doc)
        return tuple(doc.get(field) or "" for field in facts.ANSWER_FIELDS), doc.get(facts.SOURCE_FIELD)

    def test_05_a_save_that_suggests_nothing_asks_again_after_a_new_customer_and_ties_answers_to_their_facts(self):
        _set_trn(TRN)
        with self.subTest("a new customer on a debit note's draft: every answer is asked again"):
            doc = self._draft()
            self.assertTrue(all(self._answers(doc)[0]), "the draft has every answer")
            doc = self._reloaded(doc)
            doc.is_debit_note = 1
            doc.customer, doc.customer_address, doc.shipping_address_name = (OTHER_CUSTOMER, self._other_buyer,
                                                                            self._other_buyer)
            doc.save(ignore_permissions=True)
            frappe.db.commit()
            self.assertEqual(self._answers(doc), (("",) * len(facts.ANSWER_FIELDS), "-" * len(facts.ANSWER_FIELDS)))
            self.assertEqual(str(self._reloaded(doc).get(facts.SUPPLY_DATE_FIELD)), DAY, "the date of supply stays")
            back = self._reloaded(doc)
            back.is_debit_note = 0
            self._refused(back)  # nothing was suggested for the new customer: posting asks

        with self.subTest("an amendment saved first as a debit note: every answer is asked again"):
            first = self._draft()
            self._reloaded(first).submit()
            frappe.db.commit()
            self._reloaded(first).cancel()
            frappe.db.commit()
            amended = frappe.copy_doc(self._reloaded(first))  # as the Amend button: the answers are copied
            amended.amended_from, amended.docstatus, amended.is_debit_note = first.name, 0, 1
            amended.insert(ignore_permissions=True)
            self._created.append(("Sales Invoice", amended.name))
            frappe.db.commit()
            self.assertEqual(self._answers(amended),
                             (("",) * len(facts.ANSWER_FIELDS), "-" * len(facts.ANSWER_FIELDS)))
            back = self._reloaded(amended)
            back.is_debit_note = 0
            self._refused(back)

        with self.subTest("Implementing State given on a debit note stays tied to the delivery address"):
            doc = self._draft()
            doc = self._reloaded(doc)
            doc.is_debit_note, doc.shipping_address_name = 1, self._buyer_abu_dhabi
            doc.set(IMPLEMENTING, "Yes")  # a fact changes in the same save: cleared, asked at posting
            doc.save(ignore_permissions=True)
            frappe.db.commit()
            self.assertEqual(self._reloaded(doc).get(IMPLEMENTING) or "", "")
            doc = self._reloaded(doc)
            doc.set(IMPLEMENTING, "No")  # given again on the note
            doc.save(ignore_permissions=True)
            frappe.db.commit()
            back = self._reloaded(doc)
            back.is_debit_note, back.shipping_address_name = 0, self._buyer_paris  # the delivery moves abroad
            self.assertIn(ASKED, self._refused(back))

    def test_06_a_person_s_answer_on_a_uae_draft_is_asked_again_when_its_facts_change(self):
        _set_trn(TRN)
        again = DOCUMENT_LABELS["uae_answers_asked_again"][1]
        with self.subTest("Implementing State typed on the draft, then the delivery address changes"):
            doc = self._reloaded(self._draft())
            doc.set(IMPLEMENTING, "Yes")
            doc.save(ignore_permissions=True)
            frappe.db.commit()
            self.assertEqual(self._reloaded(doc).get(IMPLEMENTING), "Yes", "kept while its facts stand")
            doc = self._reloaded(doc)
            doc.shipping_address_name = self._buyer_abu_dhabi
            frappe.local.message_log = []
            doc.save(ignore_permissions=True)
            frappe.db.commit()
            self.assertEqual(self._reloaded(doc).get(IMPLEMENTING) or "", "")
            self.assertIn(f"{again} {ASKED}", _messages())
            self.assertIn(ASKED, self._refused(self._reloaded(doc)))

        with self.subTest("registration typed on the draft, then the customer's TRN changes on its own record"):
            registered = facts.BUYER_REGISTERED_FIELD
            doc = self._draft()  # "No" by a person, no TRN on the customer
            self.assertEqual(self._reloaded(doc).get(registered), "No")
            try:
                frappe.db.set_value("Customer", CUSTOMER, "tax_id", NEW_TRN)
                frappe.db.commit()
                doc = self._reloaded(doc)
                doc.save(ignore_permissions=True)  # the engine copies the customer's TRN onto the draft first
                frappe.db.commit()
                saved = self._reloaded(doc)
                self.assertEqual((saved.tax_id, saved.get(registered) or ""), (NEW_TRN, ""))
                self.assertIn(DOCUMENT_LABELS["uae_buyer_registration_missing"][1], self._refused(saved))
            finally:
                frappe.db.set_value("Customer", CUSTOMER, "tax_id", None)
                frappe.db.commit()

        with self.subTest("the address record is edited after the last save: asked again once, then it posts"):
            registered = DOCUMENT_LABELS[facts.LABEL_KEYS[facts.BUYER_REGISTERED_FIELD]][1]
            doc = self._reloaded(self._draft())  # registration "No" by a person; billing and delivery: one record
            doc.set(IMPLEMENTING, "Yes")
            doc.save(ignore_permissions=True)
            frappe.db.commit()
            address = frappe.get_doc("Address", self._buyer)
            address.phone = "+971 4 000 0000"  # any edit of the record; its country stays
            address.save(ignore_permissions=True)
            frappe.db.commit()
            frappe.local.message_log = []
            self.assertIn(ASKED, self._refused(self._reloaded(doc)))  # posted straight away: asked again
            self.assertIn(f"{again} {registered}, {ASKED}", _messages())
            frappe.get_doc("Customer", CUSTOMER).save(ignore_permissions=True)  # a save of the customer: no edit
            frappe.db.commit()
            doc = self._reloaded(doc)
            self.assertEqual(doc.get(IMPLEMENTING), "Yes", "a refused posting changes nothing")
            frappe.local.message_log = []
            doc.save(ignore_permissions=True)  # the way out: save the draft, then answer again
            frappe.db.commit()
            self.assertEqual(self._reloaded(doc).get(IMPLEMENTING) or "", "")
            self.assertIn(f"{again} {registered}, {ASKED}", _messages())
            doc = self._reloaded(doc)
            doc.set(facts.BUYER_REGISTERED_FIELD, "No")
            doc.set(IMPLEMENTING, "Yes")
            doc.save(ignore_permissions=True)
            frappe.db.commit()
            self._reloaded(doc).submit()
            frappe.db.commit()
            posted = self._reloaded(doc)
            self.assertEqual((posted.docstatus, posted.get(IMPLEMENTING)), (1, "Yes"))

        with self.subTest("an Arabic user: the answers asked again and the refusal are in Arabic"):
            lang_was = frappe.local.lang
            doc = self._reloaded(self._draft())
            self._arabic_user()
            try:
                frappe.set_user(ARABIC)
                frappe.set_user_lang(ARABIC)  # as the engine does when a session starts: the user's own language
                self.assertEqual(frappe.local.lang, "ar")
                doc.set(IMPLEMENTING, "Yes")
                doc.save(ignore_permissions=True)
                frappe.db.commit()
                doc = self._reloaded(doc)
                doc.shipping_address_name = self._buyer_abu_dhabi
                frappe.local.message_log = []
                doc.save(ignore_permissions=True)
                frappe.db.commit()
                arabic = DOCUMENT_LABELS[facts.LABEL_KEYS[IMPLEMENTING]][0]
                self.assertIn(f"{DOCUMENT_LABELS['uae_answers_asked_again'][0]} {arabic}", _messages())
                refusal = self._refused(self._reloaded(doc))
                self.assertIn(DOCUMENT_LABELS["uae_special_cases_missing"][0], refusal)
                self.assertNotIn(DOCUMENT_LABELS["uae_special_cases_missing"][1], refusal)
            finally:
                frappe.set_user("Administrator")
                frappe.local.lang = lang_was

        with self.subTest("a user who may not read the delivery address: the engine refuses that user's own save"):
            doc = self._reloaded(self._draft())  # registration "No" by a person; billing in Dubai
            doc.shipping_address_name = self._buyer_abu_dhabi
            doc.set(IMPLEMENTING, "Yes")
            doc.save(ignore_permissions=True)
            frappe.db.commit()
            self._limited_user()
            address = frappe.get_doc("Address", self._buyer_abu_dhabi)
            address.phone = "+971 2 000 0000"  # any edit of the record; its country stays
            address.save(ignore_permissions=True)
            frappe.db.commit()
            stored = frappe.db.get_value("Sales Invoice", doc.name, [IMPLEMENTING, "modified"])
            try:
                frappe.set_user(LIMITED)
                self.assertFalse(frappe.has_permission("Address", "read", doc=self._buyer_abu_dhabi))
                self.assertTrue(frappe.has_permission("Address", "read", doc=self._buyer))
                self.assertTrue(frappe.has_permission("Sales Invoice", "write", doc=doc.name))
                self.assertTrue(frappe.has_permission("Sales Invoice", "submit", doc=doc.name))
                frappe.local.message_log = []
                with self.assertRaises(frappe.PermissionError):
                    self._reloaded(doc).save()  # with the user's own rights: refused before our checks run
                said = " ".join(_messages())
                frappe.db.rollback()
                with self.assertRaises(frappe.PermissionError):
                    self._reloaded(doc).submit()
                frappe.db.rollback()
            finally:
                frappe.set_user("Administrator")
            self.assertEqual(frappe.db.get_value("Sales Invoice", doc.name, [IMPLEMENTING, "modified"]), stored)
            self.assertNotIn(again, said)
            # The edit is not lost: the next save by a user who may read the address asks again; one round posts.
            doc = self._reloaded(doc)
            frappe.local.message_log = []
            doc.save(ignore_permissions=True)
            frappe.db.commit()
            self.assertEqual(self._reloaded(doc).get(IMPLEMENTING) or "", "")
            self.assertIn(f"{again} {ASKED}", _messages())
            doc = self._reloaded(doc)
            doc.set(IMPLEMENTING, "Yes")
            doc.save(ignore_permissions=True)
            frappe.db.commit()
            self._reloaded(doc).submit()
            frappe.db.commit()
            posted = self._reloaded(doc)
            self.assertEqual((posted.docstatus, posted.get(IMPLEMENTING)), (1, "Yes"))

    def _arabic_user(self) -> None:
        """A user of the accounts whose own language is Arabic."""
        if not frappe.db.exists("User", ARABIC):
            frappe.get_doc({"doctype": "User", "email": ARABIC, "first_name": "CMP046", "send_welcome_email": 0,
                            "user_type": "System User", "language": "ar", "roles": [{"role": "Accounts User"}]}).insert(
                ignore_permissions=True)
            self._created.append(("User", ARABIC))
            frappe.db.commit()

    def _limited_user(self) -> None:
        """A user of the accounts who may read the supplier's and the billing address, not the delivery address."""
        if not frappe.db.exists("User", LIMITED):
            frappe.get_doc({"doctype": "User", "email": LIMITED, "first_name": "CMP046", "send_welcome_email": 0,
                            "user_type": "System User", "roles": [{"role": "Accounts User"}]}).insert(
                ignore_permissions=True)
            self._created.append(("User", LIMITED))
        for address in (self._seller, self._buyer):
            if not frappe.db.exists("User Permission", {"user": LIMITED, "allow": "Address", "for_value": address}):
                perm = frappe.get_doc({"doctype": "User Permission", "user": LIMITED, "allow": "Address",
                                       "for_value": address, "apply_to_all_doctypes": 0,
                                       "applicable_for": "Address"}).insert(ignore_permissions=True)
                self._created.append(("User Permission", perm.name))
        frappe.db.commit()
