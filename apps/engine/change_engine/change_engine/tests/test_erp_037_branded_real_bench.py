"""ERP-037: smoke render of the branded tax invoice, quotation and purchase order on a real site.

Runs inside the pinned bench through the CE-SEC-005 live connection (RealBenchTestCase): with
``CE_SEC_005_REAL_BENCH=1`` a missing Frappe runtime or site fails closed; offline it skips
cleanly. It checks what the unit suites cannot: the renderers load their tokens, the compliance
engine and the Hijri library inside the bench, real engine invoices (posted totals, a document
discount spread over three lines with a one-cent carry) print through the ERP-007 adapter with
the locked layout intact and no engine name in the output, and with ``CHANGE_ENGINE_ENV`` removed
for the call (unset counts as production) the renderers refuse documents with unreviewed Arabic
on a live bench. That proves the production refusal, not the bench's own configuration: the test
removes the variable itself.

The quotation and purchase order are rendered from the ERP-016 synthetic payloads: no adapter
from engine quotations or purchase orders exists yet. All data is synthetic and the CI site is
throwaway.

ERP-030 (tests 06 to 09) measures the engine's split of a document discount against the print's own
line check: real discounted invoices under Commercial Rounding (ADR-0033), each line read back as
decimal text beside the exact share. It reproduces, and does not fix, the 0.01 the check refuses.

The invoices and the two addresses created here are cancelled and deleted; the two
companies, two customers, the two items, the VAT account and the fiscal year stay on the site, so
on a reused local bench they remain after the run.
"""
from __future__ import annotations

import contextlib
import os
import unittest
from decimal import ROUND_HALF_UP, Decimal

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

from change_engine.compliance import ZatcaValidationError
from change_engine.print_formats import (
    ENTITLEMENT_REMOVE_POWERED_BY,
    UnreviewedArabicLabelError,
    render_branded_purchase_order_html,
    render_branded_quote_html,
    render_branded_tax_invoice_html,
    sales_invoice_to_zatca_dict,
    verify_locked_layout,
)
from change_engine.print_formats.bilingual_tax_invoice import render_tax_invoice_html
from change_engine.print_formats.branded_documents import UaeTaxInvoiceModeUnavailable
from change_engine.print_formats.document_reconciliation import check_amounts, snapshot_document

# Import modules, not classes: a TestCase class bound by name here would be collected again.
from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench
from change_engine.tests import test_erp_016_branded_templates as _erp016

KSA = {"company": "ERP037 Smoke Trading KSA", "abbr": "E37K", "country": "Saudi Arabia",
       "currency": "SAR", "tax_id": "300000000000003"}
UAE = {"company": "ERP037 Smoke Trading UAE", "abbr": "E37U", "country": "United Arab Emirates",
       "currency": "AED"}
ITEM = "E037-SVC"
WEIGHED_ITEM = "E037-KG"  # sold in Kg: the engine refuses a fraction of a whole-number unit
B2C_CUSTOMER = "ERP037 Walk-in Customer"
B2B_CUSTOMER = "ERP037 Business Customer"
POSTING_DATE, POSTING_TIME = "2026-11-17", "10:00:00"
# Tenant provisioning sets the site time zone per country (scripts/provision_tenant_site.py); the
# CI bench site has none, and the ZATCA print refuses an invoice without one.
KSA_TIME_ZONE = "Asia/Riyadh"
# The ERP-016 engine-marker list (test_zero_engine_markers_in_output): none may print (ADR-0016).
ENGINE_MARKERS = ("frappe", "erpnext", "doctype", "tabsales", "/api/method", "frappe-", "bench",
                  "csrf_token")
REVIEWED_ONLY = {"branding": {"show_powered_by": False},
                 "entitlements": {ENTITLEMENT_REMOVE_POWERED_BY: True}}

