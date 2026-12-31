"""ERP-013 on a real pinned bench: point 5 of the switch-on list (importer/README.md), two connections at once.

An opening entered by hand in the same seconds as an import, in both orders, and two imports at once with the time
the second person waits before `IMP-BUSY` measured at two lock wait limits. The limit is set per database session on
the waiting connection only (`innodb_lock_wait_timeout`), so nothing of the site's configuration changes. Each side
runs on its own connection in its own thread (as test_04 of test_erp_013_live_bench.py); a side that must hold its
transaction open waits on an Event the test sets, never on a guess of time. Prints ERP013-EVIDENCE lines.
"""
from __future__ import annotations

import json
import os
import threading
import time
import unittest

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

from change_engine.tests import test_ce_sec_005_real_bench as _sec005
from change_engine.tests import test_erp_013_live_bench as _b

DATE = _b.DATE
HOLD = 3.0  # seconds one side keeps its transaction open after the other has started
GATE_LIMIT = 60  # a held side never waits longer than this for the test's release


class _Gate:
    """Hold one side at a point of its transaction until the test releases it."""

    def __init__(self):
        self.reached, self.release = threading.Event(), threading.Event()

    def hold(self):
        self.reached.set()
        self.release.wait(GATE_LIMIT)


def _backend(company, gate=None, at="claim"):
    """The live backend, held right after its opening claim (`claim`) or just before its commit (`commit`)."""
    from change_engine.importer.live import FrappeImportBackend

    class Held(FrappeImportBackend):
        def claim_opening(self, tenant_id, company_, batch_id):
            super().claim_opening(tenant_id, company_, batch_id)
            if gate and at == "claim":
                gate.hold()

        def _before_commit(self):
            super()._before_commit()
            if gate and at == "commit":
                gate.hold()

    return Held(lambda: {"user_id": _b.USER, "human": True, "tenant_id": _b.TENANT["id"], "companies": [company],
                         "capabilities": ["opening_import", "opening_import_confirm"]}, bench_evidence=True)


def _in_thread(fn, *, lock_wait=None, user=None):
    """Run `fn` on a connection of its own; returns (thread, box) where box gets the connection's id, result or
    error, seconds, and `ended` (time.monotonic() when `fn` returned)."""
    site, sites_path, box = frappe.local.site, os.getcwd(), {}

    def run():
        frappe.init(site=site, sites_path=sites_path)
        frappe.connect()
        try:
            box["connection"] = frappe.db.sql("SELECT CONNECTION_ID()")[0][0]
            frappe.set_user(user or "Administrator")
            if lock_wait is not None:  # this session only; the site and the server keep theirs
                frappe.db.sql("SET SESSION innodb_lock_wait_timeout = %s", (lock_wait,))
            started = time.monotonic()
            try:
                box["result"] = fn()
            except Exception as exc:  # judged by the test
                box["error"] = (getattr(exc, "code", type(exc).__name__), getattr(exc, "where", None))
            box["ended"] = time.monotonic()
            box["seconds"] = round(box["ended"] - started, 2)
        finally:
            frappe.destroy()

    thread = threading.Thread(target=run)
    thread.start()
    return thread, box


def _import(company, source, gate=None, at="claim"):
    """Preview, then apply (the apply alone is what the timed thread measures when it is the waiter)."""
    from change_engine.importer import OpeningImporter

    importer = OpeningImporter(_backend(company, gate, at))
    preview = importer.preview(source)
    assert preview["ok"], preview
    return lambda: importer.apply(source, confirmed_by=_b.USER, plan_hash=preview["plan_hash"])["status"]


