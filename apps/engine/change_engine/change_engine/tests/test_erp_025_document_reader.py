"""ERP-025 slice 6: the receipt and the statement read from engine records as the asking user.

Offline: a small stand-in for the engine module records every call, so these tests show what the
reader asks the engine for, with whose rights, and what it refuses. The real engine run is
``test_erp_025_document_reader_real_bench``. All data is synthetic.
"""

from __future__ import annotations

import datetime
import inspect
import json
import os
import re
import unittest
from decimal import Decimal
from unittest import mock

from change_engine.print_formats import document_reader as reader
from change_engine.print_formats import render_worker
from change_engine.print_formats.customer_statement import StatementRefused
from change_engine.print_formats.document_reader import DocumentReadRefused
from change_engine.print_formats.payment_receipt import PaymentReceiptRefused

_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})
DR, CR = "debit_in_account_currency", "credit_in_account_currency"
CO, OTHER_CO = "Al Nakhla Trading", "Other Trading"
CUST, ACC = "CUST-0007", "1310 - Debtors SAR - ANT"


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


class _Missing(Exception):
    pass


class _Denied(Exception):
    pass


class _Doc(dict):
    """A record as the engine returns it: ``get`` like a mapping."""

    hidden: tuple = ()  # fields the session user may not read (field-level permission)

    def apply_fieldlevel_read_permissions(self):
        for field in self.hidden:
            self.pop(field, None)


def _gle(day, dr, cr, **change):
    """One stored ledger entry; the database sums its decimals exactly."""
    return {"account": ACC, "party_type": "Customer", "party": CUST, "company": CO,
            "posting_date": day, "is_cancelled": 0, "is_opening": "No", DR: Decimal(dr), CR: Decimal(cr),
            **change}


# Entries the ledger sum must leave out, one per filter: each breaks exactly one of them.
DECOYS = {"account": _gle("2026-11-05", "0.01", "0", account="1320 - Other - ANT"),
          "party_type": _gle("2026-11-05", "0.02", "0", party_type="Supplier"),
          "party": _gle("2026-11-05", "0.04", "0", party="CUST-0008"),
          "company": _gle("2026-11-05", "0.08", "0", company=OTHER_CO),
          "posting_date": _gle("2026-12-01", "0.16", "0"),
          "is_cancelled": _gle("2026-11-05", "0.32", "0", is_cancelled=1)}


class _Meta:
    """The ledger entry's link fields, field permission levels and the levels the user may read, as the meta gives."""

    def __init__(self, links, fields=None, levels=(0,), calls=None):
        self.links, self.fields, self.levels, self.calls = links, fields or {}, levels, calls

    def get_link_fields(self):
        return [dict(link) for link in self.links]

    def get_permlevel_access(self, permission_type="read", parenttype=None, *, user=None):
        if self.calls is not None:
            self.calls.append(("get_permlevel_access", permission_type, user))
        return list(self.levels)

    def get_field(self, fieldname):
        level = self.fields.get(fieldname)
        return None if level is None else {"fieldname": fieldname, "permlevel": level}