CENT = Decimal("0.01")
# ERP-030 cases: name, lines as (qty, rate), apply_discount_on, discount field, value.
# In the first two a share falls exactly on half a cent: 1.00 over 1.00 + 3.00 + 196.00 is
# 0.005, 0.015 and 0.98. The engine pinned before v15.129.2 rounded the share and the line net
# apart, so the two together came to 0.01 more than the line and the print refused the invoice.
DISCOUNT_CASES = (
    ("tied shares", ((1, "1.00"), (1, "3.00"), (1, "196.00")), "Net Total", "discount_amount", 1),
    ("tied halves", ((1, "10.00"), (1, "10.00")), "Net Total", "discount_amount", 0.01),
    ("one line", ((2, "49.99"),), "Net Total", "additional_discount_percentage", 7.5),
    ("carry", ((1, "33.33"),) * 3, "Net Total", "additional_discount_percentage", 10),
    ("seven lines", tuple((n, "14.29") for n in range(1, 8)), "Net Total", "discount_amount", 33.33),
    ("fraction of a unit", ((0.5, "33.33"), (2.25, "7.10")), "Net Total", "discount_amount", 1.07),
    ("grand total, one line", ((2, "100.00"),), "Grand Total", "discount_amount", 10),
    ("grand total, percent", ((3, "19.99"), (7, "4.45"), (1, "250.00")), "Grand Total",
     "additional_discount_percentage", 12.5),
)


@contextlib.contextmanager
def _commercial_rounding():
    """The rounding every tenant site is provisioned with (ADR-0033); the CI site has the engine's
    own default, which is put back afterwards."""
    before = frappe.db.get_single_value("System Settings", "rounding_method")
    frappe.db.set_single_value("System Settings", "rounding_method", "Commercial Rounding")
    frappe.clear_cache()
    try:
        yield
    finally:
        frappe.db.set_single_value("System Settings", "rounding_method", before)
        frappe.db.commit()
        frappe.clear_cache()


@contextlib.contextmanager
def _as_env(value: str | None):
    """Run one render with ``CHANGE_ENGINE_ENV`` set to ``value`` (None removes it), then restore
    the bench's own value: nothing leaks into later classes in the same process."""
    before = os.environ.get("CHANGE_ENGINE_ENV")
    if value is None:
        os.environ.pop("CHANGE_ENGINE_ENV", None)
    else:
        os.environ["CHANGE_ENGINE_ENV"] = value
    try:
        yield
    finally:
        if before is None:
            os.environ.pop("CHANGE_ENGINE_ENV", None)
        else:
            os.environ["CHANGE_ENGINE_ENV"] = before


@contextlib.contextmanager
def _before_the_discount_rule(needed: bool):
    """ERP-030 part 2 (ADR-0135): a provisioned site refuses a new discount on the total including VAT. An invoice that
    carries one was posted before the rule, so the rule is off while such an invoice is made, and back on after."""
    switch = ("update `tabChange Engine Policy` set active=%s where site_id=%s "
              "and policy_id='DISCOUNT_BEFORE_VAT_SALES_INVOICE'")
    try:
        if needed:
            frappe.db.sql(switch, (0, frappe.local.site))
        yield
    finally:
        if needed:
            frappe.db.sql(switch, (1, frappe.local.site))
            frappe.db.commit()


def _leaf(doctype: str) -> str:
    return frappe.get_all(doctype, filters={"is_group": 0}, pluck="name", order_by="name asc", limit=1)[0]


def _account(company: str, root_type: str, name: str) -> str:
    rows = frappe.get_all("Account", filters={"company": company, "is_group": 0, "root_type": root_type,
                                              "account_name": name}, pluck="name", limit=1)
    if not rows:
        raise AssertionError(f"{company} has no {root_type} account '{name}'")
    return rows[0]


def _stored(doctype: str, name: str, *fields: str) -> dict[str, Decimal]:
    """Engine amounts read as decimal strings, never through a float."""
    columns = ", ".join(f"cast(`{field}` as char) as `{field}`" for field in fields)
    row = frappe.db.sql(f"select {columns} from `tab{doctype}` where name=%s", (name,), as_dict=True)[0]
    return {field: Decimal(row[field]) for field in fields}


