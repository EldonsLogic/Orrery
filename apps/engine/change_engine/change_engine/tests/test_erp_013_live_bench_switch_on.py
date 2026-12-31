"""ERP-013 on a real pinned bench: point 4 of the switch-on list (importer/README.md), what was offline only so far.

Runs inside the engine container like test_erp_013_live_bench.py (its helpers are reused; RealBenchTestCase skips
offline and fails under CE_SEC_005_REAL_BENCH=1 without a bench). Every company, code and batch carries the run tag,
so a kept site can run the class again. Prints ERP013-EVIDENCE lines for the session log. The last test moves the
importer's state tables aside and puts them back; run_erp_013_bench.py runs this module last.
"""
from __future__ import annotations

import contextlib
import http.client
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
from decimal import Decimal

try:
    import frappe  # type: ignore[import-not-found]
except ImportError:
    frappe = None

from change_engine.tests import test_ce_sec_005_real_bench as _sec005
from change_engine.tests import test_erp_013_live_bench as _b
from change_engine.tests import test_erp_037_branded_real_bench as _erp037

DATE = _b.DATE


def _tb(prefix, amount="10.00"):
    """A trial balance that posts one journal entry only (two equity accounts of the masters batch)."""
    return [{"account": f"{prefix}4000", "account_type": "Other", "debit": amount, "credit": "0"},
            {"account": f"{prefix}4001", "account_type": "Other", "debit": "0", "credit": amount}]


def _engine_reason(batch_id):
    """The engine's own error the import kept for the operator for this batch, last line (#952 M3): (class, text)."""
    from change_engine.importer import live

    with open(frappe.get_site_path("logs", live.OPERATOR_LOG), encoding="utf-8") as handle:
        records = [json.loads(line.split(" ", 2)[2]) for line in handle.read().splitlines() if batch_id in line]
    record = [r for r in records if r.get("batch") == batch_id and "error" in r][-1]
    return record["error"], record["text"]


def _log_paths(site, log):
    """The 19 paths of #1045 L5 that might reach the operator log: plain, through other folders, with `..` written,
    encoded and doubly placed, and the folders themselves."""
    return [f"/logs/{log}", f"/{site}/logs/{log}", f"/sites/{site}/logs/{log}", f"/files/../logs/{log}",
            f"/files/%2e%2e/logs/{log}", f"/files/..%2flogs/{log}", f"/private/files/../../logs/{log}",
            f"/private/files/%2e%2e/%2e%2e/logs/{log}", f"/private/files/..%2f..%2flogs/{log}",
            f"/assets/../{site}/logs/{log}", f"/assets/%2e%2e/{site}/logs/{log}", f"/assets/../../logs/{log}",
            f"/api/method/../../logs/{log}", f"/api/resource/Customer/..%2f..%2flogs%2f{log}",
            f"/backups/../logs/{log}", f"/app/../logs/{log}", f"/{log}", "/logs/", f"/{site}/logs/"]


def _get(port, site, target, token=None, body=None):
    """One request sent as written (no client-side cleaning of `..`); a body makes it a form POST. (status, body)."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        conn.putrequest("POST" if body is not None else "GET", target, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", site)
        if token:
            conn.putheader("X-Internal-Token", os.environ.get("ENGINE_INTERNAL_TOKEN", ""))
            conn.putheader("Authorization", f"token {token[0]}:{token[1]}")
        if body is not None:
            conn.putheader("Content-Type", "application/x-www-form-urlencoded")
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def _free_ports(count):
    """`count` different free ports on 127.0.0.1: every socket stays open until all are chosen (#1226 read L-F)."""
    with contextlib.ExitStack() as stack:
        socks = [stack.enter_context(socket.socket()) for _ in range(count)]
        for sock in socks:
            sock.bind(("127.0.0.1", 0))
        return [sock.getsockname()[1] for sock in socks]


def _short(answer):
    """Status and the first 80 bytes of a body, for failure messages (#1226 read N1: never a whole body)."""
    return answer[0], answer[1][:80]


def _wait_for(port, what, proc, log):
    """Ping until 200 or 90 s; a process that ended or never answers fails the test (never a skip)."""
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            break
        with contextlib.suppress(OSError, http.client.HTTPException):
            if _get(port, frappe.local.site, "/api/method/ping")[0] == 200:
                return
        time.sleep(1)
    with open(log, encoding="utf-8", errors="replace") as handle:
        raise AssertionError(f"{what} did not answer on {port}: {handle.read()[-2000:]}")


@contextlib.contextmanager
def _headless_entry():
    """The headless image's entry as docker-compose.headless.yml starts it, on a free port on 127.0.0.1; stopped after."""
    from frappe.utils import get_bench_path

    bench = get_bench_path()
    env = {**os.environ, "GUNICORN_CMD_ARGS": "--config=python:change_engine.sec_021_rq_sinks"}  # as entrypoint.sh
    subprocess.run([os.path.join(bench, "env", "bin", "python"), "-m", "change_engine.api.route_guard"], cwd=bench,
                   env=env, check=True, capture_output=True, timeout=60)
    (port,), folder = _free_ports(1), tempfile.mkdtemp(prefix="erp013-headless-")
    log = os.path.join(folder, "gunicorn.log")
    with open(log, "wb") as out:
        proc = subprocess.Popen([os.path.join(bench, "env", "bin", "gunicorn"), f"--chdir={bench}/sites",
                                 f"--bind=127.0.0.1:{port}", "--threads=4", "--workers=2", "--worker-class=gthread",
                                 "--worker-tmp-dir=/dev/shm", "--timeout=120", "change_engine.wsgi:application"],
                                cwd=bench, env=env, stdout=out, stderr=subprocess.STDOUT)
    try:
        _wait_for(port, "the headless entry", proc, log)
        yield port
    finally:
        proc.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=30)
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)
        shutil.rmtree(folder, ignore_errors=True)