class FakeEngine:
    """Records, permissions and the two engine functions the reader calls."""

    DoesNotExistError = _Missing
    PermissionError = _Denied

    def __init__(self):
        self.session = type("S", (), {"user": "accounts@example.invalid"})()
        self.form_dict: dict = {}
        self.utils = type("U", (), {"nowdate": staticmethod(lambda: "2026-12-24")})()
        self.denied: set[tuple[str, str, str]] = set()  # (doctype, ptype, name or "")
        self.calls: list[tuple] = []
        self.records = {
            ("Company", CO): _Doc(name=CO, company_name=CO, company_name_in_arabic="النخلة للتجارة",
                                  tax_id="300000000000003"),
            ("Company", OTHER_CO): _Doc(company_name=OTHER_CO),
            ("Customer", CUST): _Doc(name=CUST, customer_name="Gulf Office Supplies",
                                     customer_name_in_arabic="الخليج للوازم المكتبية"),
            ("Account", ACC): _Doc(name=ACC, company=CO, is_group=0, account_type="Receivable",
                                   account_currency="SAR"),
            ("Payment Entry", "PAY-0042"): _Doc(
                name="PAY-0042", company=CO, docstatus=1, payment_type="Receive",
                party_type="Customer", party=CUST, posting_date=datetime.date(2026, 11, 10),
                paid_amount=4000.0, received_amount=4000.0, paid_from_account_currency="SAR",
                paid_to_account_currency="SAR", mode_of_payment="Bank Transfer",
                reference_no="TRF-88", reference_date=datetime.date(2026, 11, 9),
                deductions=[], taxes=[], total_taxes_and_charges=0.0, difference_amount=0.0),
        }
        self.report_rows = [
            {"account": "'Opening'", DR: 1000.0, CR: 0.0},
            self._row("GLE-1", datetime.date(2026, 11, 3), "Sales Invoice", "Sales Invoice",
                      "INV-0101", 5750.0, 0.0),
            self._row("GLE-2", datetime.date(2026, 11, 10), "Payment Entry", "Receive",
                      "PAY-0042", 0.0, 4000.0),
            {"account": "'Total'", DR: 5750.0, CR: 4000.0},
            {"account": "'Closing (Opening + Total)'", DR: 6750.0, CR: 4000.0},
        ]
        self.gl_meta = {"GLE-1": (CO, 0, "SAR"), "GLE-2": (CO, 0, "SAR")}
        self.hooks: dict = {"permission_query_conditions": {"Contact": ["x.contact_query"]}}
        self.script_map: dict = {"permission_query": {"Contact": "contact script"}}
        self.cleared = 0
        # The stored ledger: an opening entry and a period closing entry before the period
        # (both counted), the two period entries, and one decoy per filter.
        self.ledger = [_gle("2026-01-01", "1200", "0", voucher_type="Journal Entry",
                            is_opening="Yes"),
                       _gle("2026-03-31", "0", "200", voucher_type="Period Closing Voucher"),
                       _gle("2026-11-03", "5750", "0"), _gle("2026-11-10", "0", "4000"),
                       *(dict(d) for d in DECOYS.values())]
        self.dropped_filter = None  # a sum that forgets one filter, to show each decoy counts
        self.links = [{"fieldname": f, "options": o} for f, o in (
            ("account", "Account"), ("company", "Company"), ("cost_center", "Cost Center"),
            ("project", "Project"), ("finance_book", "Finance Book"),
            ("party_type", "DocType"), ("voucher_type", "DocType"))]
        self.role = {"read": 1, "select": 1, "if_owner": {}}
        self.field_levels = {f: 0 for f in reader.LEDGER_FIELDS}  # every field at level 0, as the engine ships it
        self.read_levels = (0,)
        self.user_permissions = {"Company": [{"doc": CO, "applicable_for": None}],
                                 "Customer": [{"doc": CUST, "applicable_for": None}]}
        engine = self

        class _Permissions:
            @staticmethod
            def get_role_permissions(meta, user=None):
                engine.calls.append(("get_role_permissions", meta.links, user))
                return engine.role

            @staticmethod
            def get_user_permissions(user=None):
                engine.calls.append(("get_user_permissions", user))
                return engine.user_permissions

        self.permissions = _Permissions()

    def get_meta(self, doctype):
        self.calls.append(("get_meta", doctype))
        if doctype != "GL Entry":
            return _Meta([])
        return _Meta(self.links, self.field_levels, self.read_levels, self.calls)

    @staticmethod
    def _row(name, posted, vtype, subtype, number, dr, cr):
        return {"gl_entry": name, "posting_date": posted, "voucher_type": vtype,
                "voucher_subtype": subtype, "voucher_no": number, DR: dr, CR: cr,
                "account": ACC, "party_type": "Customer", "party": CUST,
                "account_currency": "USD"}  # the report's own currency column is never read

    # --- the engine module surface the reader uses
    def get_doc(self, doctype, name):
        self.calls.append(("get_doc", doctype, name))
        for (dtype, key), record in self.records.items():  # the database's collation: case
            if dtype == doctype and key.casefold() == name.casefold():
                return record
        raise _Missing(name)

    def clear_messages(self):
        self.cleared += 1
        self.calls.append(("clear_messages",))

    def get_hooks(self, hook, default=None):
        self.calls.append(("get_hooks", hook))
        return self.hooks.get(hook, default)

    def has_permission(self, doctype, ptype="read", doc=None, user=None, throw=False):
        self.calls.append(("has_permission", doctype, ptype, user, throw))
        name = next((n for (d, n), r in self.records.items() if r is doc), "")
        return (doctype, ptype, name) not in self.denied and (doctype, ptype, "") not in self.denied

    def get_list(self, doctype, filters=None, fields=None, limit_page_length=None):
        self.calls.append(("get_list", doctype, json.dumps(filters, default=str), fields))
        if (doctype, "list", "") in self.denied:
            raise _Denied("tabGL Entry")
        if fields and len(fields) == 1 and fields[0].startswith("sum("):
            return self._sum(filters, fields[0])
        if fields == ["count(name) as value"]:
            return [{"value": len([r for r in self.ledger if self._keep(r, filters)])}]
        names = filters["name"][1]
        return [{f: {"name": n, "company": self.gl_meta[n][0], "is_cancelled": self.gl_meta[n][1],
                     "account_currency": self.gl_meta[n][2]}[f] for f in fields}
                for n in names if n in self.gl_meta]

    def _sum(self, filters, field):
        if ("GL Entry", "sum", "") in self.denied:
            raise _Denied("tabGL Entry")
        side, alias = re.fullmatch(r"sum\((\w+)\) as (\w+)", field).groups()

        rows = [r for r in self.ledger if self._keep(r, filters)]
        return [{alias: sum((r[side] for r in rows), Decimal(0)) if rows else None}]

    def _keep(self, row, filters):
        for key, want in filters.items():
            if key == self.dropped_filter:
                continue
            if isinstance(want, list):
                op, value = want
                if op == "!=":
                    if row[key] == value:
                        return False
                    continue
                if op == "between":
                    if not value[0] <= row[key] <= value[1]:
                        return False
                    continue
                if op == "is":  # "set": not blank; a stored entry without the field has none
                    assert value == "set", value
                    if row.get(key) in (None, ""):
                        return False
                    continue
                assert op == "<=", op
                if not row[key] <= value:
                    return False
            elif row[key] != want:
                return False
        return True

    def get_attr(self, path):
        return {"frappe.desk.query_report.run": self._run,
                "frappe.core.doctype.server_script.server_script_utils.get_server_script_map":
                    lambda: self.script_map}[path]

    def _run(self, report_name, filters=None, **kwargs):
        self.calls.append(("run", report_name, filters, kwargs))
        if ("GL Entry", "report", "") in self.denied:
            raise _Denied("report")
        return {"result": [dict(r) for r in self.report_rows]}


def _receipt(fm, name="PAY-0042", **request):
    return reader.render_document_for_user("payment_receipt", {"name": name, **request},
                                           frappe_module=fm)


def _statement(fm, **overrides):
    request = {"customer": CUST, "account": ACC, "from_date": "2026-11-01",
               "to_date": "2026-11-30", **overrides}
    return reader.render_document_for_user("customer_statement", request, frappe_module=fm)


def _code(test, call) -> str:
    with test.assertRaises(ValueError) as caught:
        call()
    return caught.exception.code