def _ensure_fiscal_year(date: str) -> None:
    if frappe.db.sql("select name from `tabFiscal Year` where %s between year_start_date and year_end_date "
                     "and disabled=0", (date,)):
        return
    frappe.get_doc({"doctype": "Fiscal Year", "year": f"ERP037 {date[:4]}", "year_start_date": f"{date[:4]}-01-01",
                    "year_end_date": f"{date[:4]}-12-31"}).insert(ignore_permissions=True)


def _ensure_company(co: dict) -> None:
    if frappe.db.exists("Company", co["company"]):
        return
    if not frappe.db.count("Company"):  # a fresh site: the setup wizard also installs the fixtures
        from erpnext.setup.setup_wizard.setup_wizard import setup_complete

        setup_complete(frappe._dict({
            "country": co["country"], "currency": co["currency"], "fy_start_date": f"{POSTING_DATE[:4]}-01-01",
            "fy_end_date": f"{POSTING_DATE[:4]}-12-31", "company_name": co["company"],
            "company_abbr": co["abbr"], "chart_of_accounts": "Standard", "domain": "Distribution",
            "full_name": "ERP037 Owner", "email": "owner.erp037@example.invalid", "language": "English",
        }))
        frappe.set_user("Administrator")
    else:  # setup already ran (in CI, CMP-005 ran it first on this site)
        frappe.get_doc({"doctype": "Company", "company_name": co["company"], "abbr": co["abbr"],
                        "country": co["country"], "default_currency": co["currency"],
                        "chart_of_accounts": "Standard"}).insert(ignore_permissions=True)
    if co.get("tax_id"):
        frappe.db.set_value("Company", co["company"], "tax_id", co["tax_id"])
    frappe.db.set_value("Company", co["company"], {
        "default_receivable_account": _account(co["company"], "Asset", "Debtors"),
        "default_income_account": _account(co["company"], "Income", "Sales"),
        "round_off_account": _account(co["company"], "Expense", "Round Off"),
        "round_off_cost_center": frappe.db.get_value("Company", co["company"], "cost_center"),
    })


def _address(title: str, link_doctype: str, link_name: str, **extra) -> str:
    doc = frappe.get_doc({
        "doctype": "Address", "address_title": title, "address_type": "Billing",
        "address_line1": "King Fahd Road", "city": "Riyadh", "pincode": "12345", "country": "Saudi Arabia",
        "links": [{"link_doctype": link_doctype, "link_name": link_name}], **extra,
    }).insert(ignore_permissions=True)
    return doc.name