NGINX_CONF = """worker_processes 1;
pid {folder}/nginx.pid;
error_log {folder}/error.log;
events {{ worker_connections 64; }}
http {{
    access_log {folder}/access.log;
    client_body_temp_path {folder}/body;
    proxy_temp_path {folder}/proxy;
    fastcgi_temp_path {folder}/fastcgi;
    uwsgi_temp_path {folder}/uwsgi;
    scgi_temp_path {folder}/scgi;
    server {{
        listen 127.0.0.1:{raw};
        location / {{ proxy_pass http://127.0.0.1:{upstream}; proxy_set_header Host $host; }}
    }}
    server {{
        listen 127.0.0.1:{resolved};
        location / {{ proxy_pass http://127.0.0.1:{upstream}/; proxy_set_header Host $host; }}
    }}
}}
"""


@contextlib.contextmanager
def _nginx(upstream):
    """nginx of the base image in front of `upstream`: one port sends the path as written, one the resolved path."""
    folder = tempfile.mkdtemp(prefix="erp013-nginx-")
    raw, resolved = _free_ports(2)
    conf = os.path.join(folder, "nginx.conf")
    with open(conf, "w", encoding="utf-8") as handle:
        handle.write(NGINX_CONF.format(folder=folder, raw=raw, resolved=resolved, upstream=upstream))
    log = os.path.join(folder, "error.log")
    proc = subprocess.Popen(["nginx", "-p", folder, "-e", log, "-c", conf, "-g", "daemon off;"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    try:
        open(log, "a").close()
        _wait_for(raw, "nginx (path as written)", proc, log)
        _wait_for(resolved, "nginx (path resolved)", proc, log)
        yield raw, resolved
    finally:
        proc.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=30)
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)
        shutil.rmtree(folder, ignore_errors=True)


