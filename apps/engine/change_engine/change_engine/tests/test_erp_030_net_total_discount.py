"""ERP-030 (ADR-0135): on a tenant site a new document discount comes off the amount before VAT only.

Two classes. The offline one (tests.yml) provisions the simulated engine and reads what is stored, and sends the
engine's refusal through the gateway mapping. The live one (real-bench.yml) proves on real documents what is refused
and, as important, what is not: credit notes, and every older document that carries the engine's former default.
Live documents are made inside one transaction that is rolled back; only the provisioning and the migration case commit,
and a cleanup puts the rule back on the site, also when they fail midway. Synthetic data only.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

from change_engine import hooks
from change_engine.adapter import frappe_backend as backend_module
from change_engine.adapter.frappe_backend import (
    SALES_DISCOUNT_RULES,
    FrappeBackendError,
    FrappeRuntimeBackend,
    FrappeSiteResolver,
)
from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
from change_engine.adapter.storage import SiteRecord
from change_engine.guarded_apply.policy_enforcer import RuntimePolicyViolation, evaluate_condition_expr
from change_engine.guarded_apply.policy_expression import validate_condition
from change_engine.patches import erp_030_net_total_discount as patch_module

# Import modules, not classes: a TestCase class bound by name here would be collected again.
from change_engine.tests import test_ce_sec_005_real_bench as _sec005_bench
from change_engine.tests import test_erp_037_branded_real_bench as _erp037

FIELD, NET, GRAND = "apply_discount_on", "Net Total", "Grand Total"
# The engine trims the value only after the rule has run, and takes every value but exactly "Net Total" as "including VAT".
PADDED = ("Grand Total ", " Grand Total", "Grand Total\n", "Net Total ")
UNKNOWN = ("grand total", "net total", "Gross")
RULE_IDS = {doctype: f"DISCOUNT_BEFORE_VAT_{doctype.upper().replace(' ', '_')}" for doctype in SALES_DISCOUNT_RULES}
COPY = json.loads(backend_module._DISCOUNT_COPY_PATH.read_text(encoding="utf-8"))["strings"]["refusal"]
ENGINE_WORDS = ("frappe", "erpnext", "doctype", FIELD, "grand total", "net total")
# What the engine answers a refused save with; the live class checks both values on the bench.
HTTP_STATUS, EXC_TYPE = 417, "RuntimePolicyViolation"
PATCH = "change_engine.patches.erp_030_net_total_discount"
PATCH_FAILED = "ERP-030: the rule 'sales discounts before VAT only' could not be set on "
NEW_FIELD = {"fieldname": "custom_erp030_probe", "label": "Probe", "fieldtype": "Data"}
# What the adapter writes for a new site: the config of a fresh SiteRecord, so this copy never drifts from the writer's
# (#1047 review High 1: a config without its eight sections is a damaged copy, and a second run is then refused).
SITE_STATE = {
    "state": "ready", "site_class": "sandbox", "engine_target": {"adapter": "change_engine", "versionSet": "set-example"},
    "blueprint_id": "bp_erp030", "country_pack": "sa", "applied": None, "applied_ids": [], "history": [],
    "sync_version": 0, "config": SiteRecord("t_erp030", {
        "siteClass": "sandbox", "engineTarget": {"adapter": "change_engine", "versionSet": "set-example"},
        "blueprintId": "bp_erp030", "countryPack": "sa"}).config, "retained": {},
}


@unittest.skipIf(frappe is not None, "offline class: it uses the simulated engine, never a live one")
class TestSalesDiscountRuleOffline(unittest.TestCase):
    def setUp(self) -> None:
        env = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})  # ERP-027: the simulator needs dev or test
        env.start()
        self.addCleanup(env.stop)
        self.sim = SimulatedFrappeRuntime()
        self.backend = FrappeRuntimeBackend(frappe_factory=lambda: self.sim, auto_create_sites=True,
                                            offline_ddl_simulator=True)

    def _provision(self):
        self.backend.provision_tenant_site("t_erp030", {"countryPack": "sa"}, SITE_STATE)
        return self.sim.sites["t-erp030.localhost"]

    def _rules(self, site) -> dict:
        return {row["policy_id"]: row for row in site.rows["tabChange Engine Policy"].values()}

    def test_provisioning_sets_the_default_and_stores_one_active_rule_per_sales_document(self) -> None:
        site = self._provision()
        self.assertEqual(set(SALES_DISCOUNT_RULES), {"Quotation", "Sales Order", "Delivery Note", "Sales Invoice"})
        self.assertEqual(set(self._rules(site)), set(RULE_IDS.values()))
        for doctype, condition in SALES_DISCOUNT_RULES.items():
            with self.subTest(doctype):
                setters = {r["property"]: r["value"] for r in site.rows["tabProperty Setter"].values()
                           if r["doc_type"] == doctype}
                self.assertEqual(setters, {"default": NET}, "the old option stays: existing documents carry it")
                rule = self._rules(site)[RULE_IDS[doctype]]
                self.assertEqual((rule["doctype"], rule["condition_expr"], rule["stage"], rule["active"],
                                  rule["required_role"], rule["site_id"]),
                                 (doctype, condition, "validate", 1, None, "t-erp030.localhost"))
                validate_condition(condition)

    def test_a_second_run_writes_nothing_and_a_switched_off_rule_comes_back(self) -> None:
        site = self._provision()
        before = json.dumps([site.rows["tabChange Engine Policy"], site.rows["tabChange Engine Policy Audit"],
                             site.rows["tabProperty Setter"]], default=str, sort_keys=True)
        self._provision()
        after = json.dumps([site.rows["tabChange Engine Policy"], site.rows["tabChange Engine Policy Audit"],
                            site.rows["tabProperty Setter"]], default=str, sort_keys=True)
        # Item.valuation_rate is written again by the older block with the same value, so nothing differs.
        self.assertEqual(after, before)
        self._rules(site)[RULE_IDS["Sales Invoice"]]["active"] = 0
        self._provision()
        rule = self._rules(site)[RULE_IDS["Sales Invoice"]]
        self.assertEqual((rule["active"], rule["revision"]), (1, 2))

    def test_the_column_default_follows_the_field_default(self) -> None:
        """Otherwise the engine changes the column at the next added field, and the DDL gate refuses every new field on
        these types. The simulated gate does not compare existing columns; the live class runs the real one."""
        site = self._provision()
        for doctype in SALES_DISCOUNT_RULES:
            column = next(c for c in site.table_columns[f"tab{doctype}"] if c.name == FIELD)
            self.assertEqual(column.default, f"'{NET}'", doctype)

    def test_provisioning_stops_when_the_rule_cannot_be_set(self) -> None:
        sql = self.sim.db.sql

        def no_rule_store(query, *args, **kwargs):
            if "tabChange Engine Policy" in query:
                raise RuntimeError("store down")
            return sql(query, *args, **kwargs)

        self.sim.db.sql = no_rule_store
        with self.assertRaises(FrappeBackendError):
            self._provision()
        self.sim.db.sql = sql
        make_property_setter = self.sim.make_property_setter
        self.sim.make_property_setter = lambda args: None if args["property"] == "default" else make_property_setter(args)
        with self.assertRaises(FrappeBackendError):
            self._provision()

    def test_a_missing_document_table_stops_before_anything_is_written(self) -> None:
        site = self._provision()
        site.rows["tabChange Engine Policy"].clear()
        site.rows["tabProperty Setter"].clear()
        self.sim.init(site="t-erp030.localhost")
        site.table_columns.pop("tabDelivery Note")  # the third of the four: the first two must not be written either
        with mock.patch.object(self.sim.db, "sql_ddl") as ddl, self.assertRaises(FrappeBackendError) as ctx:
            backend_module.apply_sales_discount_rule(self.sim, "t-erp030.localhost")
        self.assertIn("Delivery Note", str(ctx.exception.__cause__))
        self.assertEqual((str(ctx.exception), ctx.exception.details), ("engine_unavailable", {}), "no engine detail")
        ddl.assert_not_called()
        self.assertEqual((site.rows["tabChange Engine Policy"], site.rows["tabProperty Setter"]), ({}, {}))

    def test_installing_and_migrating_both_set_the_rule_and_a_migration_cannot_skip_it(self) -> None:
        self.assertIn(f"{PATCH}.execute", hooks.after_install)
        self.assertIn("change_engine.patches.erp_009_create_event_outbox.execute", hooks.after_install)
        self.assertEqual(hooks.never_skip_patches, [PATCH, "change_engine.patches.cmp_046_uae_invoice_facts",
                                                   "change_engine.patches.cmp_046_uae_profit_margin",
                                                   "change_engine.patches.cmp_046_uae_party_facts",
                                                   "change_engine.patches.cmp_046_exact_totals"])  # ADR-0188
        lines = (backend_module.Path(hooks.__file__).parent / "patches.txt").read_text(encoding="utf-8").splitlines()
        self.assertGreater(lines.index(PATCH), lines.index("[post_model_sync]"))

    def test_the_patch_says_what_failed_where_and_why(self) -> None:
        engine = SimpleNamespace(local=SimpleNamespace(site="t-erp030.localhost"),
                                 db=SimpleNamespace(table_exists=lambda doctype: doctype != "Quotation"))
        with mock.patch.dict(sys.modules, {"frappe": engine}), self.assertRaises(RuntimeError) as ctx:
            patch_module.execute()
        self.assertIn(f"{PATCH_FAILED}t-erp030.localhost.", str(ctx.exception))
        self.assertIn("no table for Quotation", str(ctx.exception))
        # A second install says "already installed" and a migration skips the patch: the text must name what works.
        self.assertEqual(patch_module.PATCH, PATCH)
        self.assertIn(f"'bench --site t-erp030.localhost run-patch --force {PATCH}' and then "
                      "'bench --site t-erp030.localhost migrate'", str(ctx.exception))

    def test_the_condition_refuses_a_real_discount_on_any_basis_but_net_total(self) -> None:
        none_given = ({}, {"discount_amount": 0.0}, {"discount_amount": None, "additional_discount_percentage": None},
                      {"discount_amount": "", "additional_discount_percentage": ""})
        # A percentage counts by itself: with an unknown basis the engine works it out as 0 and still stores it.
        given = ({"discount_amount": 10.0}, {"discount_amount": -10.0},
                 {"discount_amount": 0.0, "additional_discount_percentage": 10.0})
        returns = ({"is_return": 1, "return_against": "OLD-1"}, {"is_return": 1, "return_against": ""},
                   {"is_return": 1}, {"is_return": 0, "return_against": "OLD-1"})
        for doctype, condition in SALES_DISCOUNT_RULES.items():
            for basis in (NET, GRAND, *PADDED, *UNKNOWN, "", None):
                for discount in (*none_given, *given):
                    doc = {FIELD: basis, **discount}
                    with self.subTest(doctype, doc=doc):
                        refused = discount in given and basis != NET
                        self.assertEqual(evaluate_condition_expr(condition, doc, []), refused)
                        for index, extra in enumerate(returns):
                            exempt = index == 0 and basis == GRAND and doctype in ("Delivery Note", "Sales Invoice")
                            self.assertEqual(evaluate_condition_expr(condition, {**doc, **extra}, []),
                                             refused and not exempt, extra)

    def test_the_refusal_text_is_ours_in_both_languages_and_waits_for_the_native_review(self) -> None:
        site = self._provision()
        for rule in self._rules(site).values():
            self.assertEqual(rule["error_message"], f"{COPY['en']}\n{COPY['ar']}")
        self.assertRegex(COPY["ar"], r"[\u0600-\u06ff]")
        self.assertIs(COPY["reviewed"], False)
        for word in ENGINE_WORDS:
            self.assertNotIn(word, f"{COPY['en']} {COPY['ar']}".lower())

    def test_the_gateway_answers_the_refusal_with_our_error_and_no_engine_text(self) -> None:
        from services.gateway.edge.errors import is_engine_error, map_engine_error

        body = json.dumps({"exc_type": EXC_TYPE, "exception": f"change_engine.guarded_apply.policy_enforcer.{EXC_TYPE}",
                           "_server_messages": json.dumps([f"[{RULE_IDS['Sales Invoice']}] {COPY['en']}"])}).encode()
        self.assertTrue(is_engine_error(HTTP_STATUS, body))
        result = map_engine_error(HTTP_STATUS, [], body, "aud_1")
        self.assertEqual(result.http_status, 400)
        self.assertEqual(json.loads(result.body), {
            "status": "error", "audit_id": "aud_1",
            "error": {"code": "invalid_arguments", "message_key": "errors.invalid_arguments", "retryable": True,
                      "details": {}}})


class TestSalesDiscountRuleRealBench(_sec005_bench.RealBenchTestCase):
    """The rule on real documents. `_old` documents are made first, as on a site that exists before the rule."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        _erp037._ensure_company(_erp037.KSA)
        _erp037._ensure_fiscal_year(frappe.utils.today())
        if not frappe.db.exists("Item", _erp037.ITEM):
            frappe.get_doc({"doctype": "Item", "item_code": _erp037.ITEM, "item_name": "ERP037 Service",
                            "item_group": _erp037._leaf("Item Group"), "stock_uom": "Nos",
                            "is_stock_item": 0}).insert(ignore_permissions=True)
        if not frappe.db.exists("Customer", _erp037.B2C_CUSTOMER):
            frappe.get_doc({"doctype": "Customer", "customer_name": _erp037.B2C_CUSTOMER, "customer_type": "Company",
                            "customer_group": _erp037._leaf("Customer Group"),
                            "territory": _erp037._leaf("Territory")}).insert(ignore_permissions=True)
        company = _erp037.KSA["company"]
        cls.vat = frappe.db.get_value("Account", {"company": company, "account_name": "VAT 15%"}, "name")
        if not cls.vat:
            parent = frappe.db.get_value("Account", {"company": company, "account_name": "Duties and Taxes"}, "name")
            cls.vat = frappe.get_doc({"doctype": "Account", "account_name": "VAT 15%", "company": company,
                                      "parent_account": parent, "account_type": "Tax",
                                      "tax_rate": 15}).insert(ignore_permissions=True).name
        # Once and committed: the first run changes the four column defaults, and a table statement commits. The cases
        # then remove the stored rule inside their own transaction and run it again without a table statement.
        backend_module.apply_sales_discount_rule(frappe, frappe.local.site)
        frappe.db.commit()

    def setUp(self) -> None:
        super().setUp()
        # Another class on this site may have provisioned already: start every case from a site without the rule.
        frappe.db.sql("delete from `tabChange Engine Policy` where policy_id in %s", (tuple(RULE_IDS.values()),))
        frappe.db.sql("delete from `tabProperty Setter` where field_name = %s and doc_type in %s",
                      (FIELD, tuple(RULE_IDS)))
        self._forget_cached_fields()

    def tearDown(self) -> None:
        frappe.flags.in_import = False
        super().tearDown()  # rolls back: the site is as it was before the test
        self._forget_cached_fields()

    @staticmethod
    def _forget_cached_fields() -> None:
        for doctype in RULE_IDS:
            frappe.clear_cache(doctype=doctype)
        frappe.local.new_doc_templates = {}  # kept per request by the engine; a new request starts without it

    def _put_the_rule_back(self) -> None:
        """Cleanup of the cases that commit: whatever failed midway, the site keeps the rule and its patch record."""
        from frappe.modules import patch_handler

        frappe.db.rollback()
        self._forget_cached_fields()
        self._apply_rule()
        if not patch_handler.executed(PATCH):
            patch_handler.update_patch_log(PATCH)
        frappe.db.commit()

    def _apply_rule(self) -> None:
        backend_module.apply_sales_discount_rule(frappe, frappe.local.site)
        self._forget_cached_fields()

    def _doc(self, doctype: str = "Sales Invoice", **fields):
        party = {"quotation_to": "Customer", "party_name": _erp037.B2C_CUSTOMER} if doctype == "Quotation" else {
            "customer": _erp037.B2C_CUSTOMER}
        return frappe.get_doc({
            "doctype": doctype, "company": _erp037.KSA["company"], "currency": "SAR", "ignore_pricing_rule": 1, **party,
            **({"delivery_date": frappe.utils.today()} if doctype == "Sales Order" else {}),
            "items": [{"item_code": _erp037.ITEM, "qty": 3, "rate": 33.33}],
            "taxes": [{"charge_type": "On Net Total", "account_head": self.vat, "rate": 15, "description": "VAT 15%"}],
            **fields})

    def _old(self, doctype: str = "Sales Invoice", submit: bool = True, **fields):
        doc = self._doc(doctype, **fields).insert()
        self.assertEqual(doc.apply_discount_on, GRAND, "the engine's shipped default")
        return doc.submit() if submit else doc

    def _refused(self, action, doctype: str) -> None:
        with self.assertRaises(RuntimePolicyViolation) as ctx:
            action()
        self.assertIn(RULE_IDS[doctype], str(ctx.exception))
        self.assertIn(COPY["en"], str(ctx.exception))

    def _refused_and_undone(self, action, doctype: str) -> None:
        """As `_refused`; a document that is wrongly accepted is taken back, so each case stands alone."""
        frappe.db.savepoint("erp030_case")
        try:
            self._refused(action, doctype)
        finally:
            frappe.db.rollback(save_point="erp030_case")

    def test_a_new_discount_on_the_total_is_refused_and_the_default_is_before_vat(self) -> None:
        self._apply_rule()
        for doctype in SALES_DISCOUNT_RULES:
            for name, fields in (("amount", {"discount_amount": 10}), ("percentage", {"additional_discount_percentage": 10})):
                with self.subTest(doctype, discount=name):
                    self._refused(self._doc(doctype, **{FIELD: GRAND}, **fields).insert, doctype)
                    doc = self._doc(doctype, **fields).insert()
                    self.assertEqual(doc.apply_discount_on, NET)
        doc.submit()
        self.assertEqual((doc.docstatus, doc.net_total, doc.total_taxes_and_charges, doc.grand_total),
                         (1, 89.99, 13.5, 103.49))

    def test_a_padded_basis_is_refused_on_one_call_submit_and_on_draft_then_submit(self) -> None:
        self._apply_rule()
        for doctype in SALES_DISCOUNT_RULES:
            for discount in ({"discount_amount": 10}, {"additional_discount_percentage": 10}):
                draft = self._doc(doctype, **discount).insert()
                for basis in PADDED:
                    with self.subTest(doctype, basis=basis, discount=discount, way="one call"):
                        self._refused_and_undone(self._doc(doctype, **{FIELD: basis}, **discount).submit, doctype)
                    with self.subTest(doctype, basis=basis, discount=discount, way="draft, then submit"):
                        doc = frappe.get_doc(doctype, draft.name)
                        doc.set(FIELD, basis)
                        self._refused_and_undone(doc.submit, doctype)
                        self.assertEqual(frappe.db.get_value(doctype, draft.name, "docstatus"), 0)

    def test_an_unknown_basis_is_refused_in_a_data_import(self) -> None:
        self._apply_rule()
        frappe.flags.in_import = True  # the engine does not check the dropdown value then
        for doctype in SALES_DISCOUNT_RULES:
            for basis in UNKNOWN:
                with self.subTest(doctype, basis=basis):
                    self._refused_and_undone(self._doc(
                        doctype, **{FIELD: basis}, discount_amount=10, selling_price_list="Standard Selling",
                        price_list_currency="SAR", plc_conversion_rate=1).submit, doctype)

    def test_an_empty_basis_or_an_empty_discount(self) -> None:
        self._apply_rule()
        for doctype in SALES_DISCOUNT_RULES:
            with self.subTest(doctype):
                self._refused_and_undone(
                    self._doc(doctype, **{FIELD: ""}, additional_discount_percentage=10).submit, doctype)
                with self.assertRaises(frappe.ValidationError):  # the engine itself asks for the basis first
                    self._doc(doctype, **{FIELD: ""}, discount_amount=10).insert()
                for basis in ("", None, GRAND, "Grand Total "):
                    for empty in (None, 0, ""):
                        doc = self._doc(doctype, **{FIELD: basis}, discount_amount=empty,
                                        additional_discount_percentage=empty).insert()
                        self.assertEqual(doc.grand_total, 114.99)
                self.assertEqual(doc.submit().docstatus, 1)

    def test_a_credit_note_repeats_an_exact_basis_only(self) -> None:
        from erpnext.controllers.sales_and_purchase_return import make_return_doc

        # An old invoice with a percentage and no basis: the engine took nothing off (114.99). Its credit note is not
        # refused, but the engine does not copy the empty basis, so it takes the 10% off before VAT: a known limit.
        blank = self._doc(**{FIELD: ""}, additional_discount_percentage=10).submit()
        old = [(doctype, self._old(doctype, discount_amount=10)) for doctype in ("Sales Invoice", "Delivery Note")]
        self._apply_rule()
        credit = make_return_doc("Sales Invoice", blank.name).submit()
        self.assertEqual((blank.grand_total, credit.docstatus, credit.grand_total), (114.99, 1, -103.49))
        new = [(doctype, self._doc(doctype, discount_amount=10).submit()) for doctype in ("Sales Invoice", "Delivery Note")]
        for doctype, original in (*old, *new):
            for basis in PADDED:
                with self.subTest(doctype, original=original.apply_discount_on, basis=basis):
                    credit = make_return_doc(doctype, original.name)
                    credit.set(FIELD, basis)
                    self._refused_and_undone(credit.submit, doctype)
        for doctype, original in new:
            with self.subTest(doctype, original=NET):
                credit = make_return_doc(doctype, original.name).submit()
                self.assertEqual((credit.docstatus, credit.apply_discount_on, credit.grand_total),
                                 (1, NET, -original.grand_total))

    def test_credit_notes_and_goods_returns_against_old_documents_still_post(self) -> None:
        from erpnext.controllers.sales_and_purchase_return import make_return_doc

        old = [(doctype, self._old(doctype, **fields)) for doctype in ("Sales Invoice", "Delivery Note")
               for fields in ({"discount_amount": 10}, {"additional_discount_percentage": 10}, {})]
        self._apply_rule()
        for doctype, original in old:
            with self.subTest(doctype, discount=original.discount_amount):
                credit = make_return_doc(doctype, original.name).insert().submit()
                self.assertEqual((credit.docstatus, credit.apply_discount_on), (1, GRAND))
                for field in ("net_total", "total_taxes_and_charges", "grand_total"):
                    self.assertEqual(credit.get(field), -original.get(field), field)

    def test_old_documents_without_a_discount_are_not_touched(self) -> None:
        from erpnext.selling.doctype.quotation.quotation import make_sales_order
        from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note, make_sales_invoice

        draft, quotation, order = self._old(submit=False), self._old("Quotation"), self._old("Sales Order")
        self._apply_rule()
        self.assertEqual(frappe.get_doc("Sales Invoice", draft.name).save().submit().docstatus, 1)
        self.assertEqual(make_delivery_note(order.name).insert().submit().docstatus, 1)
        self.assertEqual(make_sales_invoice(order.name).insert().submit().docstatus, 1)
        new_order = make_sales_order(quotation.name)
        new_order.delivery_date = frappe.utils.today()
        self.assertEqual(new_order.insert().submit().docstatus, 1)

    def test_old_drafts_and_orders_with_a_total_discount_need_the_discount_changed_first(self) -> None:
        from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

        draft = self._old(submit=False, discount_amount=10)
        order = self._old("Sales Order", discount_amount=10)
        self._apply_rule()
        for name, get in (("draft", lambda: frappe.get_doc("Sales Invoice", draft.name)),
                          ("invoice from the order", lambda: make_sales_invoice(order.name))):
            with self.subTest(name):
                self._refused(get().save, "Sales Invoice")
                doc = get()
                doc.apply_discount_on = NET
                self.assertEqual(doc.save().submit().docstatus, 1)
        frappe.get_doc("Sales Order", order.name).save()  # a submitted order itself can still be updated

    def test_a_credit_note_made_from_a_goods_return_of_an_old_delivery_is_refused(self) -> None:
        """It names no original, so its own fields cannot tell it from a free-standing credit note with a new discount.
        The credit note made from the invoice posts, with the amounts of the invoice."""
        from erpnext.controllers.sales_and_purchase_return import make_return_doc
        from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_invoice

        def deliver_and_invoice():
            delivery = self._doc("Delivery Note", discount_amount=10).insert().submit()
            invoice = make_sales_invoice(delivery.name).insert().submit()
            self.assertEqual(invoice.discount_amount, 10)
            return delivery, invoice

        def credit_note_from(goods_return):
            credit = make_sales_invoice(goods_return.name)
            credit.is_return = 1  # as the engine's own "Issue Credit Note" does
            self.assertFalse(credit.return_against)
            return credit

        delivery, invoice = deliver_and_invoice()
        self.assertEqual((delivery.apply_discount_on, invoice.apply_discount_on), (GRAND, GRAND))
        # Before the rule the engine posts it: what is refused below is refused by the rule, not by the engine.
        frappe.db.savepoint("erp030_before")
        credit = credit_note_from(make_return_doc("Delivery Note", delivery.name).insert().submit()).insert().submit()
        self.assertEqual((credit.docstatus, credit.apply_discount_on, credit.grand_total),
                         (1, GRAND, -invoice.grand_total))
        frappe.db.rollback(save_point="erp030_before")

        self._apply_rule()
        with_credit_note = make_return_doc("Delivery Note", delivery.name)
        with_credit_note.issue_credit_note = 1
        frappe.db.savepoint("erp030_auto")
        with self.assertRaisesRegex(frappe.ValidationError, "Could not create Credit Note automatically"):
            with_credit_note.insert().submit()
        frappe.db.rollback(save_point="erp030_auto")

        goods_return = make_return_doc("Delivery Note", delivery.name).insert().submit()  # the return itself posts
        self._refused_and_undone(credit_note_from(goods_return).insert, "Sales Invoice")
        free_standing = self._doc(**{FIELD: GRAND}, discount_amount=-10, is_return=1)
        free_standing.items[0].qty = -3
        self._refused_and_undone(free_standing.insert, "Sales Invoice")
        credit = make_return_doc("Sales Invoice", invoice.name).insert().submit()
        for field in ("net_total", "total_taxes_and_charges", "grand_total"):
            self.assertEqual(credit.get(field), -invoice.get(field), field)

        delivery, invoice = deliver_and_invoice()  # made under the rule: the engine's own way works
        self.assertEqual(invoice.apply_discount_on, NET)
        credit = credit_note_from(make_return_doc("Delivery Note", delivery.name).insert().submit()).insert().submit()
        self.assertEqual((credit.docstatus, credit.grand_total), (1, -invoice.grand_total))

    def test_amending_or_repeating_an_old_document_with_a_total_discount_is_refused(self) -> None:
        invoice = self._old(discount_amount=10)
        repeated = self._old(discount_amount=10)
        # Off in the engine as shipped; a site that repeats invoices has switched it on.
        frappe.make_property_setter({"doctype_or_field": "DocType", "doctype": "Sales Invoice",
                                     "property": "allow_auto_repeat", "value": "1", "property_type": "Check"})
        frappe.clear_cache(doctype="Sales Invoice")
        auto_repeat = frappe.get_doc({"doctype": "Auto Repeat", "reference_doctype": "Sales Invoice",
                                      "reference_document": repeated.name, "frequency": "Daily",
                                      "start_date": frappe.utils.today()}).insert()
        self.assertEqual(auto_repeat.make_new_document().apply_discount_on, GRAND, "before the rule it repeats")
        self._apply_rule()
        self.assertEqual(invoice.cancel().docstatus, 2)  # cancelling is not affected
        for basis in (GRAND, NET):
            amended = frappe.copy_doc(invoice)
            amended.amended_from = invoice.name
            if basis == GRAND:
                self._refused_and_undone(amended.insert, "Sales Invoice")
            else:
                amended.apply_discount_on = NET
                self.assertEqual(amended.insert().submit().docstatus, 1)
        self._refused_and_undone(auto_repeat.make_new_document, "Sales Invoice")
        count = frappe.db.count("Sales Invoice")
        with mock.patch.object(type(auto_repeat), "notify_error_to_user"):  # an e-mail: the bench has no mail account
            auto_repeat.create_documents()  # what the scheduler calls: it logs the refusal and, if the mail goes out, switches itself off
        self.assertEqual((frappe.db.count("Sales Invoice"),
                          frappe.db.get_value("Auto Repeat", auto_repeat.name, "disabled")), (count, 1))

    def test_the_migration_patch_stops_on_a_failure_then_sets_the_rule_once(self) -> None:
        """The engine's own patch runner on a site without the rule. It commits."""
        from frappe.modules import patch_handler

        def run() -> None:
            with contextlib.redirect_stdout(io.StringIO()):
                patch_handler.run_all(skip_failing=True, patch_type=patch_handler.PatchType.post_model_sync)

        def written():
            return (frappe.db.sql("select count(*) from `tabChange Engine Policy Audit` where policy_id in %s",
                                  (tuple(RULE_IDS.values()),)),
                    frappe.db.sql("select name, value, creation, modified from `tabProperty Setter` where field_name = %s "
                                  "and doc_type in %s order by name", (FIELD, tuple(RULE_IDS))),
                    frappe.db.sql("select policy_id, revision, active, updated_at from `tabChange Engine Policy` "
                                  "where policy_id in %s order by policy_id", (tuple(RULE_IDS.values()),)))

        save_policy = backend_module.PolicyStore.save_policy

        def fail_at_the_last_rule(store, policy, **kwargs):
            if policy.policy_id == last_rule:
                raise RuntimeError("store down")
            return save_policy(store, policy, **kwargs)

        last_rule = list(RULE_IDS.values())[-1]
        self.addCleanup(setattr, frappe.flags, "in_patch", frappe.flags.in_patch)
        self.addCleanup(self._put_the_rule_back)
        frappe.db.delete("Patch Log", {"patch": PATCH})
        frappe.db.commit()
        with mock.patch.object(backend_module.PolicyStore, "save_policy", fail_at_the_last_rule):
            with self.assertRaises(RuntimeError) as ctx:  # although told to skip patches that fail
                run()
        self.assertIn(f"{PATCH_FAILED}{frappe.local.site}.", str(ctx.exception))
        self.assertIn("store down", str(ctx.exception))
        self.assertFalse(frappe.db.exists("Patch Log", {"patch": PATCH}), "it stays pending")
        self.assertEqual(written()[1:], ((), ()), "nothing half-written")
        run()
        self._forget_cached_fields()
        self.assertTrue(frappe.db.exists("Patch Log", {"patch": PATCH, "skipped": 0}))
        first = written()
        self.assertEqual((len(first[1]), len(first[2])), (4, 4))
        self._refused_and_undone(self._doc(**{FIELD: GRAND}, discount_amount=10).insert, "Sales Invoice")
        frappe.db.delete("Patch Log", {"patch": PATCH})
        run()
        self.assertEqual(written(), first, "a second run writes nothing")

    def test_data_import_and_the_cash_discount_are_refused_too(self) -> None:
        self._apply_rule()
        self._refused(self._doc(**{FIELD: GRAND}, discount_amount=10, is_cash_or_non_trade_discount=1).insert,
                      "Sales Invoice")
        frappe.flags.in_import = True
        self._refused(self._doc(**{FIELD: GRAND}, discount_amount=10, selling_price_list="Standard Selling",
                                price_list_currency="SAR", plc_conversion_rate=1).insert, "Sales Invoice")

    def test_the_engine_answers_with_the_status_and_type_the_gateway_test_uses(self) -> None:
        self._apply_rule()
        with self.assertRaises(RuntimePolicyViolation) as ctx:
            self._doc(**{FIELD: GRAND}, discount_amount=10).insert()
        self.assertEqual((ctx.exception.http_status_code, type(ctx.exception).__name__), (HTTP_STATUS, EXC_TYPE))

    def test_provisioning_stores_the_rule_on_the_live_site_once(self) -> None:
        tenant = self._site_tenant_id("t_erp030")
        backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={tenant: frappe.local.site}),
                                       sites_path=self._sites_path)
        audit = "select count(*) from `tabChange Engine Policy Audit` where policy_id in %s"
        ids = (tuple(RULE_IDS.values()),)
        self.addCleanup(self._put_the_rule_back)
        frappe.db.commit()  # setUp's deletes: provisioning starts with a table statement, which ends a transaction
        try:
            backend.provision_tenant_site(tenant, {"countryPack": "sa"}, SITE_STATE)  # commits
            first = frappe.db.sql(audit, ids)[0][0]
            frappe.db.rollback()
            self._forget_cached_fields()
            for doctype in RULE_IDS:
                self.assertEqual(frappe.get_meta(doctype).get_field(FIELD).default, NET)
                plan = backend._deployment_adapter(frappe).inspect_ddl_plan(doctype, NEW_FIELD)
                self.assertTrue(plan.is_approved_additive_only, plan.rejection_reason)
            self._refused(self._doc(**{FIELD: GRAND}, discount_amount=10).insert, "Sales Invoice")
            frappe.db.rollback()
            backend.provision_tenant_site(tenant, {"countryPack": "sa"}, SITE_STATE)
            self.assertEqual(frappe.db.sql(audit, ids)[0][0], first, "a second run writes nothing")
        finally:
            self._drop_site_state(tenant)


if __name__ == "__main__":
    unittest.main()