class TestErp037BrandedRealBench(_sec005_bench.RealBenchTestCase):
    """The branded documents render on the live bench with the locked layout intact."""

    _created: list = []
    _time_zone_before: str | None = None
    _vat_account: str = ""
    _ksa_address: str = ""
    _b2b_address: str = ""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls._created = []
        cls._time_zone_before = frappe.db.get_single_value("System Settings", "time_zone")
        if not cls._time_zone_before:
            frappe.db.set_single_value("System Settings", "time_zone", KSA_TIME_ZONE)
        for co in (KSA, UAE):
            _ensure_company(co)
        _ensure_fiscal_year(POSTING_DATE)  # after the companies: the setup wizard makes its own
        for code, item_name, uom in ((ITEM, "ERP037 Service", "Nos"), (WEIGHED_ITEM, "ERP037 Weighed", "Kg")):
            if not frappe.db.exists("Item", code):
                frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": item_name,
                                "item_group": _leaf("Item Group"), "stock_uom": uom,
                                "is_stock_item": 0}).insert(ignore_permissions=True)
        for name, tax_id in ((B2C_CUSTOMER, None), (B2B_CUSTOMER, "310122393500003")):
            if not frappe.db.exists("Customer", name):
                frappe.get_doc({"doctype": "Customer", "customer_name": name, "customer_type": "Company",
                                "customer_group": _leaf("Customer Group"), "territory": _leaf("Territory"),
                                **({"tax_id": tax_id} if tax_id else {})}).insert(ignore_permissions=True)
        parent = frappe.db.get_value("Account", {"company": KSA["company"], "account_name": "Duties and Taxes"},
                                     "name")
        cls._vat_account = frappe.db.get_value("Account", {"company": KSA["company"], "account_name": "VAT 15%"},
                                               "name") or frappe.get_doc({
            "doctype": "Account", "account_name": "VAT 15%", "company": KSA["company"],
            "parent_account": parent, "account_type": "Tax", "tax_rate": 15}).insert(ignore_permissions=True).name
        cls._ksa_address = _address("ERP037 Seller", "Company", KSA["company"], is_your_company_address=1)
        cls._b2b_address = _address("ERP037 Buyer", "Customer", B2B_CUSTOMER)
        cls._created += [("Address", cls._ksa_address), ("Address", cls._b2b_address)]
        frappe.db.commit()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            if frappe is not None:
                frappe.set_user("Administrator")
                for doctype, name in reversed(cls._created):
                    if not frappe.db.exists(doctype, name):
                        continue
                    if frappe.db.get_value(doctype, name, "docstatus") == 1:
                        frappe.get_doc(doctype, name).cancel()
                    frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)
                if not cls._time_zone_before:
                    frappe.db.set_single_value("System Settings", "time_zone", "")
                frappe.db.commit()
        finally:
            super().tearDownClass()

    def _ksa_invoice(self, *, customer: str, customer_address: str | None,
                     lines=((1, 33.33),) * 3, apply_on: str = "Net Total",
                     field: str = "additional_discount_percentage", value: float = 10):
        """By default three 33.33 lines and a 10% Net Total discount of 10.00: 3.333 a line, so one
        line takes a one-cent carry (the engine's running rounding decides which)."""
        doc = frappe.get_doc({
            "doctype": "Sales Invoice", "company": KSA["company"], "customer": customer,
            "currency": KSA["currency"], "posting_date": POSTING_DATE, "set_posting_time": 1,
            "posting_time": POSTING_TIME, "due_date": POSTING_DATE, "ignore_pricing_rule": 1, "update_stock": 0,
            "company_address": self._ksa_address,
            **({"customer_address": customer_address} if customer_address else {}),
            "items": [{"item_code": WEIGHED_ITEM if qty % 1 else ITEM, "qty": qty, "rate": float(rate)}
                      for qty, rate in lines],
            "apply_discount_on": apply_on, field: value,
            "taxes": [{"charge_type": "On Net Total", "account_head": self._vat_account, "rate": 15,
                       "description": "VAT 15%"}],
        })
        with _before_the_discount_rule(doc.apply_discount_on == "Grand Total"):
            doc.insert(ignore_permissions=True)
            self._created.append(("Sales Invoice", doc.name))
            doc.submit()
            frappe.db.commit()
        return frappe.get_doc("Sales Invoice", doc.name)

    def _assert_clean(self, doc: str, kind: str) -> None:
        self.assertEqual(verify_locked_layout(doc, kind), [])
        body = doc.replace("<!DOCTYPE html>", "", 1).lower()
        for marker in ENGINE_MARKERS:
            self.assertNotIn(marker, body, marker)

    def test_01_renderers_load_their_sources_inside_the_bench(self) -> None:
        from change_engine.compliance import generate_phase1_invoice
        from change_engine.i18n.hijri import to_hijri
        from change_engine.print_formats import document_tokens

        self.assertNotIn(document_tokens.ENV_TOKENS_PATH, os.environ)
        # The bench mounts the app without docs/: the packaged token snapshot is what prints.
        self.assertEqual(document_tokens._token_source(), document_tokens.SNAPSHOT_PATH)
        self.assertTrue(document_tokens.document_tokens().font_stack)
        self.assertTrue(callable(generate_phase1_invoice))
        self.assertEqual(to_hijri(POSTING_DATE), "1448-06-07")  # the pinned Umm al-Qura table

    def test_02_production_refuses_unreviewed_arabic_on_a_live_bench(self) -> None:
        # The variable is removed for each call, and unset counts as production (ERP-027): every
        # quotation and purchase order, and an invoice with the Powered-by line or the Hijri row,
        # is refused until the native review (ADR-0033). This does not read the bench's own setting.
        refused = {
            "quote": lambda: render_branded_quote_html(_erp016._quote_data()),
            "purchase order": lambda: render_branded_purchase_order_html(_erp016._po_data()),
            "invoice with powered-by": lambda: render_branded_tax_invoice_html(
                _erp016._tax_invoice_data(), mode="zatca_sa"),
            "invoice with hijri": lambda: render_branded_tax_invoice_html(
                _erp016._tax_invoice_data(), mode="zatca_sa",
                compliance_profile={"hijriDisplay": {"enabled": True}}, **REVIEWED_ONLY),
        }
        for name, render in refused.items():
            with self.subTest(name), _as_env(None), self.assertRaises(UnreviewedArabicLabelError):
                render()
        with _as_env(None):
            doc = render_branded_tax_invoice_html(_erp016._tax_invoice_data(), mode="zatca_sa", **REVIEWED_ONLY)
        self._assert_clean(doc, "tax_invoice_zatca_sa_standard")

    def test_03_quote_purchase_order_and_neutral_invoice_render(self) -> None:
        brand = {"branding": _erp016.TENANT_BRANDING}
        documents = {
            "quote": lambda: render_branded_quote_html(_erp016._quote_data(), **brand),
            "purchase_order": lambda: render_branded_purchase_order_html(_erp016._po_data(), **brand),
            "tax_invoice_neutral": lambda: render_branded_tax_invoice_html(
                _erp016._neutral_invoice_data(), mode="neutral", **brand),
        }
        for kind, render in documents.items():
            with self.subTest(kind), _as_env("test"):
                doc = render()
            self._assert_clean(doc, kind)
            self.assertIn("Al Nakhla Trading", doc)

    def test_04_real_invoices_print_the_engine_totals_through_the_adapter(self) -> None:
        cases = (("simplified", B2C_CUSTOMER, None, "tax_invoice_zatca_sa_simplified"),
                 ("standard", B2B_CUSTOMER, self._b2b_address, "tax_invoice_zatca_sa_standard"))
        for invoice_type, customer, address, kind in cases:
            with self.subTest(invoice_type):
                invoice = self._ksa_invoice(customer=customer, customer_address=address)
                payload, mode = sales_invoice_to_zatca_dict(invoice, frappe_module=frappe)
                self.assertEqual((mode, payload["invoice_type"]), ("zatca_sa", invoice_type))
                self.assertEqual(payload["seller"]["country_code"], "SA")
                self.assertTrue(payload["timezone"])
                with _as_env("test"):
                    try:
                        doc = render_branded_tax_invoice_html(payload, mode="zatca_sa",
                                                              branding=_erp016.TENANT_BRANDING)
                    except ZatcaValidationError as exc:  # name the refused fields in the failure
                        self.fail(f"the ZATCA print refused the engine invoice: {exc.errors}")
                self._assert_clean(doc, kind)
                stored = _stored("Sales Invoice", invoice.name, "net_total", "total_taxes_and_charges",
                                 "grand_total", "discount_amount")
                lines = [Decimal(row[0]) for row in frappe.db.sql(
                    "select cast(net_amount as char) from `tabSales Invoice Item` where parent=%s order by idx",
                    (invoice.name,))]
                # The engine's own figures, with the one-cent carry on one line.
                self.assertEqual(sorted(lines), [Decimal("29.99"), Decimal("30.00"), Decimal("30.00")])
                self.assertEqual(stored["discount_amount"], Decimal("10.00"))
                self.assertEqual(sum(lines), stored["net_total"])
                printed = _erp016._printed_totals(doc)
                self.assertEqual(printed["Total Taxable Amount"], stored["net_total"])
                self.assertEqual(printed["Total VAT"], stored["total_taxes_and_charges"])
                self.assertEqual(printed["Grand Total"], stored["grand_total"])
                self.assertEqual([line["amount"] for line in _erp016._printed_lines(doc)], lines)
                _erp016._assert_printed_numbers_add_up(self, doc, taxable=f"{stored['net_total']:.2f}",
                                                       discount_row=None)

    def test_05_a_uae_company_without_an_address_is_never_a_neutral_tax_invoice(self) -> None:
        # ERP-016 re-review Low: the adapter now sends the country of the engine's Company record.
        # The invoice fields are a plain mapping (a USD invoice of a UAE company needs a USD
        # receivable account); the adapter reads the Company and the time zone from the live site.
        self.assertFalse(frappe.get_all("Dynamic Link", filters={
            "link_doctype": "Company", "link_name": UAE["company"], "parenttype": "Address"}))
        invoice = {
            "name": "ERP037-UAE-USD-0001", "company": UAE["company"], "customer": B2C_CUSTOMER,
            "customer_name": B2C_CUSTOMER, "posting_date": POSTING_DATE, "posting_time": POSTING_TIME,
            "currency": "USD", "is_return": 0, "is_debit_note": 0, "net_total": Decimal("150.00"),
            "total_taxes_and_charges": Decimal("0.00"), "grand_total": Decimal("150.00"), "taxes": [],
            "items": [{"item_code": ITEM, "item_name": "ERP037 Service", "qty": 10, "rate": Decimal("15.00"),
                       "net_amount": Decimal("150.00")}],
        }
        payload, mode = sales_invoice_to_zatca_dict(invoice, frappe_module=frappe)
        self.assertEqual((mode, payload["seller"].get("country_code")), ("neutral", "AE"))
        self.assertNotIn("address", payload["seller"])
        with _as_env("test"), self.assertRaises(UaeTaxInvoiceModeUnavailable):
            render_branded_tax_invoice_html(payload, mode="neutral")

    def _line_evidence(self, name: str) -> list[dict[str, Decimal]]:
        """Each stored line, read as decimal text: what the engine split and what the check expects.

        ``gap`` is (line net + share) less quantity x rate rounded half away from zero, the exact
        comparison the print makes; ``carry`` is the stored share less the exact share, rounded.
        """
        rows = frappe.db.sql(
            "select cast(qty as char), cast(rate as char), cast(amount as char), cast(net_amount as char), "
            "cast(distributed_discount_amount as char) from `tabSales Invoice Item` where parent=%s order by idx",
            (name,))
        numbers = [[Decimal(value) for value in row] for row in rows]
        before = sum(row[2] for row in numbers)
        spread = before - sum(row[3] for row in numbers)
        return [{"qty": qty, "rate": rate, "amount": amount, "net": net, "share": share,
                 "gap": net + share - (qty * rate).quantize(CENT, ROUND_HALF_UP),
                 "carry": share - (spread * amount / before).quantize(CENT, ROUND_HALF_UP)}
                for qty, rate, amount, net, share in numbers]

    def _check(self, invoice) -> tuple[dict, list[str]]:
        payload, mode = sales_invoice_to_zatca_dict(invoice, frappe_module=frappe)
        self.assertEqual(mode, "zatca_sa")
        errors: list[str] = []
        check_amounts(snapshot_document(payload), errors, tax_invoice=True)
        return payload, errors

    def test_06_the_engines_discount_split_passes_the_line_check(self) -> None:
        with _commercial_rounding():
            for name, lines, apply_on, field, value in DISCOUNT_CASES:
                with self.subTest(name):
                    invoice = self._ksa_invoice(customer=B2C_CUSTOMER, customer_address=None, lines=lines,
                                                apply_on=apply_on, field=field, value=value)
                    evidence = self._line_evidence(invoice.name)
                    print(f"ERP-030 {name}: " + "; ".join(
                        f"net {row['net']:.2f} share {row['share']:.2f} gap {row['gap']:+.2f} "
                        f"carry {row['carry']:+.2f}" for row in evidence))
                    self.assertGreater(sum(row["share"] for row in evidence), 0)
                    self.assertEqual([row["gap"] for row in evidence], [Decimal(0)] * len(lines))
                    payload, errors = self._check(invoice)
                    self.assertEqual(errors, [])
                    with _as_env("test"):  # refused elsewhere until the discount's Arabic is reviewed
                        self.assertIn("<html", render_tax_invoice_html(payload, mode="zatca_sa"))

    def test_07_the_split_an_older_engine_stored_is_still_refused(self) -> None:
        # Measured on engine v15.124.5 for the same invoice: the same line nets, but a share of 0.02 on
        # the first two lines, each one cent more than the line gave up.
        _, lines, apply_on, field, value = DISCOUNT_CASES[0]
        with _commercial_rounding():
            payload, errors = self._check(self._ksa_invoice(
                customer=B2C_CUSTOMER, customer_address=None, lines=lines, apply_on=apply_on, field=field,
                value=value))
        self.assertEqual(errors, [])
        self.assertEqual([line["line_net_amount"] for line in payload["lines"]], ["0.99", "2.99", "195.02"])
        for line in payload["lines"][:2]:
            line["distributed_discount_amount"] = "0.02"
        errors = []
        check_amounts(snapshot_document(payload), errors, tax_invoice=True)
        self.assertEqual([error.split(" != ")[0] for error in errors],
                         ["Line 1: line_net_amount 0.99", "Line 2: line_net_amount 2.99"])

    def test_08_reproduces_the_engines_low_half_cent_that_the_print_refuses(self) -> None:
        # ERP-030, NOT FIXED: 1.5 x 0.29 is exactly 0.435, half a cent. Commercial rounding gives
        # 0.44; the engine multiplies in binary floating point, lands just below the half and stores
        # 0.43. The discount split itself is right (net + share = the engine's own line amount).
        # When the approved fix lands, this test changes with it.
        with _commercial_rounding():
            invoice = self._ksa_invoice(customer=B2C_CUSTOMER, customer_address=None,
                                        lines=((1.5, "0.29"), (1, "100.00")), field="discount_amount", value=10)
            low, other = self._line_evidence(invoice.name)
            self.assertEqual(low["amount"], Decimal("0.43"))
            self.assertEqual(low["net"] + low["share"], low["amount"])
            self.assertEqual((low["gap"], other["gap"]), (-CENT, Decimal(0)))
            payload, errors = self._check(invoice)
            self.assertEqual(len(errors), 1, errors)
            self.assertTrue(errors[0].startswith("Line 1: line_net_amount "), errors)
            with _as_env("test"), self.assertRaisesRegex(ValueError, "Line 1: line_net_amount"):
                render_tax_invoice_html(payload, mode="zatca_sa")

    def test_09_reproduces_the_grand_total_discount_whose_parts_miss_the_total_by_one_cent(self) -> None:
        # ERP-030, NOT FIXED: 99.99 + 15% VAT = 114.99, less 10.00 = 104.99. The engine keeps that
        # grand total, but the net (91.29) and the VAT worked out again from it (13.69) make 104.98.
        # Every line passes its own check; the totals check refuses the invoice.
        # When the approved fix lands, this test changes with it.
        with _commercial_rounding():
            invoice = self._ksa_invoice(customer=B2C_CUSTOMER, customer_address=None, apply_on="Grand Total",
                                        field="discount_amount", value=10)
            stored = _stored("Sales Invoice", invoice.name, "net_total", "total_taxes_and_charges", "grand_total")
            self.assertEqual([row["gap"] for row in self._line_evidence(invoice.name)], [Decimal(0)] * 3)
            self.assertEqual(stored, {"net_total": Decimal("91.29"), "total_taxes_and_charges": Decimal("13.69"),
                                      "grand_total": Decimal("104.99")})
            payload, errors = self._check(invoice)
            self.assertEqual(errors, [])  # left to the ZATCA validation, which runs next and refuses
            with _as_env("test"), self.assertRaises(ZatcaValidationError) as refused:
                render_tax_invoice_html(payload, mode="zatca_sa")
        self.assertEqual(refused.exception.errors,
                         ["Engine totals disagree: taxable 91.29 + VAT 13.69 != grand total 104.99"])


if __name__ == "__main__":
    unittest.main()