class TestReceiptFromTheRecord(unittest.TestCase):
    def test_a_posted_receipt_prints_from_its_own_record(self):
        fm = FakeEngine()
        doc = _receipt(fm)
        for text in ("PAY-0042", "4,000.00", "Gulf Office Supplies", "النخلة للتجارة",
                     "TRF-88", "2026-11-09"):
            self.assertIn(text, doc)

    def test_read_and_print_rights_are_checked_as_the_session_user(self):
        fm = FakeEngine()
        _receipt(fm)
        checks = [c for c in fm.calls if c[0] == "has_permission"]
        self.assertIn(("has_permission", "Payment Entry", "read", None, False), checks)
        self.assertIn(("has_permission", "Payment Entry", "print", None, False), checks)
        self.assertIn(("has_permission", "Customer", "read", None, False), checks)
        self.assertIn(("has_permission", "Company", "read", None, False), checks)
        self.assertTrue(all(c[3] is None for c in checks))  # never another user's name

    def test_not_found_not_allowed_and_wrong_company_give_one_answer(self):
        answers = set()
        for case in ("missing", "no read", "no print", "wrong company", "no customer",
                     "no company", "guest"):
            fm = FakeEngine()
            request = {}
            name = "PAY-0042"
            if case == "missing":
                name = "PAY-9999"
            elif case == "no read":
                fm.denied.add(("Payment Entry", "read", "PAY-0042"))
            elif case == "no print":
                fm.denied.add(("Payment Entry", "print", "PAY-0042"))
            elif case == "wrong company":
                request = {"company": OTHER_CO}
            elif case == "no customer":
                fm.denied.add(("Customer", "read", CUST))
            elif case == "no company":
                fm.denied.add(("Company", "read", CO))
            else:
                fm.session.user = "Guest"
            with self.assertRaises(DocumentReadRefused) as caught:
                _receipt(fm, name, **request)
            answers.add((caught.exception.code, str(caught.exception)))
        self.assertEqual(answers, {("document_not_available",
                                    "document_not_available: the document is not available")})

    def test_a_draft_or_cancelled_receipt_is_refused_not_printed(self):
        for status in (0, 2):
            fm = FakeEngine()
            fm.records[("Payment Entry", "PAY-0042")]["docstatus"] = status
            self.assertEqual(_code(self, lambda: _receipt(fm)), "receipt_not_posted")

    def test_an_outgoing_payment_is_a_kind_the_receipt_does_not_know(self):
        fm = FakeEngine()
        fm.records[("Payment Entry", "PAY-0042")]["payment_type"] = "Pay"
        self.assertEqual(_code(self, lambda: _receipt(fm)), "receipt_not_incoming")

    def test_card_rights_are_checked_before_any_amount(self):
        fm = FakeEngine()
        fm.records[("Payment Entry", "PAY-0042")].update(paid_amount=4000.004,
                                                       received_amount=4000.004)
        fm.denied.add(("Customer", "read", CUST))
        self.assertEqual(_code(self, lambda: _receipt(fm)), "document_not_available")

    def test_an_amount_the_conversion_would_move_is_refused(self):
        fm = FakeEngine()
        fm.records[("Payment Entry", "PAY-0042")].update(paid_amount=4000.004,
                                                       received_amount=4000.004)
        self.assertEqual(_code(self, lambda: _receipt(fm)), "document_amount_inexact")

    def test_float_noise_is_rounding_noise_only(self):
        fm = FakeEngine()
        fm.records[("Payment Entry", "PAY-0042")].update(paid_amount=0.1 + 0.2,
                                                       received_amount=0.30000000000000004)
        self.assertIn("0.30", _receipt(fm))

    def test_site_today_is_the_engines_date(self):
        fm = FakeEngine()
        fm.records[("Payment Entry", "PAY-0042")]["posting_date"] = datetime.date(2026, 12, 25)
        self.assertEqual(_code(self, lambda: _receipt(fm)), "receipt_date_in_future")


class TestStatementFromTheLedger(unittest.TestCase):
    def test_a_statement_prints_the_reports_figures_and_the_engines_balance(self):
        fm = FakeEngine()
        doc = _statement(fm)
        for text in ("INV-0101", "PAY-0042", "5,750.00", "6,750.00", "2,750.00",
                     "Gulf Office Supplies"):
            self.assertIn(text, doc)
        self.assertIn("Amount you owe", doc)

    def test_the_report_runs_with_our_filters_only(self):
        fm = FakeEngine()
        _statement(fm, company=CO)
        run = next(c for c in fm.calls if c[0] == "run")
        self.assertEqual(run[1], "General Ledger")
        self.assertEqual(json.loads(run[2]), {
            "company": CO, "account": [ACC], "party_type": "Customer", "party": [CUST],
            "from_date": "2026-11-01", "to_date": "2026-11-30", "ignore_err": 1})
        self.assertEqual(run[3], {"ignore_prepared_report": True, "are_default_filters": False})
        self.assertNotIn("Consolidated", run[2])

    def test_the_ledger_sum_is_one_list_call_per_side_with_every_filter(self):
        fm = FakeEngine()
        _statement(fm)
        sums = [c for c in fm.calls if c[0] == "get_list" and c[3][0].startswith("sum(")]
        self.assertEqual([c[3] for c in sums], [[f"sum({DR}) as amount"],
                                                [f"sum({CR}) as amount"]])
        for call in sums:
            self.assertEqual(call[1], "GL Entry")
            self.assertEqual(json.loads(call[2]), {
                "account": ACC, "party_type": "Customer", "party": CUST, "company": CO,
                "posting_date": ["<=", "2026-11-30"], "is_cancelled": 0})

    def test_each_filter_left_out_once_makes_the_statement_refused(self):
        for key in DECOYS:
            with self.subTest(filter=key):
                fm = FakeEngine()
                fm.dropped_filter = key
                self.assertEqual(_code(self, lambda: _statement(fm)),
                                 "statement_closing_balance_disagrees")

    def test_a_balance_the_rows_do_not_give_is_refused(self):
        fm = FakeEngine()
        fm.ledger.append(_gle("2026-11-20", "0.01", "0"))  # missing from the report
        self.assertEqual(_code(self, lambda: _statement(fm)),
                         "statement_closing_balance_disagrees")

    def test_a_ledger_sum_off_the_grid_is_refused(self):
        fm = FakeEngine()
        fm.ledger.append(_gle("2026-11-20", "0.004", "0"))
        self.assertEqual(_code(self, lambda: _statement(fm)), "document_amount_inexact")

    def test_an_empty_ledger_sums_to_zero(self):
        fm = FakeEngine()
        fm.ledger, fm.gl_meta = [], {}
        zero = {DR: 0.0, CR: 0.0}
        fm.report_rows = [{"account": "'Opening'", **zero}, {"account": "'Total'", **zero},
                          {"account": "'Closing'", **zero}]
        self.assertIn("Nothing owed", _statement(fm))

    def test_the_ledger_sum_failing_gives_stable_codes(self):
        for case, code in (("denied", "document_not_available"),
                           ("raises", "statement_balance_failed"),
                           ("two rows", "statement_balance_failed"),
                           ("not a list", "statement_balance_failed")):
            with self.subTest(case=case):
                fm = FakeEngine()
                real = fm._sum
                if case == "denied":
                    fm.denied.add(("GL Entry", "sum", ""))
                elif case == "raises":
                    fm._sum = lambda f, x: (_ for _ in ()).throw(ValueError("tabGL Entry frappe"))
                elif case == "two rows":
                    fm._sum = lambda f, x, real=real: real(f, x) * 2
                else:
                    fm._sum = lambda f, x, real=real: tuple(real(f, x))
                with self.assertRaises(DocumentReadRefused) as caught:
                    _statement(fm)
                self.assertEqual(caught.exception.code, code)
                self.assertNotIn("frappe", str(caught.exception).lower())


