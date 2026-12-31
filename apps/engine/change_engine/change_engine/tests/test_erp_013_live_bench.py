"""ERP-013 slice B on a real pinned bench: one opening, all or nothing, through the engine's own documents.

Runs inside the engine container (RealBenchTestCase; skipped offline). It needs `services/` on the path,
which the engine image does not ship (see the result of slice B). Each company gets one opening claim, so
each test uses a company of its own; the companies and their documents stay on the throwaway site.
Prints the evidence lines (writes per transaction, vouchers, queue lengths) for the session log.
"""
from __future__ import annotations

import json
import os
import threading
import time
import unittest
from decimal import Decimal

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

from change_engine.tests import test_ce_sec_005_real_bench as _sec005
from change_engine.tests import test_erp_037_branded_real_bench as _erp037

USER = "erp013.owner@example.invalid"
ROLES = ("Accounts Manager", "Accounts User", "Stock Manager", "Stock User", "Item Manager", "Sales Manager",
         "Sales Master Manager", "Purchase Manager", "Purchase Master Manager", "Sales User", "Purchase User")
DATE = "2026-01-01"
TENANT = {"id": ""}  # the site's own tenant id (ERP-039), set in setUpClass


def _report(rows):
    from services.discovery.prevalidate import prevalidate

    return prevalidate(rows, {"required": {"*": []}}).to_dict()


def _source(company, batch_id, datasets):
    return {"tenant_id": TENANT["id"], "company": company, "batch_id": batch_id, "posting_date": DATE,
            "currency": "SAR", "datasets": datasets,
            "prevalidation": _report([r for rows in datasets.values() for r in rows])}


class _Writes:
    """Evidence kept by the measured adapter: writes per committed transaction, lock waits, one pause."""

    seen: list = []
    lock_waits: list = []
    pause = {"seconds": 0.0}
    pause_lock = threading.Lock()


def _backend(company):
    from change_engine.importer.live import FrappeImportBackend

    class Measured(FrappeImportBackend):
        def _before_commit(self):
            super()._before_commit()
            _Writes.seen.append(self.frappe.db.transaction_writes)
            with _Writes.pause_lock:
                pause, _Writes.pause["seconds"] = _Writes.pause["seconds"], 0.0
            time.sleep(pause)  # the first caller to reach its commit holds the lock a little longer

        def _rows(self, query, values=()):  # #952 Low 1: the lock row is read (and must exist), so measured here
            started = time.monotonic()
            rows = super()._rows(query, values)
            if "ce_import_lock" in query:
                _Writes.lock_waits.append(time.monotonic() - started)
            return rows

    return Measured(lambda: {"user_id": USER, "human": True, "tenant_id": TENANT["id"], "companies": [company],
                             "capabilities": ["opening_import", "opening_import_confirm"]}, bench_evidence=True)


def _apply(company, source):
    from change_engine.importer import OpeningImporter

    importer = OpeningImporter(_backend(company))
    preview = importer.preview(source)
    assert preview["ok"], preview
    return importer.apply(source, confirmed_by=USER, plan_hash=preview["plan_hash"])


def _queued():
    from frappe.utils.background_jobs import get_queue

    return sum(get_queue(q).count for q in ("short", "default", "long"))


def _company(name, abbr):
    _erp037._ensure_company({"company": name, "abbr": abbr, "country": "Saudi Arabia", "currency": "SAR"})
    _erp037._ensure_fiscal_year(DATE)
    frappe.db.commit()


def _masters(company, prefix, accounts, others=0, items=1):
    """Masters-only batch (no opening claim); then the company books stock on the imported stock account."""
    datasets = {
        "Account": [{"account_number": f"{prefix}1", "account_name": f"{prefix} Debtors", "account_type": "Receivable"},
                    {"account_number": f"{prefix}2", "account_name": f"{prefix} Creditors", "account_type": "Payable"},
                    {"account_number": f"{prefix}3", "account_name": f"{prefix} Stock", "account_type": "Stock"},
                    *({"account_number": f"{prefix}4{i:03d}", "account_name": f"{prefix} Equity {i}",
                       "account_type": "Other", "parent_account": "Equity"} for i in range(max(accounts, others)))],
        "Customer": [{"customer_code": f"{prefix}C1", "customer_name": f"{prefix} Buyer One"},
                     {"customer_code": f"{prefix}C2", "customer_name": f"{prefix} Buyer Two"}],
        "Supplier": [{"supplier_code": f"{prefix}S1", "supplier_name": f"{prefix} Vendor"}],
        "Item": [{"item_code": f"{prefix}-SKU-{i:03d}", "item_name": f"{prefix} goods {i}"} for i in range(items)],
        "Warehouse": [{"warehouse_name": f"{prefix} Main"}],
    }
    frappe.set_user(USER)
    assert _apply(company, _source(company, f"{prefix}-masters", datasets))["status"] == "applied"
    frappe.set_user("Administrator")
    stock = frappe.db.get_value("Account", {"company": company, "account_number": f"{prefix}3"}, "name")
    frappe.db.set_value("Company", company, "default_inventory_account", stock)
    frappe.db.commit()


def _vouchers(company):
    return {d: frappe.db.count(d, {"company": company}) for d in
            ("Sales Invoice", "Purchase Invoice", "Stock Reconciliation", "Journal Entry")}


def bench_setup(cls):
    """The site setup every ERP-013 bench class needs (idempotent): the owner user, a first company, the defaults."""
    os.environ["CHANGE_ENGINE_ENV"] = "test"
    TENANT["id"] = cls._site_tenant_id("t_erp013sb")
    if not frappe.db.exists("User", USER):
        user = frappe.get_doc({"doctype": "User", "email": USER, "first_name": "ERP013", "send_welcome_email": 0,
                               "user_type": "System User"})
        user.insert(ignore_permissions=True)
        user.add_roles(*ROLES)
    _company("ERP013 Live Trading", "E13A")  # on a fresh site this runs setup, which makes the groups
    # Masters without a group take the site's defaults; the adapter refuses when there is none (field named).
    for doctype, field, value in (("Selling Settings", "customer_group", _erp037._leaf("Customer Group")),
                                  ("Selling Settings", "territory", _erp037._leaf("Territory")),
                                  ("Buying Settings", "supplier_group", _erp037._leaf("Supplier Group")),
                                  ("Stock Settings", "item_group", _erp037._leaf("Item Group")),
                                  ("Stock Settings", "stock_uom", "Nos")):
        if not frappe.db.get_single_value(doctype, field):
            frappe.db.set_single_value(doctype, field, value)
    frappe.db.commit()


