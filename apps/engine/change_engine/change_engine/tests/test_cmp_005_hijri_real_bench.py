"""CMP-005: Hijri companion hook through a real update-after-submit on the pinned bench.

The unit suite (test_cmp_005_hijri_dates.py) calls sync_companions directly; this live class proves the
engine dispatches it from hooks.py doc_events["*"]["before_update_after_submit"] when a submitted document
is saved again: a companion tampered with after submission (companions are allow_on_submit Data fields) is
recomputed from the Gregorian source and persisted, and the engine's update-after-submit guard accepts the
hook's write.

It reuses the CE-SEC-005 live connection (RealBenchTestCase), so the same rules apply: with
``CE_SEC_005_REAL_BENCH=1`` a missing Frappe runtime or site fails closed; offline it skips cleanly.
Synthetic data only: the Quotation has no ledger or stock effect, and no accounting is computed or checked.
"""
from __future__ import annotations

import unittest

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

# Import the module, not its classes: a TestCase class bound by name here would be collected (and run)
# again from this module by unittest.
from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench

if frappe is not None:
    from change_engine.i18n.hijri_fields import companion_fields

CMP005_COMPANY = "CMP005 Synthetic Trading"
CMP005_ABBR = "C005"
CMP005_CUSTOMER = "CMP005 Synthetic Customer"
CMP005_ITEM = "CMP005-SVC"
CMP005_HOOK = "change_engine.i18n.hijri_fields.sync_companions"
# Literal Umm al-Qura pairs, also pinned by the unit suite (test_literal_pairs_and_round_trips...).
CMP005_TRANSACTION_DATE, CMP005_TRANSACTION_HIJRI = "2024-09-18", "1446-03-15"
CMP005_VALID_TILL, CMP005_VALID_TILL_HIJRI = "2024-09-19", "1446-03-16"
CMP005_FIELDS = ("custom_transaction_date_hijri", "custom_valid_till_hijri")
_CMP005_EXPECTED = {CMP005_FIELDS[0]: CMP005_TRANSACTION_HIJRI, CMP005_FIELDS[1]: CMP005_VALID_TILL_HIJRI}


def _cmp005_leaf(doctype: str) -> str:
    return frappe.get_all(doctype, filters={"is_group": 0}, pluck="name", order_by="name asc", limit=1)[0]


class TestCmp005HijriRealBench(_sec005_bench.RealBenchTestCase):
    """before_submit and before_update_after_submit keep Quotation companions derived on a live bench."""

    _created_fields: list = []

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        from erpnext.setup.setup_wizard.setup_wizard import setup_complete
        from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

        if not frappe.db.exists("Company", CMP005_COMPANY):  # fiscal year covers the synthetic 2024 dates
            setup_complete(frappe._dict({
                "country": "Saudi Arabia", "currency": "SAR", "fy_start_date": "2024-01-01",
                "fy_end_date": "2024-12-31", "company_name": CMP005_COMPANY, "company_abbr": CMP005_ABBR,
                "chart_of_accounts": "Standard", "domain": "Distribution", "full_name": "CMP005 Owner",
                "email": "owner.cmp005@example.invalid", "language": "English",
            }))
            frappe.set_user("Administrator")
        if not frappe.db.exists("Customer", CMP005_CUSTOMER):
            frappe.get_doc({"doctype": "Customer", "customer_name": CMP005_CUSTOMER, "customer_type": "Company",
                            "customer_group": _cmp005_leaf("Customer Group"), "territory": _cmp005_leaf("Territory")}
                           ).insert(ignore_permissions=True)
        if not frappe.db.exists("Item", CMP005_ITEM):
            frappe.get_doc({"doctype": "Item", "item_code": CMP005_ITEM, "item_name": CMP005_ITEM,
                            "item_group": _cmp005_leaf("Item Group"), "stock_uom": "Nos",
                            "is_stock_item": 0}).insert(ignore_permissions=True)
        # Install the reviewed companion definitions on this throwaway site only.
        cls._created_fields = [f"Quotation-{d['fieldname']}" for d in companion_fields("Quotation")
                               if not frappe.db.exists("Custom Field", f"Quotation-{d['fieldname']}")]
        create_custom_fields({"Quotation": companion_fields("Quotation")}, update=True)
        frappe.clear_cache(doctype="Quotation")
        frappe.db.commit()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None:
                frappe.set_user("Administrator")
                for name in cls._created_fields:
                    frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)
                frappe.clear_cache(doctype="Quotation")
                frappe.db.commit()
        finally:
            super().tearDownClass()

    def _stored(self, name: str) -> dict:
        return frappe.db.get_value("Quotation", name, list(CMP005_FIELDS), as_dict=True)

    def test_01_hook_is_registered_on_the_live_bench(self) -> None:
        handlers = frappe.get_hooks("doc_events")["*"]["before_update_after_submit"]
        self.assertIn(CMP005_HOOK, handlers)
        # Runtime policy enforcement keeps running first on the live hook table too.
        self.assertLess(handlers.index("change_engine.api.endpoints.enforce_runtime_policies_on_update_after_submit"),
                        handlers.index(CMP005_HOOK))
        meta = frappe.get_meta("Quotation")
        for field in CMP005_FIELDS:
            self.assertTrue(meta.has_field(field), field)
            self.assertEqual(int(meta.get_field(field).allow_on_submit), 1, field)

    def test_02_update_after_submit_recomputes_tampered_companions(self) -> None:
        doc = frappe.get_doc({
            "doctype": "Quotation", "quotation_to": "Customer", "party_name": CMP005_CUSTOMER,
            "company": CMP005_COMPANY, "order_type": "Sales", "transaction_date": CMP005_TRANSACTION_DATE,
            "valid_till": CMP005_VALID_TILL, "currency": "SAR", "conversion_rate": 1, "plc_conversion_rate": 1,
            "items": [{"item_code": CMP005_ITEM, "qty": 1, "rate": 10}],
        })
        doc.insert(ignore_permissions=True)
        name = doc.name
        try:
            doc.submit()
            frappe.db.commit()
            self.assertEqual(self._stored(name), _CMP005_EXPECTED)

            # A caller edits the allow_on_submit companions of the submitted document directly.
            submitted = frappe.get_doc("Quotation", name)
            self.assertEqual(submitted.docstatus, 1)
            submitted.set(CMP005_FIELDS[0], "1400-01-01")
            submitted.set(CMP005_FIELDS[1], "")
            submitted.save(ignore_permissions=True)
            self.assertEqual(submitted._action, "update_after_submit")
            frappe.db.commit()

            self.assertEqual({field: submitted.get(field) for field in CMP005_FIELDS}, _CMP005_EXPECTED)
            self.assertEqual(self._stored(name), _CMP005_EXPECTED)
            # Gregorian sources stay authoritative and untouched.
            stored_dates = frappe.db.get_value("Quotation", name, ["transaction_date", "valid_till"], as_dict=True)
            self.assertEqual((str(stored_dates.transaction_date), str(stored_dates.valid_till)),
                             (CMP005_TRANSACTION_DATE, CMP005_VALID_TILL))
        finally:
            frappe.set_user("Administrator")
            if frappe.db.exists("Quotation", name):
                if frappe.db.get_value("Quotation", name, "docstatus") == 1:
                    frappe.get_doc("Quotation", name).cancel()
                frappe.delete_doc("Quotation", name, ignore_permissions=True, force=True)
            frappe.db.commit()


if __name__ == "__main__":
    unittest.main()