class TestNoLedgerEntryHidden(unittest.TestCase):
    """The sum and the report both apply the user's limits, so any limit that could hide an
    entry is refused; otherwise both could miss the same entry and still agree."""

    def test_limits_that_hide_nothing_here_are_allowed(self):
        for limits in ({}, {"Company": [{"doc": CO, "applicable_for": None},
                                        {"doc": OTHER_CO, "applicable_for": None}]},
                       {"Account": [{"doc": ACC, "applicable_for": "GL Entry"}]},
                       {"Customer": [{"doc": "CUST-0001", "applicable_for": None}]},
                       {"Cost Center": [{"doc": "Main - ANT", "applicable_for": "Sales Invoice"}]}):
            with self.subTest(limits=limits):
                fm = FakeEngine()
                fm.user_permissions = limits
                self.assertIn("2,750.00", _statement(fm))
        fm = FakeEngine()
        fm.links.append({"fieldname": "x", "options": "Branch", "ignore_user_permissions": 1})
        fm.user_permissions = {"Branch": [{"doc": "B1", "applicable_for": None}]}
        self.assertIn("2,750.00", _statement(fm))

    def test_limits_that_could_hide_an_entry_are_refused(self):
        for limits in ({"Company": [{"doc": OTHER_CO, "applicable_for": None}]},
                       {"Account": [{"doc": "1320 - Other - ANT", "applicable_for": None}]},
                       {"Cost Center": [{"doc": "Main - ANT", "applicable_for": None}]},
                       {"Project": [{"doc": "P1", "applicable_for": "GL Entry"}]},
                       {"GL Entry": [{"doc": "GLE-1", "applicable_for": None}]}):
            with self.subTest(limits=limits):
                fm = FakeEngine()
                fm.user_permissions = limits
                self.assertEqual(_code(self, lambda: _statement(fm)),
                                 "statement_rows_may_be_hidden")
                self.assertFalse([c for c in fm.calls if c[0] == "get_list"
                                  and c[3][0].startswith("sum(")])

    def test_read_only_as_creator_is_refused(self):
        for owner_only in ({"read": 1}, {"select": 1}):
            fm = FakeEngine()
            fm.role = {"read": 1, "select": 1, "if_owner": owner_only}
            self.assertEqual(_code(self, lambda: _statement(fm)), "statement_rows_may_be_hidden")

    def test_the_limits_are_the_session_users(self):
        fm = FakeEngine()
        _statement(fm)
        self.assertIn(("get_user_permissions", "accounts@example.invalid"), fm.calls)
        self.assertIn(("get_role_permissions", fm.links, "accounts@example.invalid"), fm.calls)

    def test_four_more_ways_to_hide_entries_are_refused(self):
        # Eldon's #939 item 16: a hook for ledger entries or "*", a permission query script for
        # ledger entries, or no read right: each hides the same rows from the sum and the report.
        cases = {"hook": lambda fm: fm.hooks["permission_query_conditions"].update(
                     {"GL Entry": ["app.module.query"]}),
                 "hook *": lambda fm: fm.hooks["permission_query_conditions"].update(
                     {"*": ["app.module.query"]}),
                 "script": lambda fm: fm.script_map["permission_query"].update(
                     {"GL Entry": "hide some"}),
                 "no read": lambda fm: fm.role.pop("read")}
        for case, change in cases.items():
            with self.subTest(case=case):
                fm = FakeEngine()
                change(fm)
                self.assertEqual(_code(self, lambda: _statement(fm)),
                                 "statement_rows_may_be_hidden")
                self.assertFalse([c for c in fm.calls if c[0] == "get_list"
                                  and c[3][0].startswith("sum(")])
        fm = FakeEngine()  # a hook and a script for another record type only: allowed
        self.assertIn("2,750.00", _statement(fm))
        self.assertIn(("get_hooks", "permission_query_conditions"), fm.calls)

    def test_a_hook_or_script_lookup_error_is_refused(self):
        for broken in ("hooks", "scripts"):
            with self.subTest(broken=broken):
                fm = FakeEngine()
                if broken == "hooks":
                    fm.get_hooks = lambda *a: (_ for _ in ()).throw(ValueError("frappe"))
                else:
                    real = fm.get_attr
                    fm.get_attr = lambda p, real=real: (
                        (_ for _ in ()).throw(ValueError("frappe"))
                        if p.endswith("get_server_script_map") else real(p))
                self.assertEqual(_code(self, lambda: _statement(fm)), "statement_balance_failed")

    def test_a_limit_lookup_error_is_refused(self):
        fm = FakeEngine()
        fm.get_meta = lambda d: (_ for _ in ()).throw(ValueError("tabGL Entry"))
        self.assertEqual(_code(self, lambda: _statement(fm)), "statement_balance_failed")

    def test_currency_company_and_cancel_flag_come_from_each_ledger_entry(self):
        for meta, code in (((OTHER_CO, 0, "SAR"), "statement_foreign_entry"),
                           ((CO, 1, "SAR"), "statement_cancelled_entry"),
                           ((CO, 0, "USD"), "statement_mixed_currency")):
            fm = FakeEngine()
            fm.gl_meta["GLE-2"] = meta
            self.assertEqual(_code(self, lambda: _statement(fm)), code)
        fm = FakeEngine()
        _statement(fm)
        listed = next(c for c in fm.calls if c[0] == "get_list")
        self.assertEqual(listed[1], "GL Entry")

    def test_an_entry_the_user_cannot_read_hides_the_statement(self):
        fm = FakeEngine()
        del fm.gl_meta["GLE-2"]
        self.assertEqual(_code(self, lambda: _statement(fm)), "document_not_available")

    def test_not_found_not_allowed_and_wrong_company_give_one_answer(self):
        answers = set()
        for case in ("no account", "account read", "customer read", "company read",
                     "report", "print", "ledger read", "list raises", "wrong company",
                     "missing customer", "report raises"):
            fm = FakeEngine()
            overrides = {}
            if case == "no account":
                overrides = {"account": "9999 - Nowhere"}
            elif case == "account read":
                fm.denied.add(("Account", "read", ACC))
            elif case == "customer read":
                fm.denied.add(("Customer", "read", CUST))
            elif case == "company read":
                fm.denied.add(("Company", "read", CO))
            elif case == "report":
                fm.denied.add(("GL Entry", "report", ""))
            elif case == "print":
                fm.denied.add(("GL Entry", "print", ""))
            elif case == "ledger read":
                fm.denied.add(("GL Entry", "read", ""))
            elif case == "list raises":
                fm.denied.add(("GL Entry", "list", ""))
            elif case == "wrong company":
                overrides = {"company": OTHER_CO}
            elif case == "missing customer":
                overrides = {"customer": "CUST-9999"}
            else:  # the report only: the hidden-row check before it also reads through get_attr (ADR-0145 3.1)
                fm._run = lambda *args, **kwargs: (_ for _ in ()).throw(_Denied("report"))
            with self.assertRaises(DocumentReadRefused) as caught:
                _statement(fm, **overrides)
            answers.add((caught.exception.code, str(caught.exception)))
            if case in ("no account", "account read", "wrong company"):
                self.assertFalse([c for c in fm.calls if c[0] in ("run", "get_list")])
        self.assertEqual(answers, {("document_not_available",
                                    "document_not_available: the document is not available")})

    def test_a_group_or_non_receivable_account_is_refused_before_the_report(self):
        for change in ({"is_group": 1}, {"account_type": "Payable"}):
            fm = FakeEngine()
            fm.records[("Account", ACC)].update(change)
            self.assertEqual(_code(self, lambda: _statement(fm)),
                             "statement_account_not_receivable")
            self.assertFalse([c for c in fm.calls if c[0] == "run"])

    def test_a_report_of_another_shape_is_refused(self):
        for rows in ([], lambda r: r[:2], lambda r: r[1:], lambda r: r[:-1],
                     lambda r: [r[0], {"account": "x", DR: 0.0, CR: 0.0}, *r[1:]]):
            fm = FakeEngine()
            fm.report_rows = rows(fm.report_rows) if callable(rows) else rows
            self.assertEqual(_code(self, lambda: _statement(fm)), "statement_report_shape")

    def test_float_sums_of_the_report_print_exactly(self):
        fm = FakeEngine()
        fm.report_rows[1][DR] = 0.1
        fm.report_rows[3][DR] = 0.1
        fm.report_rows[2][CR] = 0.2
        fm.report_rows[3][CR] = 0.2
        fm.report_rows[0][DR] = 0.0
        fm.report_rows[4].update({DR: 0.1, CR: 0.2})
        fm.ledger = [_gle("2026-11-03", "0.1", "0"), _gle("2026-11-10", "0", "0.2")]
        doc = _statement(fm)
        self.assertIn("Credit in your favour", doc)
        self.assertIn("0.10", doc)

    def test_a_negative_float_zero_is_printed_as_zero(self):
        fm = FakeEngine()
        fm.report_rows = [fm.report_rows[0], {"account": "'Total'", DR: -0.0, CR: 0.0},
                          {"account": "'Closing'", DR: 1000.0, CR: -0.0}]
        fm.ledger, fm.gl_meta = [_gle("2026-01-01", "1000", "0")], {}
        self.assertIn("1,000.00", _statement(fm))

    def test_an_engine_error_becomes_a_stable_code_without_its_message(self):
        for path, code in (("frappe.desk.query_report.run", "statement_report_failed"),):
            fm = FakeEngine()
            real = fm.get_attr

            def failing(p, real=real, path=path):
                if p != path:
                    return real(p)
                return lambda *a, **k: (_ for _ in ()).throw(ValueError("tabGL Entry frappe"))

            fm.get_attr = failing
            with self.assertRaises(DocumentReadRefused) as caught:
                _statement(fm)
            self.assertEqual(caught.exception.code, code)
            self.assertNotIn("frappe", str(caught.exception).lower())
            self.assertNotIn("GL Entry", str(caught.exception))

    def test_the_request_context_is_never_read(self):
        # No engine function that fills arguments from the request is called any more.
        fm = FakeEngine()
        fm.form_dict = {"cost_center": "Main - ANT", "party": "CUST-0008"}
        self.assertIn("2,750.00", _statement(fm))
        self.assertNotIn("form_dict", inspect.getsource(reader))

    def test_an_unknown_currency_is_the_renderers_refusal(self):
        fm = FakeEngine()
        fm.records[("Account", ACC)]["account_currency"] = "XYZ"
        self.assertEqual(_code(self, lambda: _statement(fm)), "statement_currency_unsupported")

    def test_the_records_own_names_are_used_not_the_asked_strings(self):
        # Review low (a): the database finds a record by another case; everything after the
        # lookup uses the record's own name, so the statement is the record's, not the request's.
        fm = FakeEngine()
        doc = _statement(fm, account=ACC.lower(), customer=CUST.lower())
        self.assertIn("2,750.00", doc)
        run = json.loads(next(c for c in fm.calls if c[0] == "run")[2])
        self.assertEqual((run["account"], run["party"]), ([ACC], [CUST]))
        sums = [json.loads(c[2]) for c in fm.calls if c[0] == "get_list"
                and c[3][0].startswith("sum(")]
        self.assertEqual({(f["account"], f["party"]) for f in sums}, {(ACC, CUST)})
        self.assertNotIn(CUST.lower(), doc)

    def test_a_record_without_a_name_is_hidden(self):
        fm = FakeEngine()
        fm.records[("Account", ACC)]["name"] = None
        self.assertEqual(_code(self, lambda: _statement(fm)), "document_not_available")

    def test_any_other_lookup_error_gives_the_one_answer_without_its_text(self):
        # Review low (b).
        for doctype in ("Payment Entry", "Account"):
            with self.subTest(doctype=doctype):
                fm = FakeEngine()
                real = fm.get_doc
                fm.get_doc = lambda d, n, real=real, doctype=doctype: (
                    (_ for _ in ()).throw(ValueError("tabPayment Entry frappe"))
                    if d == doctype else real(d, n))
                call = (lambda: _receipt(fm)) if doctype == "Payment Entry" \
                    else (lambda: _statement(fm))
                with self.assertRaises(DocumentReadRefused) as caught:
                    call()
                self.assertEqual(str(caught.exception),
                                 "document_not_available: the document is not available")

    def test_more_entries_than_the_cap_are_refused_before_they_are_read(self):
        # Review medium 4: refused right after the report, before the entries' own reads.
        fm = FakeEngine()
        with mock.patch.object(reader, "MAX_ENTRIES", 1):
            self.assertEqual(_code(self, lambda: _statement(fm)), "statement_too_long")
        self.assertFalse([c for c in fm.calls if c[0] == "get_list"])
        fm = FakeEngine()
        with mock.patch.object(reader, "MAX_ENTRIES", 2):
            self.assertIn("2,750.00", _statement(fm))
        self.assertEqual(reader.MAX_ENTRIES, 5000)  # the renderer's own cap

    def test_the_entries_are_put_in_date_order(self):
        # Eldon's #939 item 14: the report groups by document number, so a payment cancelled
        # later (its reversal booked on the cancel date) sits before an invoice dated between.
        fm = FakeEngine()
        rev = fm._row("GLE-3", datetime.date(2026, 11, 25), "Payment Entry", "Receive",
                      "PAY-0042", 4000.0, 0.0)
        inv2 = fm._row("GLE-4", datetime.date(2026, 11, 12), "Sales Invoice", "Sales Invoice",
                       "INV-0102", 100.0, 0.0)
        fm.report_rows[3:3] = [rev, inv2]
        fm.report_rows[-2].update({DR: 9850.0})
        fm.report_rows[-1].update({DR: 10850.0})
        fm.gl_meta.update({"GLE-3": (CO, 0, "SAR"), "GLE-4": (CO, 0, "SAR")})
        fm.ledger += [_gle("2026-11-25", "4000", "0"), _gle("2026-11-12", "100", "0")]
        doc = _statement(fm)
        body = doc[doc.index("<tbody>"):]
        self.assertEqual(re.findall(r"2026-11-\d\d", body),
                         ["2026-11-03", "2026-11-10", "2026-11-12", "2026-11-25"])
        self.assertIn("6,850.00", doc)

    def test_a_period_ending_before_it_starts_is_refused_before_any_read(self):
        # Eldon's #939 item 19, part 2.
        fm = FakeEngine()
        self.assertEqual(_code(self, lambda: _statement(fm, from_date="2026-11-30",
                                                        to_date="2026-11-01")),
                         "document_request_invalid")
        self.assertFalse([c for c in fm.calls if c[0] in ("get_doc", "run", "get_list")])
        one_day = FakeEngine()  # one day passes the request check (the stand-in's report then
        # still holds November's entries, which the renderer refuses as outside the period)
        self.assertEqual(_code(self, lambda: _statement(one_day, from_date="2026-11-30",
                                                        to_date="2026-11-30")),
                         "statement_entry_outside_period")