class TestErp013LiveBench(_sec005.RealBenchTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        bench_setup(cls)

    def test_01_one_opening_posts_and_the_ledger_equals_the_trial_balance(self):
        company = "ERP013 Live Trading"
        _company(company, "E13A")
        _masters(company, "E13A", accounts=1)
        datasets = {
            "TrialBalance": [
                {"account": "E13A1", "account_type": "Receivable", "debit": "1000.00", "credit": "0"},
                {"account": "E13A2", "account_type": "Payable", "debit": "0", "credit": "400.00"},
                {"account": "E13A3", "account_type": "Stock", "debit": "100.00", "credit": "0"},
                {"account": "E13A4000", "account_type": "Other", "debit": "0", "credit": "700.00"}],
            "AR": [{"customer": "E13AC1", "amount": "600.00", "due_date": "2026-03-31"}, {"customer": "E13AC2", "amount": "400.00", "due_date": "2026-03-31"}],
            "AP": [{"supplier": "E13AS1", "amount": "400.00", "due_date": "2026-03-31"}],
            "Stock": [{"item_code": "E13A-SKU-000", "warehouse": "E13A Main", "qty": "3", "amount": "100.00"}]}
        source = _source(company, "E13A-opening", datasets)
        queued, before = _queued(), len(_Writes.seen)
        frappe.set_user(USER)
        result = _apply(company, source)
        frappe.set_user("Administrator")
        print("ERP013-EVIDENCE test_01", result, _vouchers(company), "writes", _Writes.seen[before:],
              "queued", queued, _queued())
        self.assertEqual(result["status"], "applied")
        self.assertEqual(_vouchers(company), {"Sales Invoice": 2, "Purchase Invoice": 1, "Stock Reconciliation": 1,
                                              "Journal Entry": 1})
        self.assertEqual(_queued(), queued, "no background job was queued")
        net = {r[0]: Decimal(r[1]) for r in frappe.db.sql(
            "SELECT a.account_number, CAST(SUM(g.debit) - SUM(g.credit) AS CHAR) FROM `tabGL Entry` g JOIN `tabAccount` a"
            " ON a.name=g.account WHERE g.company=%s AND g.is_cancelled=0 GROUP BY a.account_number", (company,))}
        temp = frappe.db.sql("SELECT CAST(SUM(debit) - SUM(credit) AS CHAR) FROM `tabGL Entry` g JOIN `tabAccount` a"
                             " ON a.name=g.account WHERE g.company=%s AND a.account_type='Temporary'", (company,))[0][0]
        self.assertEqual({k: net.get(k) for k in ("E13A1", "E13A2", "E13A3", "E13A4000")},
                         {"E13A1": Decimal("1000.00"), "E13A2": Decimal("-400.00"), "E13A3": Decimal("100.00"),
                          "E13A4000": Decimal("-700.00")})
        self.assertEqual(Decimal(temp), 0)
        rate = frappe.db.sql("SELECT CAST(valuation_rate AS CHAR), CAST(amount AS CHAR) FROM `tabStock Reconciliation "
                             "Item` i JOIN `tabStock Reconciliation` s ON s.name=i.parent WHERE s.company=%s", (company,))
        print("ERP013-EVIDENCE stock rate and amount kept by the engine", rate)
        # #967 M3: the stock ledger row of the pair, as the adapter reads it back before the commit.
        sle = frappe.db.sql("SELECT CAST(actual_qty AS CHAR), CAST(qty_after_transaction AS CHAR), CAST(stock_value AS "
                            "CHAR), CAST(stock_value_difference AS CHAR) FROM `tabStock Ledger Entry` WHERE company=%s "
                            "AND voucher_type='Stock Reconciliation' AND is_cancelled=0", (company,))
        print("ERP013-EVIDENCE test_01 stock ledger (moved, after, value, difference)", sle)
        self.assertEqual([tuple(Decimal(v) for v in r[1:]) for r in sle],
                         [(Decimal("3"), Decimal("100.00"), Decimal("100.00"))])
        posted_at = frappe.db.get_value("Stock Reconciliation", {"company": company}, ["posting_date", "posting_time"])
        print("ERP013-EVIDENCE test_01 stock document date and time", posted_at)
        self.assertEqual((str(posted_at[0]), str(posted_at[1])), (DATE, "0:00:00"), "#952 Low 5: set on purpose")
        # Retry after a lost reply: already applied, nothing posts twice.
        frappe.set_user(USER)
        again = _apply(company, source)
        frappe.set_user("Administrator")
        self.assertEqual(again["status"], "already_applied")
        self.assertEqual(_vouchers(company)["Sales Invoice"], 2)

    def test_02_over_100_lines_post_in_the_foreground_of_the_one_transaction(self):
        company = "ERP013 Live Wide"
        _company(company, "E13B")
        _masters(company, "E13B", accounts=101, items=101)
        datasets = {
            "TrialBalance": [{"account": "E13B3", "account_type": "Stock", "debit": "101.00", "credit": "0"},
                             *({"account": f"E13B4{i:03d}", "account_type": "Other", "debit": "0", "credit": "1.00"}
                               for i in range(101))],
            "Stock": [{"item_code": f"E13B-SKU-{i:03d}", "warehouse": "E13B Main", "qty": "1", "amount": "1.00"}
                      for i in range(101)]}
        queued, before = _queued(), len(_Writes.seen)
        frappe.set_user(USER)
        result = _apply(company, _source(company, "E13B-opening", datasets))
        frappe.set_user("Administrator")
        print("ERP013-EVIDENCE test_02", result, _vouchers(company), "writes", _Writes.seen[before:])
        self.assertEqual(result["status"], "applied")
        self.assertEqual(frappe.db.count("Journal Entry", {"company": company, "docstatus": 1}), 1)
        self.assertEqual(frappe.db.count("Stock Reconciliation", {"company": company, "docstatus": 1}), 1)
        self.assertEqual(frappe.db.count("Submission Queue"), 0)
        self.assertEqual(_queued(), queued)

    def test_03_a_refusal_after_posting_started_leaves_nothing(self):
        company = "ERP013 Live Refused"
        _company(company, "E13C")
        _masters(company, "E13C", accounts=1)
        frappe.db.set_value("Company", company, "default_inventory_account",
                            frappe.db.get_value("Account", {"company": company, "account_name": "Stock In Hand"}, "name"))
        frappe.db.commit()
        datasets = {
            "TrialBalance": [{"account": "E13C1", "account_type": "Receivable", "debit": "50.00", "credit": "0"},
                             {"account": "E13C3", "account_type": "Stock", "debit": "10.00", "credit": "0"},
                             {"account": "E13C4000", "account_type": "Other", "debit": "0", "credit": "60.00"}],
            "AR": [{"customer": "E13CC1", "amount": "50.00", "due_date": "2026-03-31"}],
            "Stock": [{"item_code": "E13C-SKU-000", "warehouse": "E13C Main", "qty": "1", "amount": "10.00"}]}
        queued = _queued()
        frappe.set_user(USER)
        from change_engine.importer import ImportFailure
        with self.assertRaises(ImportFailure) as exc:
            _apply(company, _source(company, "E13C-opening", datasets))
        frappe.set_user("Administrator")
        print("ERP013-EVIDENCE test_03", exc.exception.to_dict()["code"], exc.exception.where, _vouchers(company),
              "queued", queued, _queued())
        self.assertEqual(_queued(), queued, "M4: a rolled-back opening leaves no queued job")
        self.assertEqual(exc.exception.code, "IMP-RECONCILE")
        self.assertEqual(exc.exception.where, {"list": "Stock", "rows": [1], "field": "account"})
        self.assertEqual(_vouchers(company), {"Sales Invoice": 0, "Purchase Invoice": 0, "Stock Reconciliation": 0,
                                              "Journal Entry": 0})
        self.assertEqual(frappe.db.count("GL Entry", {"company": company}), 0)
        self.assertFalse(frappe.db.sql("SELECT 1 FROM ce_import_openings WHERE company=%s", (company,)))
        self.assertTrue(frappe.db.sql("SELECT 1 FROM ce_import_failures WHERE batch_id='E13C-opening' "
                                      "AND code='IMP-RECONCILE'"))

    def test_04_two_callers_wait_for_each_other_and_post_once(self):
        company = "ERP013 Live Twice"
        _company(company, "E13D")
        _masters(company, "E13D", accounts=1)
        datasets = {
            "TrialBalance": [{"account": "E13D1", "account_type": "Receivable", "debit": "70.00", "credit": "0"},
                             {"account": "E13D4000", "account_type": "Other", "debit": "0", "credit": "70.00"}],
            "AR": [{"customer": "E13DC1", "amount": "70.00", "due_date": "2026-03-31"}]}
        source = _source(company, "E13D-opening", datasets)
        site, sites_path, results = frappe.local.site, os.getcwd(), []
        start = threading.Barrier(2)
        _Writes.lock_waits.clear()
        _Writes.pause["seconds"] = 3.0

        def caller():
            frappe.init(site=site, sites_path=sites_path)
            frappe.connect()
            try:
                frappe.set_user(USER)
                start.wait()
                results.append(_apply(company, source)["status"])
            except Exception as exc:  # recorded, judged below
                results.append(getattr(exc, "code", type(exc).__name__))
            finally:
                frappe.destroy()

        queued = _queued()
        threads = [threading.Thread(target=caller) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        waits = sorted(round(w, 2) for w in _Writes.lock_waits)
        print("ERP013-EVIDENCE test_04", sorted(results), _vouchers(company), "lock waits", waits)
        self.assertEqual(sorted(results), ["already_applied", "applied"])
        self.assertEqual(_vouchers(company)["Sales Invoice"], 1)
        self.assertGreaterEqual(max(waits), 2.5, "the second caller waited on the lock while the first posted")
        self.assertEqual(_queued(), queued, "M4: no queued job")

    def test_05_a_party_the_importer_did_not_make_is_refused_not_duplicated(self):
        company = "ERP013 Live Shared"
        _company(company, "E13E")
        if not frappe.db.exists("Customer", "E13E Shared Buyer"):
            frappe.get_doc({"doctype": "Customer", "customer_name": "E13E Shared Buyer", "customer_type": "Company",
                            "customer_group": _erp037._leaf("Customer Group"),
                            "territory": _erp037._leaf("Territory")}).insert(ignore_permissions=True)
        frappe.db.commit()
        # The engine itself makes a silent twin (customer.py:129-136); shown, then rolled back.
        twin = frappe.get_doc({"doctype": "Customer", "customer_name": "e13e shared buyer", "customer_type": "Company",
                               "customer_group": _erp037._leaf("Customer Group"),
                               "territory": _erp037._leaf("Territory")}).insert(ignore_permissions=True)
        print("ERP013-EVIDENCE test_05 engine twin name", twin.name)
        frappe.db.rollback()
        from change_engine.importer import ImportFailure
        datasets = {"Customer": [{"customer_code": "E13EC1", "customer_name": "e13e shared buyer"}]}
        frappe.set_user(USER)
        with self.assertRaises(ImportFailure) as exc:
            _apply(company, _source(company, "E13E-masters", datasets))
        frappe.set_user("Administrator")
        self.assertEqual((exc.exception.code, exc.exception.where),
                         ("IMP-DUPLICATE", {"list": "Customer", "rows": [1], "field": "customer_name"}))
        self.assertEqual(frappe.db.count("Customer", {"customer_name": ["like", "e13e shared buyer%"]}), 1)

    def test_06_a_set_of_parts_posts_once_in_one_transaction(self):
        from change_engine.importer import OpeningImporter

        company = "ERP013 Live Parts"
        _company(company, "E13F")
        _masters(company, "E13F", accounts=1)
        claim = {"tenant_id": TENANT["id"], "company": company, "batch_id": "E13F-opening"}
        parts = [
            {"TrialBalance": [{"account": "E13F1", "account_type": "Receivable", "debit": "30.00", "credit": "0"},
                              {"account": "E13F4000", "account_type": "Other", "debit": "0", "credit": "30.00"}]},
            {"AR": [{"customer": "E13FC1", "amount": "10.00", "due_date": "2026-03-31"}, {"customer": "E13FC2", "amount": "20.00", "due_date": "2026-03-31"}]}]
        queued = _queued()
        frappe.set_user(USER)
        importer = OpeningImporter(_backend(company))
        for number, datasets in enumerate(parts, 1):
            source = _source(company, "E13F-opening", datasets)
            source["part"] = {"number": number, "of": len(parts)}
            self.assertEqual(importer.stage(source)["status"], "staged")
        preview = importer.preview_parts(dict(claim))
        self.assertTrue(preview["ok"], preview)
        result = importer.apply_parts(dict(claim), confirmed_by=USER, plan_hash=preview["plan_hash"])
        again = importer.apply_parts(dict(claim), confirmed_by=USER, plan_hash=preview["plan_hash"])
        frappe.set_user("Administrator")
        print("ERP013-EVIDENCE test_06", result["status"], again["status"], _vouchers(company))
        self.assertEqual((result["status"], again["status"]), ("applied", "already_applied"))
        self.assertEqual(_queued(), queued, "M4: no queued job")
        self.assertEqual(_vouchers(company), {"Sales Invoice": 2, "Purchase Invoice": 0, "Stock Reconciliation": 0,
                                              "Journal Entry": 1})

    def test_07_our_warehouse_account_equals_the_engines_own_answer(self):
        from erpnext.stock import get_warehouse_account  # tests may import the engine (ADR-0080 point 2)

        from change_engine.importer.live_post import _warehouse_account

        company = "ERP013 Live Trading"  # made in setUpClass; test_01 points its default inventory account
        abbr = frappe.db.get_value("Company", company, "abbr")
        root = frappe.db.get_value("Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ["in", ("", None)]})
        stock = frappe.get_all("Account", filters={"company": company, "account_type": "Stock", "is_group": 0},
                               pluck="name")
        def wh(name, **values):
            full = f"{name} - {abbr}"
            if not frappe.db.exists("Warehouse", full):
                frappe.get_doc({"doctype": "Warehouse", "warehouse_name": name, "company": company,
                                "parent_warehouse": root, **values}).insert(ignore_permissions=True)
            return full
        group = wh("E13W Group", is_group=1, account=stock[0])
        cases = {"own": wh("E13W Own", account=stock[-1]), "default": wh("E13W Plain"),
                 "nearest": wh("E13W Child", parent_warehouse=group)}
        frappe.db.commit()
        for label, name in cases.items():
            engine = get_warehouse_account(frappe.get_doc("Warehouse", name))
            ours = _warehouse_account(frappe, name)
            print("ERP013-EVIDENCE test_07", label, ours == engine)
            self.assertEqual(ours, engine, label)
        default = frappe.db.get_value("Company", company, "default_inventory_account")
        frappe.db.set_value("Company", company, "default_inventory_account", None)
        try:
            frappe.clear_cache()
            self.assertIsNone(_warehouse_account(frappe, cases["default"]), "no certain account: refused")
        finally:
            frappe.db.set_value("Company", company, "default_inventory_account", default)
            frappe.db.commit()

    def test_08_the_compare_the_voucher_filter_and_the_queue_check_hold_on_the_engine(self):
        """H2 on the engine: an ordinary entry of the company is not counted; a posting that differs from the
        approved balance and a voucher the engine would finish later are refused, and nothing stays."""
        from change_engine.importer import ImportFailure, live_post

        company = "ERP013 Live Checks"
        _company(company, "E13G")
        _masters(company, "E13G", accounts=2)
        accounts = {n: frappe.db.get_value("Account", {"company": company, "account_number": n}, "name")
                    for n in ("E13G4000", "E13G4001")}
        ordinary = frappe.get_doc({"doctype": "Journal Entry", "company": company, "posting_date": DATE,
                                   "accounts": [{"account": accounts["E13G4001"], "debit_in_account_currency": 50,
                                                 "cost_center": frappe.db.get_value("Company", company, "cost_center")},
                                                {"account": accounts["E13G4000"], "credit_in_account_currency": 50,
                                                 "cost_center": frappe.db.get_value("Company", company, "cost_center")}]})
        ordinary.insert(ignore_permissions=True)
        ordinary.submit()
        frappe.db.commit()
        datasets = {
            "TrialBalance": [{"account": "E13G1", "account_type": "Receivable", "debit": "70.00", "credit": "0"},
                             {"account": "E13G4000", "account_type": "Other", "debit": "0", "credit": "60.00"},
                             {"account": "E13G4001", "account_type": "Other", "debit": "0", "credit": "10.00"}],
            "AR": [{"customer": "E13GC1", "amount": "70.00", "due_date": "2026-03-31"}]}
        queued = _queued()

        def refused(batch, patch):
            original = getattr(live_post, patch[0])
            setattr(live_post, patch[0], patch[1](original))
            try:
                frappe.set_user(USER)
                with self.assertRaises(ImportFailure) as exc:
                    _apply(company, _source(company, batch, datasets))
            finally:
                setattr(live_post, patch[0], original)
                frappe.set_user("Administrator")
            return exc.exception.code

        def moved(original):  # a posting bug: 1.00 booked on the wrong equity account, the entry still balances
            def lines(tb_rows, docname, temporary):
                out = original(tb_rows, docname, temporary)
                out[0]["credit_in_account_currency"] = str(Decimal(out[0]["credit_in_account_currency"]) - 1)
                out[1]["credit_in_account_currency"] = str(Decimal(out[1]["credit_in_account_currency"]) + 1)
                return out
            return lines

        compare = refused("E13G-wrong", ("journal_lines", moved))
        print("ERP013-EVIDENCE test_08 compare", compare, _vouchers(company))
        self.assertEqual(compare, "IMP-RECONCILE")
        original_check = live_post._check_posted

        def with_queue_row(backend, company_, tb_rows, docname, temporary, vouchers):
            frappe.db.sql("INSERT INTO `tabSubmission Queue` (name, ref_doctype, ref_docname, status) "
                          "VALUES (%s, %s, %s, 'Queued')", (f"E13G-{vouchers[0][1]}", *vouchers[0]))
            return original_check(backend, company_, tb_rows, docname, temporary, vouchers)

        live_post._check_posted = with_queue_row
        try:
            frappe.set_user(USER)
            with self.assertRaises(ImportFailure) as exc:
                _apply(company, _source(company, "E13G-queued", datasets))
        finally:
            live_post._check_posted = original_check
            frappe.set_user("Administrator")
        print("ERP013-EVIDENCE test_08 queue", exc.exception.code, _vouchers(company))
        self.assertEqual(exc.exception.code, "IMP-RECOVERY")
        self.assertEqual(frappe.db.count("Submission Queue", {"name": ["like", "E13G-%"]}), 0)
        self.assertEqual(_vouchers(company), {"Sales Invoice": 0, "Purchase Invoice": 0, "Stock Reconciliation": 0,
                                              "Journal Entry": 1}, "only the ordinary entry stays")
        frappe.set_user(USER)
        result = _apply(company, _source(company, "E13G-opening", datasets))
        frappe.set_user("Administrator")
        print("ERP013-EVIDENCE test_08 filter", result["status"], _vouchers(company), "queued", queued, _queued())
        self.assertEqual(result["status"], "applied", "the ordinary entry on E13G4000 is not counted")
        self.assertEqual(_queued(), queued, "M4: no queued job")

    # -- slice B2 ---------------------------------------------------------------------------------------
    def _refused(self, company, batch_id, datasets):
        from change_engine.importer import ImportFailure

        frappe.set_user(USER)
        try:
            with self.assertRaises(ImportFailure) as exc:
                _apply(company, _source(company, batch_id, datasets))
        finally:
            frappe.set_user("Administrator")
        return exc.exception

    def test_09_repost_rows_without_a_voucher_number_refuse_the_whole_opening(self):
        """B2 item 1: a later stock movement makes the engine queue item-and-warehouse repost rows."""
        company = "ERP013 Live Later Stock"
        _company(company, "E13H")
        _masters(company, "E13H", accounts=1)
        receipt = frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": company,
                                  "posting_date": "2026-02-01", "set_posting_time": 1,
                                  "items": [{"item_code": "E13H-SKU-000", "t_warehouse": "E13H Main - E13H", "qty": 1,
                                             "basic_rate": 5, "allow_zero_valuation_rate": 0}]})
        receipt.insert(ignore_permissions=True)
        receipt.submit()
        frappe.db.commit()
        reposts = frappe.db.count("Repost Item Valuation")
        datasets = {
            "TrialBalance": [{"account": "E13H3", "account_type": "Stock", "debit": "10.00", "credit": "0"},
                             {"account": "E13H4000", "account_type": "Other", "debit": "0", "credit": "10.00"}],
            "Stock": [{"item_code": "E13H-SKU-000", "warehouse": "E13H Main", "qty": "2", "amount": "10.00"}]}
        queued = _queued()
        error = self._refused(company, "E13H-opening", datasets)
        print("ERP013-EVIDENCE test_09", error.code, error.where, "item_based_reposting",
              frappe.db.get_single_value("Stock Reposting Settings", "item_based_reposting"), _vouchers(company),
              "reposts", reposts, frappe.db.count("Repost Item Valuation"), "queued", queued, _queued())
        self.assertEqual((error.code, error.where), ("IMP-STOCK-LATER", {"list": "Stock", "rows": [1]}))
        self.assertEqual(frappe.db.count("Stock Reconciliation", {"company": company}), 0)
        self.assertEqual(frappe.db.count("Repost Item Valuation"), reposts, "the repost rows rolled back too")
        self.assertEqual(_queued(), queued)

    def test_10_the_payment_ledger_per_party_catches_what_the_ledger_per_account_cannot(self):
        """B2 item 2: a posting bug books row 2's receivable on row 1's party; the account totals still match."""
        from change_engine.importer import live_post

        company = "ERP013 Live Parties"
        _company(company, "E13I")
        _masters(company, "E13I", accounts=1)
        datasets = {
            "TrialBalance": [{"account": "E13I1", "account_type": "Receivable", "debit": "30.00", "credit": "0"},
                             {"account": "E13I4000", "account_type": "Other", "debit": "0", "credit": "30.00"}],
            "AR": [{"customer": "E13IC1", "amount": "10.00", "due_date": "2026-03-31"}, {"customer": "E13IC2", "amount": "20.00", "due_date": "2026-03-31"}]}
        original, first = live_post._invoice, {}

        def wrong_party(kind, company_, row, party, *rest, **kw):
            first.setdefault("party", party)
            return original(kind, company_, row, first["party"], *rest, **kw)

        live_post._invoice = wrong_party
        try:
            error = self._refused(company, "E13I-wrong", datasets)
        finally:
            live_post._invoice = original
        print("ERP013-EVIDENCE test_10", error.code, error.where, _vouchers(company))
        self.assertEqual((error.code, error.where), ("IMP-RECONCILE", {"list": "AR", "rows": [1, 2], "field": "amount"}))
        self.assertEqual(frappe.db.count("Payment Ledger Entry", {"company": company}), 0)
        frappe.set_user(USER)
        result = _apply(company, _source(company, "E13I-opening", datasets))
        frappe.set_user("Administrator")
        open_amounts = frappe.db.sql("SELECT party, CAST(SUM(amount) AS CHAR) FROM `tabPayment Ledger Entry` WHERE "
                                     "company=%s AND delinked=0 GROUP BY party ORDER BY party", (company,))
        print("ERP013-EVIDENCE test_10 applied", result["status"], open_amounts)
        self.assertEqual(result["status"], "applied")

    def test_11_nothing_of_a_refused_batch_is_findable_and_master_batches_queue_no_job(self):
        """B2 item 5 and M4: the search queue and the job queues around refused and applied batches."""
        from frappe.utils.global_search import sync_global_search

        from change_engine.importer import live_post

        company = "ERP013 Live Search"
        _company(company, "E13J")
        _masters(company, "E13J", accounts=1)
        name = "E13J Findable Buyer"
        datasets = {"Customer": [{"customer_code": "E13JC9", "customer_name": name}],
                    "TrialBalance": [{"account": "E13J1", "account_type": "Receivable", "debit": "5.00", "credit": "0"},
                                     {"account": "E13J4000", "account_type": "Other", "debit": "0", "credit": "5.00"}],
                    "AR": [{"customer": "E13JC9", "amount": "5.00", "due_date": "2026-03-31"}]}
        queued, search = _queued(), frappe.cache.llen("global_search_queue")
        original = live_post.journal_lines
        live_post.journal_lines = lambda *a: [dict(line, credit_in_account_currency="4.00") if i == 0 else line
                                              for i, line in enumerate(original(*a))]
        try:
            error = self._refused(company, "E13J-wrong", datasets)
        finally:
            live_post.journal_lines = original
        after_refusal = frappe.cache.llen("global_search_queue")
        sync_global_search()
        frappe.db.commit()
        found = frappe.db.sql("SELECT name FROM `__global_search` WHERE content LIKE %s", (f"%{name}%",))
        print("ERP013-EVIDENCE test_11 refused", error.code, "search queue", search, after_refusal, "found", found,
              "jobs", queued, _queued())
        self.assertLessEqual(after_refusal, search, "a refused batch queues no search entry (the scheduler may pop)")
        self.assertFalse(found)
        self.assertEqual(_queued(), queued)
        masters = {"Customer": datasets["Customer"]}
        # The first customer is saved in the engine, the second is refused: the whole batch rolls back.
        search = frappe.cache.llen("global_search_queue")
        refused_masters = self._refused(company, "E13J-bad-masters",
                                        {"Customer": [{"customer_code": "E13JC7", "customer_name": "E13J Rolled Back"},
                                                      {"customer_code": "E13JC8", "customer_name": "E13J Other",
                                                       "customer_group": "No Such Group"}]})
        self.assertLessEqual(frappe.cache.llen("global_search_queue"), search)
        self.assertFalse(frappe.db.exists("Customer", {"customer_name": "E13J Rolled Back"}))
        frappe.set_user(USER)
        result = _apply(company, _source(company, "E13J-masters-2", masters))
        frappe.set_user("Administrator")
        queued_now = frappe.cache.llen("global_search_queue")
        sync_global_search()
        frappe.db.commit()
        found = frappe.db.sql("SELECT name FROM `__global_search` WHERE content LIKE %s", (f"%{name}%",))
        self.assertFalse(frappe.db.sql("SELECT 1 FROM `__global_search` WHERE content LIKE '%%E13J Rolled Back%%'"))
        print("ERP013-EVIDENCE test_11 masters", refused_masters.code, result["status"], "search queue", queued_now,
              "found", found, "jobs", queued, _queued())
        self.assertEqual(result["status"], "applied")
        self.assertEqual(_queued(), queued, "M4: master-only batches, refused or applied, queue no job")
        self.assertTrue(found, "what was committed is findable after the commit")

    def test_12_an_opening_entered_by_hand_as_a_draft_is_refused_and_kept(self):
        """B2 item 6: read, never delete."""
        company = "ERP013 Live By Hand"
        _company(company, "E13K")
        _masters(company, "E13K", accounts=1)
        customer = frappe.db.get_value("Customer", {"customer_name": "E13K Buyer One"})
        draft = frappe.get_doc({"doctype": "Sales Invoice", "company": company, "customer": customer,
                                "is_opening": "Yes", "posting_date": DATE, "due_date": DATE, "set_posting_time": 1,
                                "items": [{"item_name": "Opening", "description": "Opening", "qty": 1, "rate": 5,
                                           "uom": "Nos", "conversion_factor": 1,
                                           "income_account": frappe.get_all("Account", filters={
                                               "company": company, "account_type": "Temporary"}, pluck="name")[0]}]})
        draft.insert(ignore_permissions=True)
        frappe.db.commit()
        datasets = {
            "TrialBalance": [{"account": "E13K1", "account_type": "Receivable", "debit": "5.00", "credit": "0"},
                             {"account": "E13K4000", "account_type": "Other", "debit": "0", "credit": "5.00"}],
            "AR": [{"customer": "E13KC1", "amount": "5.00", "due_date": "2026-03-31"}]}
        error = self._refused(company, "E13K-opening", datasets)
        print("ERP013-EVIDENCE test_12", error.code, error.to_dict()["messages"]["en"], _vouchers(company))
        self.assertEqual(error.code, "IMP-OPENING-MANUAL")
        self.assertEqual(frappe.db.get_value("Sales Invoice", draft.name, "docstatus"), 0, "the draft is kept")
        self.assertEqual(_vouchers(company)["Sales Invoice"], 1)

    def test_13_an_update_audits_the_engine_value_and_a_cleared_field_is_cleared(self):
        """B2 items 4 and 9, #967 M1: an update writes only what the file changes; a value set by hand stays, and a
        file that changes it too is refused with its field. The prior value is read from the engine document."""
        company = "ERP013 Live Updates"
        _company(company, "E13L")
        _masters(company, "E13L", accounts=1)
        customer = frappe.db.get_value("Customer", {"customer_name": "E13L Buyer One"})
        first = [{"customer_code": "E13LC1", "customer_name": "E13L Buyer One", "tax_id": "E13L-TAX-1"}]
        frappe.set_user(USER)
        self.assertEqual(_apply(company, _source(company, "E13L-u1", {"Customer": first}))["status"], "applied")
        frappe.set_user("Administrator")
        frappe.db.set_value("Customer", customer, "tax_id", "E13L-BY-HAND")  # edited by hand in the engine
        if not frappe.db.exists("Customer Group", "E13L Hand Group"):
            frappe.get_doc({"doctype": "Customer Group", "customer_group_name": "E13L Hand Group", "is_group": 0,
                            "parent_customer_group": frappe.db.get_value("Customer Group", {"is_group": 1})}
                           ).insert(ignore_permissions=True)
        frappe.db.set_value("Customer", customer, "customer_group", "E13L Hand Group")  # never given by the import
        frappe.db.commit()
        # The same file again (the reviewer's case): nothing it gives changed, so the value set by hand stays.
        frappe.set_user(USER)
        self.assertEqual(_apply(company, _source(company, "E13L-u2", {"Customer": first}))["status"], "applied")
        frappe.set_user("Administrator")
        before, after = frappe.db.sql("SELECT before_json, after_json FROM ce_import_master_changes "
                                      "WHERE batch_id='E13L-u2'")[0]
        self.assertEqual((json.loads(before)["tax_id"], json.loads(after)["tax_id"]), ("E13L-BY-HAND", "E13L-BY-HAND"))
        self.assertEqual(frappe.db.get_value("Customer", customer, "tax_id"), "E13L-BY-HAND")
        self.assertEqual(frappe.db.get_value("Customer", customer, "customer_group"), "E13L Hand Group",
                         "a field the import never gave is left as set by hand")
        # A file that changes the field set by hand: refused with the field, nothing written.
        second = [{"customer_code": "E13LC1", "customer_name": "E13L Buyer One", "tax_id": "E13L-TAX-2"}]
        error = self._refused(company, "E13L-u2b", {"Customer": second})
        self.assertEqual((error.code, error.where), ("IMP-HAND-CHANGED", {"list": "Customer", "rows": [1],
                                                                          "field": "tax_id"}))
        self.assertEqual(frappe.db.get_value("Customer", customer, "tax_id"), "E13L-BY-HAND")
        # An account moved by hand: the audit shows the engine's parent, and the parent stays where it was moved.
        account = frappe.db.get_value("Account", {"company": company, "account_number": "E13L4000"})
        equity = frappe.db.get_value("Account", account, "parent_account")
        hand = frappe.get_doc({"doctype": "Account", "account_name": "E13L Hand Parent", "is_group": 1,
                               "company": company, "parent_account": equity}).insert(ignore_permissions=True)
        moved = frappe.get_doc("Account", account)
        moved.parent_account = hand.name
        moved.save(ignore_permissions=True)
        frappe.db.commit()
        again = [{"account_number": "E13L4000", "account_name": "E13L Equity 0", "account_type": "Other",
                  "parent_account": "Equity"}]
        frappe.set_user(USER)
        self.assertEqual(_apply(company, _source(company, "E13L-a1", {"Account": again}))["status"], "applied")
        frappe.set_user("Administrator")
        account_before = json.loads(frappe.db.sql(
            "SELECT before_json FROM ce_import_master_changes WHERE batch_id='E13L-a1'")[0][0])
        print("ERP013-EVIDENCE test_13 account before", account_before, "parent now",
              frappe.db.get_value("Account", account, "parent_account"))
        self.assertEqual(account_before["parent_account"], hand.name)
        self.assertEqual(account_before["account_type"], "Other")
        self.assertEqual(frappe.db.get_value("Account", account, "parent_account"), hand.name, "not moved back")
        # Back to the import's value by hand, then a file that clears it: cleared in the engine too.
        frappe.db.set_value("Customer", customer, "tax_id", "E13L-TAX-1")
        frappe.db.commit()
        third = [{"customer_code": "E13LC1", "customer_name": "E13L Buyer One", "tax_id": ""}]
        frappe.set_user(USER)
        self.assertEqual(_apply(company, _source(company, "E13L-u3", {"Customer": third}))["status"], "applied")
        frappe.set_user("Administrator")
        cleared = frappe.db.get_value("Customer", customer, "tax_id")
        print("ERP013-EVIDENCE test_13 audit before", json.loads(before), "cleared", repr(cleared))
        self.assertIn(cleared, (None, ""))

    def test_14_twins_confirmed_customers_in_suppliers_and_renames_refused(self):
        """B2 item 9 (Q-946 kept); #952 M4 (Q-556, both founders): the second of two confirmed customers with one name
        is let in; suppliers with one name, a third customer of that name and a rename onto a held name are refused."""
        company = "ERP013 Live Twins"
        _company(company, "E13M")
        cases = {
            "latin_and_cyrillic_code": {"Customer": [{"customer_code": "E13MC1", "customer_name": "E13M Latin"},
                                                     {"customer_code": "E13M\u04211", "customer_name": "E13M Cyrillic"}]},
            "account_names_in_two_cases": {"Account": [{"account_name": "E13M Cash", "account_type": "Other",
                                                        "parent_account": "Equity"},
                                                       {"account_name": "e13m cash", "account_type": "Other",
                                                        "parent_account": "Equity"}]},
        }
        seen = {}
        for label, datasets in cases.items():
            frappe.set_user(USER)
            try:
                seen[label] = _apply(company, _source(company, f"E13M-{label}", datasets))["status"]
            except Exception as exc:
                seen[label] = (getattr(exc, "code", type(exc).__name__), getattr(exc, "where", None))
            finally:
                frappe.set_user("Administrator")
        # Eldon 38 (#941): the same name under two codes, shown and confirmed by the owner, then applied.
        from change_engine.importer import OpeningImporter

        for label, datasets in {
            "same_name_customers": {"Customer": [{"customer_code": "E13MC5", "customer_name": "E13M Same Name"},
                                                 {"customer_code": "E13MC6", "customer_name": "E13M Same Name"}]},
            "same_name_items": {"Item": [{"item_code": "E13M-SKU-1", "item_name": "E13M Same Goods"},
                                         {"item_code": "E13M-SKU-2", "item_name": "E13M Same Goods"}]},
            "same_name_suppliers": {"Supplier": [{"supplier_code": "E13MS1", "supplier_name": "E13M Same Vendor"},
                                                 {"supplier_code": "E13MS2", "supplier_name": "E13M Same Vendor"}]},
        }.items():
            source = _source(company, f"E13M-{label}", datasets)
            frappe.set_user(USER)
            try:
                importer = OpeningImporter(_backend(company))
                shown = importer.preview(source)
                importer.confirm(source, confirmed_by=USER, plan_hash=shown["plan_hash"],
                                 owner_confirmed_distinct=[g["id"] for g in shown["name_groups"]])
                seen[label] = _apply(company, source)["status"]
            except Exception as exc:
                seen[label] = (getattr(exc, "code", type(exc).__name__), getattr(exc, "where", None))
            finally:
                frappe.set_user("Administrator")
        # A third customer of that name, never shown beside the first two, and a rename onto a held name: refused.
        for label, datasets in {
            "third_same_name": {"Customer": [{"customer_code": "E13MC7", "customer_name": "E13M Same Name"}]},
            "rename_onto_held": {"Customer": [{"customer_code": "E13MC1", "customer_name": "E13M Cyrillic"}]},
        }.items():
            error = self._refused(company, f"E13M-{label}", datasets)
            seen[label] = (error.code, error.where)
        customers = frappe.db.count("Customer", {"customer_name": ["like", "E13M %"]})
        twins = frappe.get_all("Customer", filters={"customer_name": "E13M Same Name"}, fields=["name", "customer_details"],
                               order_by="customer_details")
        same_items = frappe.db.count("Item", {"item_name": "E13M Same Goods"})
        suppliers = frappe.db.count("Supplier", {"supplier_name": "E13M Same Vendor"})
        accounts = frappe.db.count("Account", {"company": company, "account_name": ["like", "e13m cash"]})
        print("ERP013-EVIDENCE test_14", seen, "customers", customers, "twins", twins, "accounts", accounts,
              "items", same_items, "suppliers", suppliers)
        self.assertEqual(seen["latin_and_cyrillic_code"], "applied")
        self.assertEqual(seen["same_name_customers"], "applied")
        self.assertEqual(customers, 4, "Latin, Cyrillic and the two confirmed customers with one name")
        self.assertEqual([t["customer_details"] for t in twins], ["E13MC5", "E13MC6"], "our code on each card")
        self.assertNotEqual(twins[0]["name"], twins[1]["name"])
        self.assertEqual((seen["same_name_items"], same_items), ("applied", 2))
        self.assertEqual((seen["same_name_suppliers"], suppliers), (("IMP-DUPLICATE", {
            "list": "Supplier", "rows": [2], "field": "supplier_name"}), 0), "all or nothing")
        self.assertEqual(seen["third_same_name"], ("IMP-DUPLICATE", {"list": "Customer", "rows": [1],
                                                                      "field": "customer_name"}))
        self.assertEqual(seen["rename_onto_held"], ("IMP-DUPLICATE", {"list": "Customer", "rows": [1],
                                                                       "field": "customer_name"}))
        self.assertEqual(frappe.db.get_value("Customer", {"customer_details": "E13MC1"}, "customer_name"), "E13M Latin")
        self.assertIn(seen["account_names_in_two_cases"], ("applied", ("IMP-DUPLICATE", {"list": "Account", "rows": [2],
                                                                                          "not_named": ["field"]})))
        self.assertEqual(accounts, 2 if seen["account_names_in_two_cases"] == "applied" else 0, "all or nothing")


    def test_15_eldons_points_on_the_engine(self):
        """#952 M1 to M4 and Low 4, #967 Eldon M2: what only the engine can show."""
        from change_engine.importer import OpeningImporter, live, live_post

        company = "ERP013 Live Switch On"
        _company(company, "E13N")
        _masters(company, "E13N", accounts=1)
        frappe.set_user(USER)
        importer = OpeningImporter(_backend(company))
        frappe.set_user("Administrator")
        # M1: the stock ledger keeps `cint(float_precision) or 2` (stock_ledger.py:792); the preview refuses 12.345.
        site_places = frappe.db.get_default("float_precision")
        field_places = frappe.new_doc("Stock Reconciliation Item").precision("qty")
        stock = {"Stock": [{"item_code": "E13N-SKU-000", "warehouse": "E13N Main", "qty": "12.345", "amount": "123.45"}],
                 "TrialBalance": [{"account": "E13N3", "account_type": "Stock", "debit": "123.45", "credit": "0"},
                                  {"account": "E13N4000", "account_type": "Other", "debit": "0", "credit": "123.45"}]}
        frappe.set_user(USER)
        shown = importer.preview(_source(company, "E13N-qty", stock))
        frappe.set_user("Administrator")
        print("ERP013-EVIDENCE test_15 M1 float_precision", repr(site_places), "field", field_places,
              "places", live_post._qty_places(field_places, site_places), shown["errors"])
        self.assertEqual(live_post._qty_places(field_places, site_places), min(field_places, int(site_places or 0) or 2))
        self.assertEqual((shown["errors"][0]["code"], shown["errors"][0]["where"]),
                         ("IMP-NUMBER", {"list": "Stock", "rows": [1], "field": "qty"}))
        # M2: an income account in the trial balance, read in the books before anything is submitted.
        pnl = {"Account": [{"account_number": "E13N9", "account_name": "E13N Sales", "account_type": "Other",
                            "parent_account": "Direct Income"}],
               "TrialBalance": [{"account": "E13N9", "account_type": "Other", "debit": "5.00", "credit": "0"},
                                {"account": "E13N4000", "account_type": "Other", "debit": "0", "credit": "5.00"}]}
        error = self._refused(company, "E13N-pnl", pnl)
        print("ERP013-EVIDENCE test_15 M2", error.code, error.where, _vouchers(company))
        self.assertEqual((error.code, error.where), ("IMP-OPENING-PNL", {"list": "TrialBalance", "rows": [1],
                                                                         "field": "account"}))
        self.assertEqual(sum(_vouchers(company).values()), 0)
        self.assertFalse(frappe.db.exists("Account", {"company": company, "account_number": "E13N9"}), "rolled back")
        # M3: the engine's refusal is kept for the operator in the site's own log file, after the rollback.
        path = os.path.abspath(frappe.get_site_path("logs", live.OPERATOR_LOG))
        twins = {"Account": [{"account_name": "E13N Cash", "account_type": "Other", "parent_account": "Equity"},
                             {"account_name": "e13n cash", "account_type": "Other", "parent_account": "Equity"}]}
        error = self._refused(company, "E13N-twins", twins)
        with open(path, encoding="utf-8") as handle:
            last = handle.read().splitlines()[-1]
        record = json.loads(last.split(" ", 2)[2])
        print("ERP013-EVIDENCE test_15 M3", error.code, error.where, path, record["error"], len(record["text"]))
        self.assertEqual((error.code, record["batch"], record["list"], record["rows"]),
                         ("IMP-DUPLICATE", "E13N-twins", "Account", [2]))
        self.assertTrue(record["text"] and record["text"] not in json.dumps(error.to_dict()))
        # Low 4: an item name the engine stores otherwise (its HTML cleaning, document.py:2849-2889) is refused.
        error = self._refused(company, "E13N-html", {"Item": [{"item_code": "E13N-SKU-H",
                                                               "item_name": "E13N <script>x</script> Goods"}]})
        print("ERP013-EVIDENCE test_15 Low 4", error.code, error.where)
        self.assertEqual((error.code, error.where), ("IMP-STORED-DIFFERENT", {"list": "Item", "rows": [1],
                                                                              "field": "item_name"}))
        self.assertFalse(frappe.db.exists("Item", "E13N-SKU-H"))
        # #967 Eldon M2: the engine's own spelling of a link and the name it fills in are never "changed by hand".
        group = _erp037._leaf("Customer Group")
        if not frappe.db.exists("Customer Group", "E13N Retail"):
            frappe.get_doc({"doctype": "Customer Group", "customer_group_name": "E13N Retail", "is_group": 0,
                            "parent_customer_group": frappe.db.get_value("Customer Group", group,
                                                                         "parent_customer_group")}
                           ).insert(ignore_permissions=True)
            frappe.db.commit()
        steps = [("E13N-g1", {"Customer": [{"customer_code": "E13NC8", "customer_name": "E13N Spelled",
                                            "customer_group": group.lower()}],
                              "Item": [{"item_code": "E13N-SKU-N"}]}),
                 ("E13N-g2", {"Customer": [{"customer_code": "E13NC8", "customer_name": "E13N Spelled",
                                            "customer_group": "E13N Retail"}],
                              "Item": [{"item_code": "E13N-SKU-N", "item_name": "E13N Named Goods"}]})]
        results = []
        for batch_id, datasets in steps:
            frappe.set_user(USER)
            try:
                results.append(_apply(company, _source(company, batch_id, datasets))["status"])
            except Exception as exc:
                results.append((getattr(exc, "code", type(exc).__name__), getattr(exc, "where", None)))
            finally:
                frappe.set_user("Administrator")
        spelled = frappe.db.get_value("Customer", {"customer_details": "E13NC8"}, "customer_group")
        print("ERP013-EVIDENCE test_15 Eldon M2", group, results, spelled, frappe.db.get_value("Item", "E13N-SKU-N",
                                                                                              "item_name"))
        self.assertEqual(results, ["applied", "applied"])
        self.assertEqual(spelled, "E13N Retail")
        self.assertEqual(frappe.db.get_value("Item", "E13N-SKU-N", "item_name"), "E13N Named Goods")
        # M4: two confirmed customers with one name, each with its own receivable, on its own party.
        datasets = {"Customer": [{"customer_code": "E13NC5", "customer_name": "E13N Same Buyer"},
                                 {"customer_code": "E13NC6", "customer_name": "E13N Same Buyer"}],
                    "TrialBalance": [{"account": "E13N1", "account_type": "Receivable", "debit": "30.00", "credit": "0"},
                                     {"account": "E13N4000", "account_type": "Other", "debit": "0", "credit": "30.00"}],
                    "AR": [{"customer": "E13NC5", "amount": "10.00", "due_date": "2026-03-31"}, {"customer": "E13NC6", "amount": "20.00", "due_date": "2026-03-31"}]}
        source = _source(company, "E13N-twins-ar", datasets)
        frappe.set_user(USER)
        try:
            importer = OpeningImporter(_backend(company))
            shown = importer.preview(source)
            importer.confirm(source, confirmed_by=USER, plan_hash=shown["plan_hash"],
                             owner_confirmed_distinct=[g["id"] for g in shown["name_groups"]])
            result = _apply(company, source)["status"]
        finally:
            frappe.set_user("Administrator")
        parties = {c["customer_details"]: c["name"] for c in frappe.get_all(
            "Customer", filters={"customer_name": "E13N Same Buyer"}, fields=["name", "customer_details"])}
        invoices = {r[0]: Decimal(r[1]) for r in frappe.db.sql(
            "SELECT customer, CAST(grand_total AS CHAR) FROM `tabSales Invoice` WHERE company=%s AND docstatus=1",
            (company,))}
        print("ERP013-EVIDENCE test_15 M4", result, parties, invoices)
        self.assertEqual(result, "applied")
        self.assertEqual(invoices, {parties["E13NC5"]: Decimal("10.00"), parties["E13NC6"]: Decimal("20.00")})


if __name__ == "__main__":
    unittest.main()