def _hand_invoice(company, prefix, commit_gate=None):
    """An opening sales invoice entered by hand as a draft (the engine's own form would save the same)."""
    def save():
        doc = frappe.get_doc({"doctype": "Sales Invoice", "company": company, "is_opening": "Yes", "posting_date": DATE,
                              "due_date": DATE, "set_posting_time": 1,
                              "customer": frappe.db.get_value("Customer", {"customer_name": f"{prefix} Buyer Two"}),
                              "items": [{"item_name": "Opening", "description": "Opening", "qty": 1, "rate": 7,
                                         "uom": "Nos", "conversion_factor": 1,
                                         "income_account": frappe.get_all("Account", filters={
                                             "company": company, "account_type": "Temporary"}, pluck="name")[0]}]})
        doc.insert(ignore_permissions=True)
        if commit_gate:
            commit_gate.hold()  # the draft is saved, its transaction still open
        frappe.db.commit()
        return doc.name
    return save


class TestErp013BenchTwoConnections(_sec005.RealBenchTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        _b.bench_setup(cls)
        cls.tag = cls._run_tag[:4].upper()
        cls.default_wait = frappe.db.sql("SELECT @@GLOBAL.innodb_lock_wait_timeout, @@SESSION.innodb_lock_wait_timeout")[0]
        print("ERP013-EVIDENCE point5 the bench's lock wait limit (global, session)", cls.default_wait)

    def _company(self, letter):
        prefix = f"W{letter}{self.tag}"
        company = f"ERP013 Point5 {letter} {self.tag}"
        _b._company(company, prefix)
        _b._masters(company, prefix, accounts=2)
        return company, prefix

    def _source(self, company, prefix, batch, datasets=None):
        return _b._source(company, f"{prefix}-{batch}", datasets or {"TrialBalance": [
            {"account": f"{prefix}4000", "account_type": "Other", "debit": "10.00", "credit": "0"},
            {"account": f"{prefix}4001", "account_type": "Other", "debit": "0", "credit": "10.00"}]})

    def _counts(self, company):
        frappe.db.rollback()  # a fresh read view: what the other connections committed
        return {**_b._vouchers(company),
                "hand drafts": frappe.db.count("Sales Invoice", {"company": company, "is_opening": "Yes", "docstatus": 0})}

    @staticmethod
    def _busy_lines(path, batch_id):
        """Operator log lines for this batch that say no failure row was tried after IMP-BUSY (#1024 N3)."""
        if not os.path.exists(path):
            return 0
        with open(path, encoding="utf-8") as handle:
            records = [json.loads(line.split(" ", 2)[2]) for line in handle.read().splitlines() if batch_id in line]
        return sum(r.get("batch") == batch_id and r.get("text") == "busy: failure row not tried" for r in records)

    @staticmethod
    def _row_lock_waits():
        """The engine's own count of row lock waits in progress (a status variable; no PROCESS privilege needed)."""
        return int(frappe.db.sql("SHOW GLOBAL STATUS LIKE 'Innodb_row_lock_current_waits'")[0][1])

    def test_01_an_opening_entered_by_hand_while_the_import_runs_waits_for_its_commit(self):
        """#967: the import's locking reads hold what they read; a hand opening of another kind waits, then saves.
        The wait is shown by the database, not by time alone: while the import is held at its claim (on a Python
        event, not a lock), the database counts a row lock wait and the hand connection sits inside a statement
        (its own row of PROCESSLIST; the site's user sees its own sessions); the hand save returns only after the
        release. The seconds stay as evidence."""
        company, prefix = self._company("A")
        gate = _Gate()
        frappe.set_user(_b.USER)
        apply = _import(company, self._source(company, prefix, "opening"), gate, "claim")
        frappe.set_user("Administrator")
        importer, imported = _in_thread(apply, user=_b.USER)
        self.assertTrue(gate.reached.wait(GATE_LIMIT), "the import reached its claim")
        frappe.db.rollback()
        idle = self._row_lock_waits()
        hand, by_hand = _in_thread(_hand_invoice(company, prefix))
        time.sleep(HOLD)
        waits = self._row_lock_waits()
        statement = frappe.db.sql("SELECT COMMAND, TIME, STATE, LEFT(INFO, 80) FROM information_schema.PROCESSLIST "
                                  "WHERE ID=%s", (by_hand.get("connection"),))
        open_at_release = not ({"result", "error"} & by_hand.keys())
        released = time.monotonic()
        gate.release.set()
        importer.join(GATE_LIMIT)
        hand.join(GATE_LIMIT)
        counts = self._counts(company)
        print("ERP013-EVIDENCE point5 hand opening during the import (import, hand, books)", imported, by_hand, counts)
        print("ERP013-EVIDENCE point5 while the import held its claim (row lock waits before, during; hand "
              "connection's statement; hand still open)", idle, waits, statement, open_at_release)
        self.assertFalse(importer.is_alive() or hand.is_alive(), "both sides ended")
        self.assertEqual(imported.get("result"), "applied", imported)
        self.assertIn("result", by_hand, by_hand)
        self.assertTrue(open_at_release, "the hand opening had not returned while the import held its claim")
        self.assertGreaterEqual(waits, 1, "the database counted a row lock wait while the import held its claim")
        self.assertTrue(statement and statement[0][0] == "Query" and statement[0][3],
                        f"the hand connection sat inside a statement: {statement}")
        self.assertGreater(by_hand["ended"], released, "the hand opening returned only after the import's release")
        self.assertGreaterEqual(by_hand["seconds"], HOLD - 0.5, "the hand opening waited for the import's commit")
        self.assertEqual((counts["Journal Entry"], counts["hand drafts"]), (1, 1), "the lock orders; the books hold both")

    def test_02_an_opening_entered_by_hand_first_and_still_open_is_seen_when_it_commits(self):
        """The reverse order: the import's locking read waits for the uncommitted hand opening, then refuses."""
        company, prefix = self._company("B")
        gate = _Gate()
        hand, by_hand = _in_thread(_hand_invoice(company, prefix, gate))
        self.assertTrue(gate.reached.wait(GATE_LIMIT), "the hand opening is saved, not committed")
        frappe.set_user(_b.USER)
        apply = _import(company, self._source(company, prefix, "opening"))
        frappe.set_user("Administrator")
        importer, imported = _in_thread(apply, user=_b.USER)
        time.sleep(HOLD)
        gate.release.set()
        hand.join(GATE_LIMIT)
        importer.join(GATE_LIMIT)
        counts = self._counts(company)
        print("ERP013-EVIDENCE point5 hand opening first (import, hand, books)", imported, by_hand, counts)
        self.assertEqual(imported.get("error"), ("IMP-OPENING-MANUAL", None), imported)
        self.assertGreaterEqual(imported["seconds"], HOLD - 0.5, "the import's locking read waited for the commit")
        self.assertEqual((counts["Journal Entry"], counts["hand drafts"]), (0, 1))

    def test_03_the_same_kind_of_document_at_once_never_books_half(self):
        """Both sides write sales invoices. Shown: the opening books whole or not at all, and the hand draft is in the
        books exactly when its save returned. Not shown: the lock (a run without it could pass this test; test_01 and
        test_02 show it), who waits, or which side the database picks to fail."""
        company, prefix = self._company("C")
        gate = _Gate()
        datasets = {"TrialBalance": [{"account": f"{prefix}1", "account_type": "Receivable", "debit": "10.00",
                                      "credit": "0"},
                                     {"account": f"{prefix}4000", "account_type": "Other", "debit": "0",
                                      "credit": "10.00"}],
                    "AR": [{"customer": f"{prefix}C1", "amount": "10.00", "due_date": "2026-03-31"}]}
        frappe.set_user(_b.USER)
        apply = _import(company, self._source(company, prefix, "opening", datasets), gate, "commit")
        frappe.set_user("Administrator")
        importer, imported = _in_thread(apply, user=_b.USER)
        self.assertTrue(gate.reached.wait(GATE_LIMIT))
        hand, by_hand = _in_thread(_hand_invoice(company, prefix))
        time.sleep(HOLD)
        gate.release.set()
        importer.join(GATE_LIMIT)
        hand.join(GATE_LIMIT)
        counts = self._counts(company)
        print("ERP013-EVIDENCE point5 same kind at once (import, hand, books)", imported, by_hand, counts)
        posted = frappe.db.count("Sales Invoice", {"company": company, "docstatus": 1})
        if imported.get("result") == "applied":
            self.assertEqual((posted, counts["Journal Entry"]), (1, 1), "the opening booked whole")
        else:
            self.assertIn(imported.get("error", ("",))[0], ("IMP-BUSY", "IMP-OPENING-MANUAL"), imported)
            self.assertEqual((posted, counts["Journal Entry"]), (0, 0), "nothing of the opening is booked")
        self.assertFalse(importer.is_alive() or hand.is_alive(), "both sides ended")
        self.assertEqual(len({"result", "error"} & by_hand.keys()), 1, by_hand)
        self.assertEqual(counts["hand drafts"], 1 if "result" in by_hand else 0,
                         "the hand draft is in the books exactly when its save returned")

    def test_04_two_imports_at_once_the_second_waits_one_or_two_lock_waits_before_imp_busy(self):
        """#1024 N3: one wait for a new batch; two for a resent batch already booked (the exact-retry read waits
        first). Measured at two limits, set on the waiting session only."""
        from change_engine.importer import live

        holder, holder_prefix = self._company("D")
        waiter, prefix = self._company("E")
        booked = self._source(waiter, prefix, "booked", {"TrialBalance": [
            {"account": f"{prefix}4000", "account_type": "Other", "debit": "3.00", "credit": "0"},
            {"account": f"{prefix}4001", "account_type": "Other", "debit": "0", "credit": "3.00"}]})
        frappe.set_user(_b.USER)
        self.assertEqual(_import(waiter, booked)(), "applied")
        frappe.set_user("Administrator")
        log_path = os.path.abspath(frappe.get_site_path("logs", live.OPERATOR_LOG))
        seen = {}
        for limit in (2, 4):
            for case in ("new batch", "booked batch resent"):
                gate = _Gate()
                frappe.set_user(_b.USER)
                hold = _import(holder, _b._source(holder, f"{holder_prefix}-m{limit}{case[0]}", {"Customer": [
                    {"customer_code": f"{holder_prefix}H{limit}{case[0]}", "customer_name": f"{holder_prefix} H{limit}{case[0]}"}]}),
                               gate, "commit")
                source = booked if case.startswith("booked") else _b._source(
                    waiter, f"{prefix}-n{limit}", {"Customer": [{"customer_code": f"{prefix}N{limit}",
                                                                 "customer_name": f"{prefix} N{limit}"}]})
                wait = _import(waiter, source)
                frappe.set_user("Administrator")
                lines_before = self._busy_lines(log_path, source["batch_id"])
                first, held = _in_thread(hold, user=_b.USER)
                self.assertTrue(gate.reached.wait(GATE_LIMIT), "the first import holds the lock row")
                second, waited = _in_thread(wait, lock_wait=limit, user=_b.USER)
                second.join(GATE_LIMIT)
                gate.release.set()
                first.join(GATE_LIMIT)
                frappe.db.rollback()
                rows = frappe.db.sql("SELECT COUNT(*) FROM ce_import_failures WHERE batch_id=%s", (source["batch_id"],))[0][0]
                busy = self._busy_lines(log_path, source["batch_id"]) - lines_before
                seen[(limit, case)] = (waited, held.get("result"), rows, busy)
        print("ERP013-EVIDENCE point5 two imports (limit, case): (waiter, holder, failure rows, busy log lines)", seen)
        for (limit, case), (waited, held, rows, busy) in seen.items():
            waits = 2 if case.startswith("booked") else 1
            self.assertEqual(waited.get("error"), ("IMP-BUSY", None), (limit, case))
            self.assertGreaterEqual(waited["seconds"], waits * limit - 0.2, (limit, case))
            self.assertLess(waited["seconds"], waits * limit + 1.5, (limit, case, "no third wait"))
            self.assertEqual(held, "applied", "the first import is not disturbed")
            self.assertEqual((rows, busy), (0, 1), "N3: no failure row is tried after IMP-BUSY; the log says so")


if __name__ == "__main__":
    unittest.main()