class TestRequests(unittest.TestCase):
    def test_an_unknown_kind_is_refused_with_a_stable_code(self):
        for kind in ("quotation", "tax_invoice", "", None, ["payment_receipt"]):
            with self.subTest(kind=kind):
                self.assertEqual(_code(self, lambda: reader.render_document_for_user(
                    kind, {}, frappe_module=FakeEngine())), "document_kind_unsupported")

    def test_a_caller_supplied_user_role_or_extra_key_is_refused(self):
        for extra in ({"user": "Administrator"}, {"role": "System Manager"},
                      {"ignore_permissions": True}, {"categorize_by": "x"}):
            with self.subTest(extra=extra):
                self.assertEqual(_code(self, lambda: _receipt(FakeEngine(), **extra)),
                                 "document_request_invalid")
                self.assertEqual(_code(self, lambda: _statement(FakeEngine(), **extra)),
                                 "document_request_invalid")

    def test_request_text_follows_the_shared_text_rule(self):
        for bad in ("PAY\u202e0042", "", 5, None, "x" * 141):
            with self.subTest(bad=bad):
                self.assertEqual(_code(self, lambda: _receipt(FakeEngine(), bad)),
                                 "document_request_invalid")
        for key, bad in (("from_date", "2026-13-01"), ("to_date", "30/11/2026"),
                         ("customer", "C\u200b1")):
            with self.subTest(key=key):
                self.assertEqual(_code(self, lambda: _statement(FakeEngine(), **{key: bad})),
                                 "document_request_invalid")

    def test_refusals_never_echo_the_request(self):
        fm = FakeEngine()
        with self.assertRaises(DocumentReadRefused) as caught:
            _receipt(fm, "SECRET-NAME")
        self.assertNotIn("SECRET", str(caught.exception))

    def test_the_reader_bypasses_no_permission(self):
        source = inspect.getsource(reader)
        for word in ("ignore_permissions", "get_all(", "db.get_value", "db.sql", "Markup",
                     "set_user", "flags.ignore", "ignore_account_permission", "erpnext.",
                     "hrms.", "import_module", "__import__"):
            self.assertNotIn(word, source)

    def test_engine_messages_are_cleared_after_every_answer(self):
        # Eldon's #939 item 22: a caught "not found" still leaves its message in the engine.
        for call, refused in ((lambda fm: _receipt(fm), False),
                              (lambda fm: _receipt(fm, "PAY-9999"), True),
                              (lambda fm: _statement(fm), False),
                              (lambda fm: _statement(fm, customer="CUST-9999"), True),
                              (lambda fm: _statement(fm, to_date="2026-11-31"), True)):
            fm = FakeEngine()
            if refused:
                with self.assertRaises(ValueError):
                    call(fm)
            else:
                call(fm)
            self.assertEqual(fm.cleared, 1)
            self.assertEqual(fm.calls[-1], ("clear_messages",))

    def test_fields_the_user_may_not_read_are_removed_first(self):
        # Eldon's #939 item 9: a hidden tax number does not print; a hidden amount refuses.
        fm = FakeEngine()
        fm.records[("Company", CO)].hidden = ("tax_id",)
        self.assertNotIn("300000000000003", _receipt(fm))
        self.assertIn("300000000000003", _receipt(FakeEngine()))
        fm = FakeEngine()
        fm.records[("Payment Entry", "PAY-0042")].hidden = ("paid_amount", "received_amount")
        with self.assertRaises(ValueError):
            _receipt(fm)

    def test_branding_is_neutral_until_a_per_company_source_exists(self):
        self.assertNotIn("branding", inspect.signature(reader.render_document_for_user).parameters)
        doc = _receipt(FakeEngine())
        self.assertNotIn('<img class="brand-logo', doc)
        self.assertNotIn('<div class="brand-name', doc)


