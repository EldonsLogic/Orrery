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

The company, its addresses, the customer, the items and the invoices are made here and removed at the end, except
the company, which stays as other bench classes' companies do; its default tax templates are default again at the end.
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

from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats import uae_party_facts as parties
from change_engine.print_formats.document_labels import DOCUMENT_LABELS

# Import modules, not classes: a TestCase class bound by name here would be collected again.
from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench
from change_engine.tests import test_erp_037_branded_real_bench as _e37

CO = {"company": "CMP046 Bench Trading UAE", "abbr": "C46B", "country": "United Arab Emirates", "currency": "AED"}
CUSTOMER = "CMP046 Bench Buyer"
ITEM, WEIGHED_ITEM = "C046-SVC", "C046-KG"
DAY = "2026-12-20"
TRN, NEW_TRN, SENT_TRN = "100000000000003", "100000000000011", "100000000000099"
STALE = DOCUMENT_LABELS[parties.TRN_NOT_CURRENT][1]
HALF_FILS = DOCUMENT_LABELS["uae_plain_invoice_line_amount_disagrees"][1]


def _set_trn(value: str) -> None:
    frappe.db.set_value("Company", CO["company"], "tax_id", value)
    frappe.db.commit()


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
    _seller = _buyer = ""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._created, cls._defaults = [], []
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
        if not frappe.db.exists("Customer", CUSTOMER):
            frappe.get_doc({"doctype": "Customer", "customer_name": CUSTOMER, "customer_type": "Company",
                            "customer_group": _e37._leaf("Customer Group"),
                            "territory": _e37._leaf("Territory")}).insert(ignore_permissions=True)
            cls._created.append(("Customer", CUSTOMER))
        dubai = {"address_line1": "Sheikh Zayed Road", "city": "Dubai", "pincode": "00000",
                 "country": "United Arab Emirates"}
        cls._seller = _e37._address("CMP046 Seller", "Company", CO["company"], is_your_company_address=1, **dubai)
        cls._buyer = _e37._address("CMP046 Buyer", "Customer", CUSTOMER, **dubai)
        cls._created += [("Address", cls._seller), ("Address", cls._buyer)]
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