class TestErp013BenchSwitchOn(_sec005.RealBenchTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        _b.bench_setup(cls)
        cls.tag = cls._run_tag[:4].upper()

    def _company(self, letter):
        """A company of its own with the masters batch of the old class (two customers, a supplier, an item)."""
        prefix = f"P{letter}{self.tag}"
        company = f"ERP013 Point4 {letter} {self.tag}"
        _b._company(company, prefix)
        _b._masters(company, prefix, accounts=2)
        return company, prefix

    def _apply(self, company, batch, datasets):
        frappe.set_user(_b.USER)
        try:
            return _b._apply(company, _b._source(company, f"{batch}-{self.tag}", datasets))["status"]
        except Exception as exc:  # judged by the caller
            return (getattr(exc, "code", type(exc).__name__), getattr(exc, "where", None))
        finally:
            frappe.set_user("Administrator")
            frappe.db.rollback()

    def test_01_draft_opening_stock_and_payment_entries_hold_the_company(self):
        """#967 Eldon M1: both doctypes carry "Is Opening"; a draft of either holds the company, and is kept."""
        seen = {}
        for letter, doctype in (("S", "Stock Entry"), ("Y", "Payment Entry")):
            company, prefix = self._company(letter)
            abbr = frappe.db.get_value("Company", company, "abbr")
            temporary = frappe.get_all("Account", filters={"company": company, "account_type": "Temporary"},
                                       pluck="name")[0]
            if doctype == "Stock Entry":
                draft = frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Receipt",
                                        "company": company, "is_opening": "Yes", "posting_date": DATE,
                                        "set_posting_time": 1,
                                        "items": [{"item_code": f"{prefix}-SKU-000", "t_warehouse": f"{prefix} Main - {abbr}",
                                                   "qty": 1, "basic_rate": 5, "expense_account": temporary}]})
            else:  # the engine keeps "Is Opening" on a payment only with advances booked apart (payment_entry.py:210-265)
                receivable = frappe.db.get_value("Account", {"company": company, "account_number": f"{prefix}1"})
                cash = frappe.get_all("Account", filters={"company": company, "account_type": "Cash", "is_group": 0},
                                      pluck="name")[0]
                advances = frappe.get_doc({"doctype": "Account", "account_name": f"{prefix} Advances Received",
                                           "company": company, "account_type": "Receivable", "parent_account":
                                           frappe.get_all("Account", filters={"company": company, "is_group": 1,
                                                                              "root_type": "Liability"},
                                                          pluck="name", order_by="lft desc", limit=1)[0]}
                                          ).insert(ignore_permissions=True).name
                frappe.db.set_value("Company", company, {"book_advance_payments_in_separate_party_account": 1,
                                                         "default_advance_received_account": advances})
                draft = frappe.get_doc({"doctype": "Payment Entry", "payment_type": "Receive", "company": company,
                                        "is_opening": "Yes", "posting_date": DATE, "party_type": "Customer",
                                        "party": frappe.db.get_value("Customer", {"customer_name": f"{prefix} Buyer One"}),
                                        "paid_from": receivable, "paid_to": cash, "paid_amount": 5,
                                        "received_amount": 5, "source_exchange_rate": 1, "target_exchange_rate": 1})
            draft.insert(ignore_permissions=True)
            frappe.db.commit()
            stored = frappe.db.get_value(doctype, draft.name, ["is_opening", "docstatus"])
            seen[doctype] = (stored, self._apply(company, f"{prefix}-opening", {"TrialBalance": _tb(prefix)}),
                             frappe.db.get_value(doctype, draft.name, "docstatus"), _b._vouchers(company)["Journal Entry"])
        print("ERP013-EVIDENCE point4 drafts (stored is_opening and docstatus, answer, draft after, journals)", seen)
        for doctype, (stored, answer, after, journals) in seen.items():
            self.assertEqual(tuple(stored), ("Yes", 0), doctype)
            self.assertEqual(answer, ("IMP-OPENING-MANUAL", None), doctype)
            self.assertEqual((after, journals), (0, 0), f"{doctype}: the draft is kept and nothing is posted")

    def test_02_stock_the_warehouse_held_before_the_opening_is_refused_and_nothing_posts(self):
        """#967 Eldon M3 on the engine, finding F1 closed: the engine's own check of an opening stock document
        (stock_reconciliation.py:1097-1144, any stock entry of the pair up to the opening's date and time) refused
        first, with IMP-WRITE and no row. The importer now reads the same in the books before any opening document is
        made: IMP-STOCK-HELD with the row and field. The answer and the all-or-nothing are asserted."""
        company, prefix = self._company("H")
        abbr = frappe.db.get_value("Company", company, "abbr")
        _erp037._ensure_fiscal_year("2025-12-15")
        receipt = frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": company,
                                  "posting_date": "2025-12-15", "set_posting_time": 1,
                                  "items": [{"item_code": f"{prefix}-SKU-000", "t_warehouse": f"{prefix} Main - {abbr}",
                                             "qty": 2, "basic_rate": 7}]})
        receipt.insert(ignore_permissions=True)
        receipt.submit()
        frappe.db.commit()
        datasets = {"TrialBalance": [{"account": f"{prefix}3", "account_type": "Stock", "debit": "30.00", "credit": "0"},
                                     {"account": f"{prefix}4000", "account_type": "Other", "debit": "0", "credit": "30.00"}],
                    "Stock": [{"item_code": f"{prefix}-SKU-000", "warehouse": f"{prefix} Main", "qty": "3",
                               "amount": "30.00"}]}
        answer = self._apply(company, f"{prefix}-opening", datasets)
        held = frappe.db.sql("SELECT CAST(SUM(actual_qty) AS CHAR), CAST(SUM(stock_value_difference) AS CHAR) FROM "
                             "`tabStock Ledger Entry` WHERE company=%s AND is_cancelled=0", (company,))[0]
        print("ERP013-EVIDENCE point4 held stock", answer, "ledger before (qty, value)", held, _b._vouchers(company))
        self.assertEqual(answer, ("IMP-STOCK-HELD", {"list": "Stock", "rows": [1], "field": "warehouse"}), "F1")
        self.assertEqual(sum(_b._vouchers(company).values()), 0, "no opening document of any kind")
        self.assertEqual(tuple(Decimal(v) for v in held), (Decimal("2"), Decimal("14")), "only the receipt is left")
        self.assertEqual(frappe.db.count("Stock Reconciliation", {"company": company}), 0)

    def test_03_the_sites_own_float_precision(self):
        """#952 M1: what the import allows equals what the engine keeps, at the site's own float precision.

        The setting offers blank and 2 to 9 (system_settings.json); with each, the stock ledger keeps at least 2
        places, so the preview's 2 is the rule and a 2-place quantity posts exactly. A value of 1 written directly
        (the form does not offer it) makes the engine keep 1 place: the posting guard refuses before anything posts.
        The items take a unit that allows fractions (Kg). A fraction on a whole-number unit (Nos, the site's default
        unit) was refused by the engine itself at posting with IMP-WRITE and no row (finding F2); the importer now
        reads the unit in the books first: IMP-WHOLE-UNIT with the row and field, before any opening document.
        """
        from change_engine.importer import live_post

        before = frappe.db.get_default("float_precision")
        unit = frappe.db.get_single_value("Stock Settings", "stock_uom")
        seen = {}

        def opening(letter, qty="1.25"):
            company, prefix = self._company(letter)
            datasets = {"TrialBalance": [{"account": f"{prefix}3", "account_type": "Stock", "debit": "5.00",
                                          "credit": "0"},
                                         {"account": f"{prefix}4000", "account_type": "Other", "debit": "0",
                                          "credit": "5.00"}],
                        "Stock": [{"item_code": f"{prefix}-SKU-000", "warehouse": f"{prefix} Main", "qty": qty,
                                   "amount": "5.00"}]}
            answer = self._apply(company, f"{prefix}-opening", datasets)
            kept = frappe.db.sql("SELECT CAST(qty_after_transaction AS CHAR) FROM `tabStock Ledger Entry` "
                                 "WHERE company=%s AND voucher_type='Stock Reconciliation' AND is_cancelled=0",
                                 (company,))
            written = answer != "applied" and answer[0] == "IMP-WRITE"  # a preview refusal writes no operator line
            reason = _engine_reason(f"{prefix}-opening-{self.tag}")[0] if written else None
            return answer, [r[0] for r in kept], frappe.db.get_value("Item", f"{prefix}-SKU-000", "stock_uom"), reason

        try:
            seen["Nos, site default"] = opening("U")
            frappe.db.set_single_value("Stock Settings", "stock_uom", "Kg")
            for letter, value in (("B", ""), ("T", "2"), ("N", "9"), ("O", "1")):
                frappe.db.set_default("float_precision", value)
                frappe.clear_cache()
                field = frappe.new_doc("Stock Reconciliation Item").precision("qty")
                places = live_post._qty_places(field, frappe.db.get_default("float_precision"))
                seen[value or "blank"] = (field, places, *opening(letter))
        finally:
            frappe.db.set_single_value("Stock Settings", "stock_uom", unit)
            frappe.db.set_default("float_precision", before)
            frappe.clear_cache()
            frappe.db.commit()
        print("ERP013-EVIDENCE point4 float precision (field places, ours, answer, ledger qty, unit, engine error); "
              "site value was",
              repr(before), seen)
        for value in ("blank", "2", "9"):
            field, places, answer, kept, uom, _ = seen[value]
            self.assertGreaterEqual(places, 2, value)
            self.assertEqual((answer, uom), ("applied", "Kg"), value)
            self.assertEqual([Decimal(q) for q in kept], [Decimal("1.25")], f"{value}: posted exactly")
        self.assertEqual(seen["1"][1:4], (1, ("IMP-NUMBER", {"list": "Stock", "rows": [1], "field": "qty"}), []))
        answer, kept, uom, error = seen["Nos, site default"]
        self.assertEqual((answer, kept, uom), (("IMP-WHOLE-UNIT", {"list": "Stock", "rows": [1], "field": "qty"}), [],
                                               "Nos"), "F2: refused with its row, nothing posted")
        self.assertIsNone(error, "our own refusal: no engine error was caught")

    def test_04_no_tax_is_added_to_an_opening_of_a_company_with_default_tax_templates(self):
        """#952 Low 2: the opening tool's flag. On the server the engine adds a template's tax to an invoice when a
        tax rule names the template and the accounts setting adds taxes from it (party.py:177,
        accounts_controller.py:1460-1477); a default template alone adds nothing on the server. Both are asserted on an
        ordinary sales invoice (no ordinary purchase invoice is tried). The opening invoices' template name is printed,
        not asserted (the GitHub run of 2026-12-28 showed they keep it, with 0 tax rows)."""
        company, prefix = self._company("X")
        tax = frappe.get_doc({"doctype": "Account", "account_name": f"{prefix} VAT", "company": company,
                              "account_type": "Tax", "parent_account": frappe.get_all("Account", filters={
                                  "company": company, "root_type": "Liability", "is_group": 1}, pluck="name",
                                  order_by="lft desc", limit=1)[0]}).insert(ignore_permissions=True).name
        templates = {}
        for doctype, row in (("Sales Taxes and Charges Template", {}),
                             ("Purchase Taxes and Charges Template", {"category": "Total", "add_deduct_tax": "Add"})):
            templates[doctype] = frappe.get_doc({
                "doctype": doctype, "title": f"{prefix} VAT 15", "company": company, "is_default": 1,
                "taxes": [{"charge_type": "On Net Total", "account_head": tax, "description": "VAT", "rate": 15, **row}]}
            ).insert(ignore_permissions=True).name
        setting = frappe.db.get_single_value("Accounts Settings", "add_taxes_from_taxes_and_charges_template")
        frappe.db.set_single_value("Accounts Settings", "add_taxes_from_taxes_and_charges_template", 1)
        frappe.db.commit()

        def control():  # an ordinary invoice of this company, saved as a draft and not kept
            doc = frappe.get_doc({"doctype": "Sales Invoice", "company": company, "posting_date": DATE,
                                  "due_date": DATE, "set_posting_time": 1,
                                  "customer": frappe.db.get_value("Customer", {"customer_name": f"{prefix} Buyer One"}),
                                  "items": [{"item_code": f"{prefix}-SKU-000", "qty": 1, "rate": 100}]})
            doc.insert(ignore_permissions=True)
            found = (doc.taxes_and_charges, str(doc.total_taxes_and_charges))
            frappe.db.rollback()
            return found

        try:
            default_only = control()
            for tax_type, field, doctype in (("Sales", "sales_tax_template", "Sales Taxes and Charges Template"),
                                             ("Purchase", "purchase_tax_template", "Purchase Taxes and Charges Template")):
                frappe.get_doc({"doctype": "Tax Rule", "tax_type": tax_type, "company": company, "priority": 1,
                                field: templates[doctype]}).insert(ignore_permissions=True)
            frappe.db.commit()
            with_rule = control()
            datasets = {"TrialBalance": [{"account": f"{prefix}1", "account_type": "Receivable", "debit": "100.00",
                                          "credit": "0"},
                                         {"account": f"{prefix}2", "account_type": "Payable", "debit": "0",
                                          "credit": "40.00"},
                                         {"account": f"{prefix}4000", "account_type": "Other", "debit": "0",
                                          "credit": "60.00"}],
                        "AR": [{"customer": f"{prefix}C1", "amount": "100.00", "due_date": "2026-03-31"}],
                        "AP": [{"supplier": f"{prefix}S1", "amount": "40.00", "due_date": "2026-03-31"}]}
            answer = self._apply(company, f"{prefix}-opening", datasets)
        finally:
            frappe.db.set_single_value("Accounts Settings", "add_taxes_from_taxes_and_charges_template", setting)
            frappe.db.commit()
        invoices = {d: [(r[0], Decimal(r[1]), Decimal(r[2])) for r in frappe.db.sql(
            f"SELECT taxes_and_charges, CAST(total_taxes_and_charges AS CHAR), CAST(grand_total AS CHAR) FROM `tab{d}` "
            "WHERE company=%s AND docstatus=1", (company,))] for d in ("Sales Invoice", "Purchase Invoice")}
        rows = frappe.db.sql("SELECT COUNT(*) FROM `tabSales Taxes and Charges` t JOIN `tabSales Invoice` s ON "
                             "s.name=t.parent WHERE s.company=%s", (company,))[0][0] + frappe.db.sql(
            "SELECT COUNT(*) FROM `tabPurchase Taxes and Charges` t JOIN `tabPurchase Invoice` p ON p.name=t.parent "
            "WHERE p.company=%s", (company,))[0][0]
        print("ERP013-EVIDENCE point4 tax (control: default template only, with a tax rule; answer, invoices, tax rows)",
              default_only, with_rule, answer, invoices, rows)
        self.assertEqual((default_only[0], Decimal(default_only[1])), (None, Decimal(0)),
                         "a default template alone adds nothing to an ordinary invoice on the server")
        self.assertEqual(Decimal(with_rule[1]), Decimal("15"), "the engine adds the template's tax to an ordinary invoice")
        self.assertEqual(answer, "applied")
        self.assertEqual([r[1:] for r in invoices["Sales Invoice"]], [(Decimal("0"), Decimal("100"))])
        self.assertEqual([r[1:] for r in invoices["Purchase Invoice"]], [(Decimal("0"), Decimal("40"))])
        self.assertEqual(rows, 0)

    def test_05_the_same_document_renames_in_capitals_or_accents_and_a_restore(self):
        """#1024 M1, N1 and N2 on the engine: the name read back must equal ours exactly; a restore keeps creation."""
        company, prefix = self._company("R")
        names = {"C3": f"{prefix} Alpha", "C4": f"{prefix} Cafe", "C5": f"{prefix} Gone", "C6": f"{prefix} Twin"}
        masters = {"Customer": [{"customer_code": f"{prefix}{code}", "customer_name": name}
                                for code, name in names.items()]}
        self.assertEqual(self._apply(company, f"{prefix}-m1", masters), "applied")

        def update(code, batch):  # an update of one customer (a new tax id), the file names it by its code
            return self._apply(company, f"{prefix}-{batch}", {"Customer": [
                {"customer_code": f"{prefix}{code}", "customer_name": names[code], "tax_id": f"{prefix}-{batch}"}]})

        def opening(code, batch):  # an opening line that names it
            return self._apply(company, f"{prefix}-{batch}", {
                "TrialBalance": [{"account": f"{prefix}1", "account_type": "Receivable", "debit": "5.00", "credit": "0"},
                                 {"account": f"{prefix}4000", "account_type": "Other", "debit": "0", "credit": "5.00"}],
                "AR": [{"customer": f"{prefix}{code}", "amount": "5.00", "due_date": "2026-03-31"}]})

        seen = {}
        for code, new in (("C3", f"{prefix} ALPHA"), ("C4", f"{prefix} Café")):
            frappe.rename_doc("Customer", names[code], new, force=True)
            frappe.db.commit()
            seen[code] = {"read back": frappe.db.get_value("Customer", names[code], "name"),
                          "update": update(code, f"u{code}"), "opening": opening(code, f"o{code}")}
            frappe.rename_doc("Customer", new, names[code], force=True)  # the way out: the old name back exactly
            frappe.db.commit()
            seen[code]["after the name is back"] = update(code, f"b{code}")
        kept = frappe.db.get_value("Customer", names["C5"], "creation")
        frappe.delete_doc("Customer", names["C5"], ignore_permissions=True)
        frappe.db.commit()
        seen["C5"] = {"deleted": update("C5", "dC5")}
        from frappe.core.doctype.deleted_document.deleted_document import restore

        restore(frappe.db.get_value("Deleted Document", {"deleted_doctype": "Customer", "deleted_name": names["C5"]}))
        frappe.db.commit()
        restored = frappe.db.get_value("Customer", names["C5"], "creation")
        seen["C5"].update({"creation kept": (str(kept), str(restored)), "restored": update("C5", "rC5")})
        frappe.delete_doc("Customer", names["C6"], ignore_permissions=True)
        frappe.get_doc({"doctype": "Customer", "customer_name": names["C6"], "customer_type": "Company",
                        "customer_group": _erp037._leaf("Customer Group"),
                        "territory": _erp037._leaf("Territory")}).insert(ignore_permissions=True)
        frappe.db.commit()
        seen["C6"] = {"replaced": update("C6", "xC6")}
        print("ERP013-EVIDENCE point4 same document", json.dumps(seen, ensure_ascii=False, default=str))
        changed = ("IMP-RECORD-CHANGED", {"list": "Customer", "rows": [1], "field": "customer_code"})
        for code, new in (("C3", f"{prefix} ALPHA"), ("C4", f"{prefix} Café")):
            self.assertEqual(seen[code]["read back"], new, "the books find the name whatever its capitals or accents")
            self.assertEqual(seen[code]["update"], changed, code)
            self.assertEqual(seen[code]["opening"], ("IMP-RECORD-CHANGED", {"list": "AR", "rows": [1],
                                                                            "field": "customer"}), code)
            self.assertEqual(seen[code]["after the name is back"], "applied", code)
        self.assertEqual(seen["C5"]["deleted"], changed)
        self.assertEqual(restored, kept, "N2: the restore puts the old creation back, to the microsecond")
        self.assertEqual(seen["C5"]["restored"], "applied")
        self.assertEqual(seen["C6"]["replaced"], changed)

    def _log_probe(self):
        """#1045 L5: a unique line in the site's operator log, a token of the test user and a customer to read back.
        Returns (marker, paths, key, secret, control name); the caller removes the customer and the token."""
        from change_engine.importer import live

        site, marker = frappe.local.site, f"erp013-marker-{self._run_tag}-{frappe.generate_hash(length=6)}"
        live.operator_log(frappe).info(json.dumps({"text": marker}))
        path = os.path.abspath(frappe.get_site_path("logs", live.OPERATOR_LOG))
        with open(path, encoding="utf-8") as handle:
            self.assertIn(marker, handle.read())
        user = frappe.get_doc("User", _b.USER)  # a token of the test user (synthetic, never printed)
        key, secret = frappe.generate_hash(length=15), frappe.generate_hash(length=15)
        user.api_key, user.api_secret = key, secret
        user.save(ignore_permissions=True)
        control = frappe.get_doc({"doctype": "Customer", "customer_name": f"{marker} Buyer", "customer_type": "Company",
                                  "customer_group": _erp037._leaf("Customer Group"),
                                  "territory": _erp037._leaf("Territory")}).insert(ignore_permissions=True)
        frappe.db.commit()
        return marker, _log_paths(site, live.OPERATOR_LOG), key, secret, control.name

    def _end_probe(self, control):
        frappe.delete_doc("Customer", control, ignore_permissions=True)
        frappe.db.set_value("User", _b.USER, "api_key", None)
        frappe.db.commit()

    def _probe_all(self, port, marker, paths, key, secret, control):
        """Ping, the signed customer read (the control: what the server does serve) and every path, both ways."""
        from urllib.parse import quote

        site = frappe.local.site
        ping = _get(port, site, "/api/method/ping")
        served = _get(port, site, f"/api/resource/Customer/{quote(control)}", token=(key, secret))
        answers = {(target, signed): _get(port, site, target, token=(key, secret) if signed else None)
                   for target in paths for signed in (False, True)}
        self.assertEqual(ping[0], 200, port)
        self.assertEqual(served[0], 200, f"{port}: the control is served")  # #1226 read L-E: not an echoed name
        self.assertIn(marker.encode(), served[1], f"{port}: the probe reads what the server does serve")
        self.assertEqual([t for t, (_, body) in answers.items() if marker.encode() in body], [], port)
        return ping, served, answers

    def test_06_the_web_server_does_not_serve_the_operator_log(self):
        """#1045 L5: a unique line in the site's operator log; no path the bench's web server (the dev image's
        gunicorn with the engine's own application) answers returns it, with or without the internal token and a user
        token. The engine's route guard (route_guard.py:80-122, a before_request hook) answers 404 to any path outside
        its allowlist or holding "..". The control: the same probe reads a customer through an allowed route. The
        headless entry and a proxy in front of it: tests 06b and 06c."""
        marker, paths, key, secret, control = self._log_probe()
        try:
            ping, served, answers = self._probe_all(int(os.environ.get("ENGINE_PORT", "8000")), marker, paths, key,
                                                    secret, control)
        finally:
            self._end_probe(control)
        print("ERP013-EVIDENCE point4 operator log over HTTP (dev server)", "ping", ping[0], "control", served[0],
              {f"{t} {'signed' if s else 'anonymous'}": code for (t, s), (code, _) in answers.items()})
        self.assertEqual({t: code for t, (code, _) in answers.items() if code != 404}, {}, "the route guard answers 404")

    def test_06b_the_headless_entry_does_not_serve_the_operator_log(self):
        """Switch-on point 4: the same probe against the headless image's entry, `change_engine.wsgi:application`,
        started here as docker-compose.headless.yml starts it (route guard check first, the same gunicorn settings,
        the SEC-021 config the entrypoint exports), on a free port on 127.0.0.1 inside the engine container. Every
        path answers exactly 404 with the entry's own "Not Found". That it is the headless entry and not the engine's
        application: a login attempt gets 404 there, while the dev server's engine handles it before any hook
        (HEADLESS.md, Layer 2)."""
        marker, paths, key, secret, control = self._log_probe()
        try:
            with _headless_entry() as port:
                login = _get(port, frappe.local.site, "/api/method/login", body=b"usr=nobody&pwd=nothing")
                dev_login = _get(int(os.environ.get("ENGINE_PORT", "8000")), frappe.local.site, "/api/method/login",
                                 body=b"usr=nobody&pwd=nothing")
                ping, served, answers = self._probe_all(port, marker, paths, key, secret, control)
        finally:
            self._end_probe(control)
        print("ERP013-EVIDENCE point4 operator log over HTTP (headless entry)", "login", login[0], "dev login",
              dev_login[0], "ping", ping[0], "control", served[0],
              {f"{t} {'signed' if s else 'anonymous'}": code for (t, s), (code, _) in answers.items()})
        self.assertEqual(_short(login), (404, b"Not Found"), "the headless entry refuses a login before the engine sees it")
        self.assertEqual(dev_login[0], 401, "control: the dev server's engine refuses the login itself")  # L-E
        self.assertEqual({t: _short(a) for t, a in answers.items() if a != (404, b"Not Found")},
                         {}, "every path: the entry's own 404")

    def test_06c_a_proxy_in_front_of_the_headless_entry_does_not_undo_the_refusals(self):
        """Switch-on point 4: the same probe through nginx in front of the headless entry, in its two common forms:
        `proxy_pass http://upstream;` sends the path as the client wrote it, `proxy_pass http://upstream/;` sends the
        path nginx decoded and resolved (`..` and `%2e` taken away). The second is the one that could turn a refused
        path into an allowed one. nginx 1.22.1 of the pinned base image (Debian 12), started here on 127.0.0.1 inside
        the engine container with its files in a temporary folder. Allowed answers: the entry's 404, or nginx's own
        400 for the one path that climbs above the root, `/assets/../../logs/...` (signed and anonymous; #1226 read L-D).
        A 502, a 400 on any other path or any other answer fails; the marker never comes back. This holds for the 19
        log paths and for these two `proxy_pass` forms of a bare `location /` only: not for a proxy that serves files
        itself, not for the base image's own proxy template, not for our gateway."""
        marker, paths, key, secret, control = self._log_probe()
        above_root = next(p for p in paths if p.startswith("/assets/../../logs/"))
        seen, login, climb = {}, {}, {}
        site = frappe.local.site
        try:
            with _headless_entry() as upstream, _nginx(upstream) as (raw, resolved):
                for name, port in (("as written", raw), ("resolved", resolved)):
                    seen[name] = self._probe_all(port, marker, paths, key, secret, control)
                    login[name] = _get(port, site, "/api/method/login", body=b"usr=nobody&pwd=nothing")
                    climb[name] = _get(port, site, "/api/method/../method/ping")[0]
        finally:
            self._end_probe(control)
        print("ERP013-EVIDENCE point4 nginx: login", {k: v[0] for k, v in login.items()}, "ping written with ..", climb)
        # The headless entry is behind both ports (the engine's own application would answer a login with 401), and
        # the two forms differ: only the resolving one turns a written `..` into the allowed ping.
        self.assertEqual({k: _short(v) for k, v in login.items()},
                         {"as written": (404, b"Not Found"), "resolved": (404, b"Not Found")})
        self.assertEqual(climb, {"as written": 404, "resolved": 200}, "the second form really resolves the path")
        for name, (ping, served, answers) in seen.items():
            print(f"ERP013-EVIDENCE point4 operator log over HTTP (nginx, path {name})", "ping", ping[0], "control",
                  served[0], {f"{t} {'signed' if s else 'anonymous'}": code for (t, s), (code, _) in answers.items()})
            wrong = {t: _short(a) for t, a in answers.items()
                     if not (a == (404, b"Not Found") or (a[0] == 400 and t[0] == above_root))}
            self.assertEqual(wrong, {}, f"nginx, path {name}: only the entry's 404, or nginx's 400 above the root")

    def test_06d_each_opening_invoice_keeps_its_own_due_date_and_a_missing_or_early_one_is_refused(self):
        """Switch-on point 6 (partner's A, 2026-12-31, #950 comment 8253059538): every customer and supplier line
        states its own due date, and the opening invoice and its payment ledger rows keep exactly that date, also
        for a customer whose default payment terms would give another one (the engine clears terms on an opening
        invoice, accounts_controller.py:780-788). A line without a date, or with one before the opening date, is
        refused in the preview with list, row and field. Control: the engine itself refuses an opening invoice due
        before its posting date (party.py:758-760), which is why such a line cannot be brought in as it is."""
        from change_engine.importer import OpeningImporter

        company, prefix = self._company("D")
        term = frappe.get_doc({"doctype": "Payment Term", "payment_term_name": f"{prefix} Net 10",
                               "due_date_based_on": "Day(s) after invoice date", "credit_days": 10,
                               "invoice_portion": 100}).insert(ignore_permissions=True).name
        terms = frappe.get_doc({"doctype": "Payment Terms Template", "template_name": f"{prefix} Net 10",
                                "terms": [{"payment_term": term, "invoice_portion": 100, "credit_days": 10,
                                           "due_date_based_on": "Day(s) after invoice date"}]}
                               ).insert(ignore_permissions=True).name
        buyer = frappe.db.get_value("Customer", {"customer_name": f"{prefix} Buyer One"})
        frappe.db.set_value("Customer", buyer, "payment_terms", terms)
        frappe.db.commit()
        tb = [{"account": f"{prefix}1", "account_type": "Receivable", "debit": "100.00", "credit": "0"},
              {"account": f"{prefix}2", "account_type": "Payable", "debit": "0", "credit": "40.00"},
              {"account": f"{prefix}4000", "account_type": "Other", "debit": "0", "credit": "60.00"}]

        def datasets(ar_due, ap_due="2026-02-28"):
            ar = {"customer": f"{prefix}C1", "amount": "100.00", **({"due_date": ar_due} if ar_due else {})}
            return {"TrialBalance": tb, "AR": [ar],
                    "AP": [{"supplier": f"{prefix}S1", "amount": "40.00", "due_date": ap_due}]}

        refused = {}
        for name, ar_due in (("missing", None), ("early", "2025-12-31")):
            frappe.set_user(_b.USER)
            try:
                shown = OpeningImporter(_b._backend(company)).preview(
                    _b._source(company, f"{prefix}-{name}-{self.tag}", datasets(ar_due)))
            finally:
                frappe.set_user("Administrator")
                frappe.db.rollback()
            refused[name] = (shown["ok"], shown["errors"][0]["code"], shown["errors"][0]["where"])
        from change_engine.importer import live_post

        engine_refuses = {}
        temporary = frappe.get_all("Account", filters={"company": company, "account_type": "Temporary"},
                                   pluck="name")[0]
        receivable = frappe.db.get_value("Account", {"company": company, "account_number": f"{prefix}1"})
        cost_center = frappe.db.get_value("Company", company, "cost_center")
        for due in ("2025-12-31", DATE):  # the importer's own invoice, due the day before and on its posting date
            values = live_post._invoice("AR", company, {"posting_date": DATE, "due_date": due, "currency": "SAR",
                                                        "amount": "1.00"}, buyer, receivable, temporary, cost_center,
                                        frappe.db.get_single_value("Stock Settings", "stock_uom") or "Nos")
            try:
                frappe.get_doc(values).insert(ignore_permissions=True)
                engine_refuses[due] = None
            except frappe.ValidationError as exc:
                engine_refuses[due] = "Due Date cannot be before" in str(exc)
            finally:
                frappe.db.rollback()
        answer = self._apply(company, f"{prefix}-opening", datasets("2026-04-15"))
        kept = {}
        for doctype in ("Sales Invoice", "Purchase Invoice"):
            for name, due in frappe.db.sql(f"SELECT name, CAST(due_date AS CHAR) FROM `tab{doctype}` WHERE company=%s",
                                           (company,)):
                ledger = frappe.db.sql("""SELECT DISTINCT CAST(due_date AS CHAR) FROM `tabPayment Ledger Entry`
                    WHERE company=%s AND voucher_type=%s AND voucher_no=%s AND delinked=0""", (company, doctype, name))
                kept[doctype] = (due, sorted(r[0] for r in ledger))
        print("ERP013-EVIDENCE point6 due dates: refused", refused, "engine refuses an early date", engine_refuses,
              "answer", answer, "kept (invoice, payment ledger)", kept)
        self.assertEqual(refused, {"missing": (False, "IMP-DUE-DATE", {"list": "AR", "rows": [1], "field": "due_date"}),
                                   "early": (False, "IMP-DUE-DATE-EARLY",
                                             {"list": "AR", "rows": [1], "field": "due_date"})})
        self.assertEqual(engine_refuses, {"2025-12-31": True, DATE: None},
                         "control: the engine refuses an opening invoice due before its date, for that reason only")
        self.assertEqual(answer, "applied")
        self.assertEqual(kept, {"Sales Invoice": ("2026-04-15", ["2026-04-15"]),
                                "Purchase Invoice": ("2026-02-28", ["2026-02-28"])},
                         "each line's own date, not the opening date and not the customer's terms")

    def test_06e_the_entry_takes_tenant_company_and_person_from_the_session_only(self):
        """Switch-on point 10 (Q-303) on the engine: a raw body without tenant and company is previewed and applied
        through `entry.call`, and the batch is booked for the session's tenant, company and user. A body naming the
        tenant or the company, even the session's own, and a `confirmed_by` argument, even the signed-in user, are
        refused with IMP-SESSION and nothing is booked."""
        from change_engine.importer import OpeningImporter, entry

        company, prefix = self._company("E")
        source = _b._source(company, f"{prefix}-opening-{self.tag}", {"TrialBalance": _tb(prefix)})
        body = {k: v for k, v in source.items() if k not in ("tenant_id", "company")}
        raw = json.dumps(body).encode()
        frappe.set_user(_b.USER)
        try:
            importer = OpeningImporter(_b._backend(company))
            named = {field: entry.call(importer, "preview", json.dumps({**body, field: source[field]}).encode())
                     ["errors"][0] for field in ("tenant_id", "company")}
            preview = entry.call(importer, "preview", raw)
            try:
                entry.call(importer, "apply", raw, confirmed_by=_b.USER, plan_hash=preview["plan_hash"])
                person = None
            except Exception as exc:  # judged below
                person = (getattr(exc, "code", type(exc).__name__), getattr(exc, "where", None))
            booked_before = frappe.db.count("Journal Entry", {"company": company})
            applied = entry.call(importer, "apply", raw, plan_hash=preview["plan_hash"])["status"]
        finally:
            frappe.set_user("Administrator")
            frappe.db.rollback()
        row = frappe.db.sql("SELECT tenant_id, company, confirmed_by FROM `ce_import_batches` WHERE batch_id=%s",
                            (source["batch_id"],))
        print("ERP013-EVIDENCE point10 entry: named", {k: (v["code"], v["where"]) for k, v in named.items()},
              "person argument", person, "journals before", booked_before, "applied", applied, "booked for", row)
        self.assertEqual({k: (v["code"], v["where"]) for k, v in named.items()},
                         {"tenant_id": ("IMP-SESSION", {"field": "tenant_id"}),
                          "company": ("IMP-SESSION", {"field": "company"})})
        self.assertTrue(preview["ok"], preview)
        self.assertEqual((person, booked_before), (("IMP-SESSION", {"field": "confirmed_by"}), 0))
        self.assertEqual(applied, "applied")
        self.assertEqual([tuple(r) for r in row], [(_b.TENANT["id"], company, _b.USER)])

    def test_07_the_store_layout_step_and_add_column_if_not_exists_on_the_pinned_mariadb(self):
        """#1024 item 10 on the engine's database: layout 1 brought to layout 2 once, a second run changes nothing, a
        column made by another migrate between the check and the ALTER is no error, and a store of unknown history
        stays refused. The site's own state tables are moved aside first and put back at the end."""
        from change_engine.importer import live_schema as ls
        from change_engine.importer.live_store import LiveStateStore

        db, names = frappe.db, [f"{ls.T}{n}" for n in ls.TABLES]
        version = db.sql("SELECT VERSION()")[0][0]
        aside = {n: f"{n}_aside{self._run_tag}" for n in names}

        def meta():
            return {r[0]: r[1] for r in db.sql(f"SELECT name, value FROM `{ls.T}meta`")}

        def column():
            return bool(db.sql(f"SHOW COLUMNS FROM `{ls.T}records` LIKE 'engine_json'"))

        def refused():
            try:
                LiveStateStore(frappe, bench_evidence=True)
                return None
            except Exception as exc:
                return getattr(exc, "code", type(exc).__name__)

        def layout_1(filled):
            for name in names:
                db.sql_ddl(f"DROP TABLE IF EXISTS `{name}`")
            ls.ensure_tables()
            db.sql_ddl(f"ALTER TABLE `{ls.T}records` DROP COLUMN engine_json")
            db.sql(f"UPDATE `{ls.T}meta` SET value='1' WHERE name='schema'")
            if filled:  # a layout-1 row: seven columns, positional, as layout 1 inserted it
                db.sql(f"INSERT INTO `{ls.T}records` VALUES (%s,%s,%s,%s,%s,%s,%s)",
                       ("t_old", "Old Co", "Customer", "0" * 64, '["customer_code","OLD1"]', "Old Buyer", "{}"))
            db.commit()
            return meta(), column(), refused()

        seen = {}
        db.commit()
        db.sql_ddl("RENAME TABLE " + ", ".join(f"`{n}` TO `{a}`" for n, a in aside.items()))
        try:
            for name in names:
                db.sql_ddl(f"DROP TABLE IF EXISTS `{name}`")
            ls.ensure_tables()
            seen["fresh"] = (meta(), column(), refused())
            for filled in (False, True):
                before = layout_1(filled)
                ls.ensure_tables()
                rows = db.sql(f"SELECT docname, engine_json FROM `{ls.T}records`")
                seen["layout 1 filled" if filled else "layout 1 empty"] = (before, (meta(), column(), refused()),
                                                                          [tuple(r) for r in rows])
            ls.ensure_tables()
            seen["second run"] = (meta(), column(), refused())
            # The race: another migrate adds the column after this one's check and before its ALTER.
            layout_1(False)
            original, raced = ls._has_engine_json, []

            def racing(db_):
                if not raced:
                    raced.append(True)
                    db_.sql_ddl(f"ALTER TABLE `{ls.T}records` ADD COLUMN {ls.ENGINE_JSON}")
                    return False
                return original(db_)

            ls._has_engine_json = racing
            try:
                ls.ensure_tables()
                seen["column made meanwhile"] = (raced, meta(), column(), refused())
            finally:
                ls._has_engine_json = original
            # An unstamped store with rows: nothing is guessed, it stays refused.
            db.sql(f"DELETE FROM `{ls.T}meta`")
            db.sql(f"INSERT INTO `{ls.T}records` VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                   ("t_old", "Old Co", "Customer", "1" * 64, '["customer_code","OLD2"]', "Old Two", "{}", None))
            db.commit()
            ls.ensure_tables()
            seen["unstamped with rows"] = (meta(), column(), refused())
        finally:
            db.rollback()
            for name in names:
                db.sql_ddl(f"DROP TABLE IF EXISTS `{name}`")
            db.sql_ddl("RENAME TABLE " + ", ".join(f"`{a}` TO `{n}`" for n, a in aside.items()))
        print("ERP013-EVIDENCE point4 store layout on", version, json.dumps(seen, default=str))
        now = {"schema": ls.SCHEMA_VERSION, "key_rules": ls.KEY_RULES_VERSION}
        self.assertTrue(version.startswith("11.4."), version)
        self.assertEqual(seen["fresh"], (now, True, None))
        for case in ("layout 1 empty", "layout 1 filled"):
            before, after, _ = seen[case]
            self.assertEqual(before, ({"schema": "1", "key_rules": ls.KEY_RULES_VERSION}, False, "IMP-RECOVERY"), case)
            self.assertEqual(after, (now, True, None), case)
        self.assertEqual(seen["layout 1 filled"][2], [("Old Buyer", None)], "the old row has no engine_json: refused "
                                                                             "when used, never filled in")
        self.assertEqual(seen["second run"], (now, True, None))
        self.assertEqual(seen["column made meanwhile"], ([True], now, True, None))
        self.assertEqual(seen["unstamped with rows"], ({}, True, "IMP-RECOVERY"))
        self.assertEqual(LiveStateStore(frappe, bench_evidence=True).frappe, frappe, "the site's own store is back")


if __name__ == "__main__":
    unittest.main()