class _Fatal(BaseException):
    """WeasyPrint's FatalURLFetchingError is a BaseException."""


class TestPdfFetchesNothing(unittest.TestCase):
    def setUp(self):
        # The WeasyPrint call runs in the worker's child (ERP-025 slice 7c); these tests run that same call in this
        # process, so the mocked library below is the one it sees. test_erp_025_render_worker covers the child.
        p = mock.patch.object(render_worker, "render_pdf", render_worker.render_here)
        p.start()
        self.addCleanup(p.stop)

    def test_every_worker_refusal_becomes_the_readers_refusal_with_its_code(self):
        for code in render_worker.CODES + ("document_pdf_too_long",):
            with self.subTest(code=code), mock.patch.object(render_worker, "render_pdf",
                                                            side_effect=render_worker.RenderRefused(code)):
                self.assertEqual(_code(self, lambda: reader.render_document_pdf("<html></html>")), code)

    def test_without_the_pdf_library_the_pdf_is_refused(self):
        with mock.patch.dict("sys.modules", {"weasyprint": None}), self.assertRaises(DocumentReadRefused) as caught:
            reader.render_document_pdf("<html></html>")
        self.assertEqual((caught.exception.code, caught.exception.lock), ("document_pdf_unavailable", "no_library"))

    def test_the_lock_word_is_carried_and_only_for_the_unavailable_code(self):
        """#1183 L5: the worker's word for why reaches the hook's log line; no other code carries one."""
        for code, word, kept in (("document_pdf_unavailable", "landlock", "landlock"),
                                 ("document_pdf_unavailable", "made_up", None),
                                 ("document_pdf_failed", "landlock", None)):
            refusal = render_worker.RenderRefused(code)
            refusal.reason = word  # set past the worker's own check: the reader checks again
            with self.subTest(code=code, word=word), mock.patch.object(render_worker, "render_pdf",
                                                                     side_effect=refusal), \
                    self.assertRaises(DocumentReadRefused) as caught:
                reader.render_document_pdf("<html></html>")
            self.assertEqual((caught.exception.code, caught.exception.lock), (code, kept))
            self.assertNotIn(word, str(caught.exception))

    def test_the_fetcher_allows_data_only_and_stops_on_any_other_url(self):
        captured = {}

        class URLFetcher:
            def __init__(self, **kwargs):
                captured.update(kwargs)

        class HTML:
            def __init__(self, **kwargs):
                captured["html"] = kwargs

            def write_pdf(self, finisher=None):
                return b"%PDF-1.7 synthetic"

        weasy = type("W", (), {"HTML": HTML})
        urls = type("U", (), {"URLFetcher": URLFetcher, "FatalURLFetchingError": _Fatal})
        with mock.patch.dict("sys.modules", {"weasyprint": weasy, "weasyprint.urls": urls}):
            self.assertEqual(reader.render_document_pdf("<html></html>"), b"%PDF-1.7 synthetic")
        self.assertEqual(captured["allowed_protocols"], {"data"})
        self.assertIs(captured["fail_on_errors"], True)
        self.assertIs(captured["allow_redirects"], False)
        self.assertIsNone(captured["html"]["base_url"])
        self.assertIsInstance(captured["html"]["url_fetcher"], URLFetcher)

    def test_the_producer_name_is_left_out_of_the_file(self):
        # Review low (c): the PDF keeps no producer name or version.
        seen = {}

        class HTML:
            def __init__(self, **kwargs):
                pass

            def write_pdf(self, finisher=None):
                pdf = type("P", (), {"info": {"Title": "x", "Producer": "WeasyPrint 70.0"}})()
                finisher(object(), pdf)
                seen.update(pdf.info)
                return b"%PDF-1.7 synthetic"

        weasy = type("W", (), {"HTML": HTML})
        urls = type("U", (), {"URLFetcher": lambda **kw: object(), "FatalURLFetchingError": _Fatal})
        with mock.patch.dict("sys.modules", {"weasyprint": weasy, "weasyprint.urls": urls}):
            reader.render_document_pdf("<html></html>")
        self.assertEqual(seen, {"Title": "x"})

    def test_a_statement_longer_than_the_pdf_cap_is_refused_before_rendering(self):
        # Review medium 4, cap lowered to 500 in slice 7c (ADR-0145 3.1), then 250 (card 32): 250 print, 251 do not.
        from change_engine.tests import test_erp_025_customer_statement as stmt

        started = []

        class HTML:
            def __init__(self, **kwargs):
                started.append(1)

            def write_pdf(self, finisher=None):
                return b"%PDF-1.7 synthetic"

        weasy = type("W", (), {"HTML": HTML})
        urls = type("U", (), {"URLFetcher": lambda **kw: object(), "FatalURLFetchingError": _Fatal})
        self.assertEqual(reader.PDF_MAX_STATEMENT_ENTRIES, 250)
        for count, ok in ((0, True), (250, True), (251, False)):
            with self.subTest(count=count):
                data = stmt._statement()
                data["entries"] = [stmt._entry("2026-11-03", "Sales Invoice", "Sales Invoice",
                                               f"INV-{i:05d}", dr="1.00") for i in range(count)]
                data["total"] = {DR: f"{count}.00", CR: "0.00"}
                data.update(stmt._close(f"{1000 + count}.00", "0.00"))
                html = reader.render_customer_statement_html(data)
                started.clear()
                with mock.patch.dict("sys.modules", {"weasyprint": weasy, "weasyprint.urls": urls}):
                    if ok:
                        reader.render_document_pdf(html)
                    else:
                        self.assertEqual(_code(self, lambda: reader.render_document_pdf(html)),
                                         "document_pdf_too_long")
                self.assertEqual(bool(started), ok)

    def test_output_that_is_not_a_pdf_is_refused(self):
        class HTML:
            def __init__(self, **kwargs):
                pass

            def write_pdf(self, finisher=None):
                return b"<html>"

        weasy = type("W", (), {"HTML": HTML})
        urls = type("U", (), {"URLFetcher": lambda **kw: object(), "FatalURLFetchingError": _Fatal})
        with mock.patch.dict("sys.modules", {"weasyprint": weasy, "weasyprint.urls": urls}):
            self.assertEqual(_code(self, lambda: reader.render_document_pdf("<html></html>")),
                             "document_pdf_failed")

    def test_a_refused_url_becomes_a_refusal_not_a_base_exception(self):
        class HTML:
            def __init__(self, **kwargs):
                pass

            def write_pdf(self, finisher=None):
                raise _Fatal('Error fetching "file:///etc/passwd"')

        weasy = type("W", (), {"HTML": HTML})
        urls = type("U", (), {"URLFetcher": lambda **kw: object(), "FatalURLFetchingError": _Fatal})
        with mock.patch.dict("sys.modules", {"weasyprint": weasy, "weasyprint.urls": urls}):
            with self.assertRaises(DocumentReadRefused) as caught:
                reader.render_document_pdf("<html></html>")
        self.assertEqual(caught.exception.code, "document_pdf_fetch_refused")
        self.assertNotIn("passwd", str(caught.exception))


