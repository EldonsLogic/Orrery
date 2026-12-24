"""ERP-013 slice B on a real pinned bench: one opening, all or nothing, through the engine's own documents.

Runs inside the engine container (RealBenchTestCase; skipped offline). It needs `services/` on the path,
which the engine image does not ship (see the result of slice B). Each company gets one opening claim, so
each test uses a company of its own; the companies and their documents stay on the throwaway site.
Prints the evidence lines (writes per transaction, vouchers, queue lengths) for the session log.
"""
from __future__ import annotations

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

        def _run(self, query, values=()):
            started = time.monotonic()
            super()._run(query, values)
            if "ce_import_lock" in query:
                _Writes.lock_waits.append(time.monotonic() - started)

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


class TestErp013LiveBench(_sec005.RealBenchTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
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
            "AR": [{"customer": "E13AC1", "amount": "600.00"}, {"customer": "E13AC2", "amount": "400.00"}],
            "AP": [{"supplier": "E13AS1", "amount": "400.00"}],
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
            "AR": [{"customer": "E13CC1", "amount": "50.00"}],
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
            "AR": [{"customer": "E13DC1", "amount": "70.00"}]}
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
            {"AR": [{"customer": "E13FC1", "amount": "10.00"}, {"customer": "E13FC2", "amount": "20.00"}]}]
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
            "AR": [{"customer": "E13GC1", "amount": "70.00"}]}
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


if __name__ == "__main__":
    unittest.main()
