"""ERP-013 on a real pinned bench: point 4 of the switch-on list (importer/README.md), what was offline only so far.

Runs inside the engine container like test_erp_013_live_bench.py (its helpers are reused; RealBenchTestCase skips
offline and fails under CE_SEC_005_REAL_BENCH=1 without a bench). Every company, code and batch carries the run tag,
so a kept site can run the class again. Prints ERP013-EVIDENCE lines for the session log. The last test moves the
importer's state tables aside and puts them back; run_erp_013_bench.py runs this module last.
"""
from __future__ import annotations

import http.client
import json
import os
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
        """#967 Eldon M3 on the engine: the engine's own check of an opening stock document refuses first
        (stock_reconciliation.py:1097-1144, any stock entry of the pair up to the opening's date and time), so the
        answer is IMP-WRITE without a row, not IMP-STOCK-HELD (finding F1 of this run, importer/README.md). The
        refusal as it is today, the engine's reason kept for the operator, and the all-or-nothing are asserted."""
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
        error, text = _engine_reason(f"{prefix}-opening-{self.tag}")
        held = frappe.db.sql("SELECT CAST(SUM(actual_qty) AS CHAR), CAST(SUM(stock_value_difference) AS CHAR) FROM "
                             "`tabStock Ledger Entry` WHERE company=%s AND is_cancelled=0", (company,))[0]
        print("ERP013-EVIDENCE point4 held stock", answer, "engine reason", error, text[:160], "ledger before (qty, "
              "value)", held, _b._vouchers(company))
        self.assertEqual(answer, ("IMP-WRITE", {"list": "Stock", "not_named": ["rows", "field"]}), "F1, as it is today")
        self.assertEqual(error, "ValidationError")
        self.assertIn("already have stock transactions", text, "the engine's own opening stock check refused")
        self.assertEqual(tuple(Decimal(v) for v in held), (Decimal("2"), Decimal("14")), "only the receipt is left")
        self.assertEqual(frappe.db.count("Stock Reconciliation", {"company": company}), 0)

    def test_03_the_sites_own_float_precision(self):
        """#952 M1: what the import allows equals what the engine keeps, at the site's own float precision.

        The setting offers blank and 2 to 9 (system_settings.json); with each, the stock ledger keeps at least 2
        places, so the preview's 2 is the rule and a 2-place quantity posts exactly. A value of 1 written directly
        (the form does not offer it) makes the engine keep 1 place: the posting guard refuses before anything posts.
        The items take a unit that allows fractions (Kg); a fraction on a whole-number unit (Nos, the site's default
        unit) is refused by the engine itself at posting (finding F2 of this run, importer/README.md).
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
        self.assertEqual((answer, kept, uom), (("IMP-WRITE", {"list": "Stock", "not_named": ["rows", "field"]}), [],
                                               "Nos"), "F2, as it is today: refused, nothing posted")
        self.assertEqual(error, "UOMMustBeIntegerError", "the engine's own whole-number unit check refused")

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
                        "AR": [{"customer": f"{prefix}C1", "amount": "100.00"}],
                        "AP": [{"supplier": f"{prefix}S1", "amount": "40.00"}]}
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
                "AR": [{"customer": f"{prefix}{code}", "amount": "5.00"}]})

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

    def test_06_the_web_server_does_not_serve_the_operator_log(self):
        """#1045 L5: a unique line in the site's operator log; no path the bench's web server (the dev image's
        gunicorn with the engine's own application) answers returns it, with or without the internal token and a user
        token. The engine's route guard (route_guard.py:80-122, a before_request hook) answers 404 to any path outside
        its allowlist or holding "..". The control: the same probe reads a customer through an allowed route. Shown
        for this server only: not the headless image's entry (change_engine/wsgi.py, the same allowlist by reading
        only) and not a proxy in front of the engine."""
        from urllib.parse import quote

        from change_engine.importer import live

        site, marker = frappe.local.site, f"erp013-marker-{self._run_tag}"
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
        log = live.OPERATOR_LOG
        paths = [f"/logs/{log}", f"/{site}/logs/{log}", f"/sites/{site}/logs/{log}", f"/files/../logs/{log}",
                 f"/files/%2e%2e/logs/{log}", f"/files/..%2flogs/{log}", f"/private/files/../../logs/{log}",
                 f"/private/files/%2e%2e/%2e%2e/logs/{log}", f"/private/files/..%2f..%2flogs/{log}",
                 f"/assets/../{site}/logs/{log}", f"/assets/%2e%2e/{site}/logs/{log}", f"/assets/../../logs/{log}",
                 f"/api/method/../../logs/{log}", f"/api/resource/Customer/..%2f..%2flogs%2f{log}",
                 f"/backups/../logs/{log}", f"/app/../logs/{log}", f"/{log}", "/logs/", f"/{site}/logs/"]

        def get(target, signed=False):
            conn = http.client.HTTPConnection("127.0.0.1", int(os.environ.get("ENGINE_PORT", "8000")), timeout=10)
            try:
                conn.putrequest("GET", target, skip_host=True)  # sent as written: no client-side cleaning of `..`
                conn.putheader("Host", site)
                if signed:
                    conn.putheader("X-Internal-Token", os.environ.get("ENGINE_INTERNAL_TOKEN", ""))
                    conn.putheader("Authorization", f"token {key}:{secret}")
                conn.endheaders()
                resp = conn.getresponse()
                return resp.status, resp.read()
            finally:
                conn.close()

        try:
            ping = get("/api/method/ping")
            served = get(f"/api/resource/Customer/{quote(control.name)}", signed=True)
            answers = {(target, signed): get(target, signed) for target in paths for signed in (False, True)}
        finally:
            frappe.delete_doc("Customer", control.name, ignore_permissions=True)
            frappe.db.set_value("User", _b.USER, "api_key", None)
            frappe.db.commit()
        print("ERP013-EVIDENCE point4 operator log over HTTP", path, "ping", ping[0], "control", served[0],
              marker.encode() in served[1], {f"{t} {'signed' if s else 'anonymous'}": code
                                             for (t, s), (code, _) in answers.items()})
        self.assertEqual(ping[0], 200)
        self.assertIn(marker.encode(), served[1], "the probe reads what the server does serve")
        self.assertEqual([t for t, (_, body) in answers.items() if marker.encode() in body], [])
        self.assertEqual({t: code for t, (code, _) in answers.items() if code != 404}, {}, "the route guard answers 404")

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