def _css() -> str:
    from change_engine.print_formats.document_layout import locked_document_css

    return re.sub(r"\s+", " ", locked_document_css())


class TestLaterPages(unittest.TestCase):
    """Must-hold 4: name and page number on later pages, the closing rows kept with an entry."""

    def test_the_customer_name_repeats_with_the_column_headings(self):
        doc = _statement(FakeEngine())
        head = doc[doc.index("<thead>"):doc.index("</thead>")]
        self.assertIn('<tr class="running-party"><td colspan="5">', head)
        self.assertIn("Gulf Office Supplies", head)

    def test_a_hostile_customer_name_stays_escaped_in_the_heading_row(self):
        fm = FakeEngine()
        fm.records[("Customer", CUST)]["customer_name"] = "</td></tr><tr><th>x"
        head = (doc := _statement(fm))[doc.index("<thead>"):doc.index("</thead>")]
        self.assertIn("&lt;/td&gt;&lt;/tr&gt;", head)

    def test_page_numbers_only_on_the_statement_and_digits_only(self):
        css = _css()
        self.assertIn('[data-document-kind="customer_statement"] { page: statement; }', css)
        self.assertIn('@page statement { @bottom-center { content: counter(page) " / " '
                      "counter(pages); direction: ltr;", css)  # else RTL prints "2 / 1"
        self.assertEqual(css.count("counter(page)"), 1)

    def test_the_balance_rows_never_start_a_page(self):
        # The footer too: else a footer alone on the last page carries no name (bench, 40 entries).
        self.assertIn('[data-document-kind="customer_statement"] tr.grand-row, '
                      '[data-document-kind="customer_statement"] .doc-footer '
                      "{ break-before: avoid; }", _css())

    def test_an_entry_row_is_never_split_across_pages(self):
        # Review medium 2: WeasyPrint split a row at every seam (bench test_08 checks the PDF).
        self.assertIn('[data-document-kind="customer_statement"] .lines-table tr '
                      "{ break-inside: avoid; }", _css())

    def test_no_record_text_in_the_stylesheet(self):
        self.assertNotIn("Gulf", _css())
        self.assertNotIn("string(", _css())


if __name__ == "__main__":
    unittest.main()
