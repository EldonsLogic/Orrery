"""ERP-025 slice 7c part 2: the route's statement, read as the session user, offline (ADR-0145 1.8, 2.2, 3.1).

`document_reader.read_member_statement` and `act_as_hook.member_statement_request` are tested here; the route's
method calls them (test_erp_025_act_as_document). Checked: our record ids map to engine
names only while live; a missing, hidden or other-company record is the one `document_not_available` before any
account is chosen; the one receivable account in the engine's order, an unreadable one counting as absent, no tie
broken by a company default; the hidden-row and hidden-field checks before the count; the cheap count before the
report, refused over the PDF cap; every ledger field asked for is in `LEDGER_FIELDS`. The engine is the recording
stand-in of test_erp_025_document_reader. All data is synthetic.
"""
from __future__ import annotations

import datetime
import json
import unittest
from unittest import mock

from change_engine.api import act_as_hook as hook
from change_engine.print_formats import document_reader as reader
from change_engine.print_formats.document_reader import DocumentReadRefused
from change_engine.tests import test_erp_025_document_reader as base  # the module: its tests are not collected again

ACC, CO, OTHER_CO, CUST = base.ACC, base.CO, base.OTHER_CO, base.CUST
DR, CR = base.DR, base.CR
OTHER_ACC = "1310 - Debtors SAR - OT"
GROUP_ACC = "1311 - Group Debtors SAR - ANT"
CUSTOMER_ID, COMPANY_ID = "rec_01KDQ0V3C70R000000000000C5", "rec_01KDQ0V3C70R000000000000C0"


def setUpModule():
    base.setUpModule()


def tearDownModule():
    base.tearDownModule()


class Engine(base.FakeEngine):
    """The reader's stand-in plus a customer's and group's accounts tables, company defaults and the company list."""

    def __init__(self):
        super().__init__()
        self.records[("Customer", CUST)].update(accounts=[], customer_group="Commercial")
        self.records[("Customer Group", "Commercial")] = base._Doc(name="Commercial", accounts=[])
        self.records[("Company", CO)].update(default_receivable_account=ACC)
        self.records[("Company", OTHER_CO)].update(name=OTHER_CO, default_receivable_account=OTHER_ACC)
        self.records[("Account", OTHER_ACC)] = base._Doc(name=OTHER_ACC, company=OTHER_CO, is_group=0,
                                                         account_type="Receivable", account_currency="SAR")
        self.records[("Account", GROUP_ACC)] = base._Doc(name=GROUP_ACC, company=CO, is_group=0,
                                                         account_type="Receivable", account_currency="SAR")
        self.companies = [CO]  # the companies the session user's list call returns
        # The reader's decoys on another account and in another company are this customer's entries too: the route's
        # statement refuses them (tests below add them back where they are the point)
        self.ledger = [r for r in self.ledger if r["account"] == ACC and r["company"] == CO or r["party"] != CUST
                       or r["party_type"] != "Customer"]

    def get_list(self, doctype, filters=None, fields=None, limit_page_length=None):
        if doctype == "Company":
            self.calls.append(("get_list", doctype, None, fields))
            if ("Company", "list", "") in self.denied:
                raise base._Denied("Company")
            return [{"name": name} for name in self.companies]
        return super().get_list(doctype, filters=filters, fields=fields, limit_page_length=limit_page_length)


class _Row:
    """A child row as the engine gives it (frappe ``Document.get``, read in the pinned image): a truthy second argument
    that is not a dict is the default, a deleted field is a missing key, and ``in`` does not work."""

    def __init__(self, **values):
        self.__dict__.update(values)

    def get(self, key, filters=None, limit=None, default=None):
        if filters:
            default = filters
        return self.__dict__.get(key, default)


class LimitedEngine(Engine):
    """The stand-in with the framework's User Permission filter on the ledger's account (``db_query.py``
    ``add_user_permissions``, read in the pinned image): a permission on Account that applies to every record type
    or to ledger entries keeps only the entries of the accounts it names; one for another record type keeps all."""

    def _keep(self, row, filters):
        docs = {g.get("doc") for g in self.user_permissions.get("Account", [])
                if g.get("applicable_for") in (None, "", "GL Entry")}
        return (not docs or row["account"] in docs) and super()._keep(row, filters)


def _read(fm, **overrides):
    request = {"customer": CUST, "from_date": "2026-11-01", "to_date": "2026-11-30", **overrides}
    return reader.read_member_statement({k: v for k, v in request.items() if v is not None}, frappe_module=fm)


def _code(test, fm, **overrides):
    with test.assertRaises(ValueError) as caught:
        _read(fm, **overrides)
    return caught.exception.code


def _ledger_reads(fm):
    return [c for c in fm.calls if c[0] == "run" or (c[0] == "get_list" and c[1] == "GL Entry")]


def _counts(fm):
    return [c for c in fm.calls if c[0] == "get_list" and c[3] == ["count(name) as value"]]


class TestTheOneAccount(unittest.TestCase):
    def test_the_company_default_prints_with_its_entry_count(self):
        fm = Engine()
        html, entries = _read(fm)
        self.assertEqual(entries, 2)
        for text in ("INV-0101", "PAY-0042", "Gulf Office Supplies"):
            self.assertIn(text, html)
        run = [c for c in fm.calls if c[0] == "run"]
        self.assertEqual(json.loads(run[0][2])["account"], [ACC])

    def test_the_customers_row_then_its_groups_row_come_before_the_default(self):
        for where in ("customer", "group"):
            with self.subTest(where=where):
                fm = Engine()
                key = ("Customer", CUST) if where == "customer" else ("Customer Group", "Commercial")
                fm.records[key]["accounts"] = [{"company": CO, "account": GROUP_ACC},
                                               {"company": OTHER_CO, "account": OTHER_ACC}]
                # the stand-in's entries are on ACC, so the statement is refused; the account it chose is in the check
                self.assertEqual(_code(self, fm), reader.OTHER_ACCOUNT)
                other = [json.loads(c[2]) for c in _counts(fm) if "account" in json.loads(c[2])]
                self.assertEqual(other[0]["account"], ["!=", GROUP_ACC])

    def test_an_unreadable_account_counts_as_absent_and_never_falls_through(self):
        fm = Engine()
        fm.records[("Customer", CUST)]["accounts"] = [{"company": CO, "account": GROUP_ACC}]
        fm.denied.add(("Account", "read", GROUP_ACC))  # the company default ACC stays readable
        self.assertEqual(_code(self, fm), "statement_account_not_receivable")
        self.assertEqual(_ledger_reads(fm), [])

    def test_a_table_or_group_the_user_may_not_read_gives_no_account(self):
        for case in ("table hidden", "group unreadable", "company unreadable", "default hidden", "two rows",
                     "row company hidden", "row account hidden"):
            with self.subTest(case=case):
                fm = Engine()
                if case == "table hidden":
                    fm.records[("Customer", CUST)].hidden = ("accounts",)
                elif case == "group unreadable":
                    fm.denied.add(("Customer Group", "read", "Commercial"))
                elif case == "company unreadable":  # listed, but its record may not be read
                    fm.denied.add(("Company", "read", CO))
                elif case == "default hidden":
                    fm.records[("Company", CO)].hidden = ("default_receivable_account",)
                elif case == "two rows":
                    fm.records[("Customer", CUST)]["accounts"] = [{"company": CO, "account": ACC},
                                                                  {"company": CO, "account": GROUP_ACC}]
                elif case == "row company hidden":  # the engine deletes a hidden child field: the row has no company
                    fm.records[("Customer", CUST)]["accounts"] = [{"account": GROUP_ACC}]
                else:
                    fm.records[("Customer", CUST)]["accounts"] = [{"company": CO}]
                self.assertEqual(_code(self, fm), "statement_account_not_receivable")
                self.assertEqual(_ledger_reads(fm), [])

    def test_a_blank_account_falls_through_and_a_hidden_field_never_does(self):
        advance = "2110 - Advances - ANT"
        cases = (("customer", [_Row(company=CO, account=None, advance_account=advance)], 2),
                 ("customer", [_Row(company=CO, account="")], 2),
                 ("group", [_Row(company=CO, account=None, advance_account=advance)], 2),
                 ("customer", [_Row(company=OTHER_CO, account=None)], 2),  # another company's blank row
                 ("customer", [_Row(company=CO, account=None), _Row(company=CO, account=ACC)], None),  # two rows
                 ("customer", [_Row(account=GROUP_ACC)], None),  # the row's company is gone
                 ("customer", [_Row(company=CO, account=ACC), _Row(account=None)], None),  # another row's company
                 ("customer", [_Row(company=CO, advance_account=advance)], None),  # the account is gone
                 ("group", [_Row(company=CO)], None))
        for where, rows, entries in cases:
            with self.subTest(where=where, rows=[vars(row) for row in rows]):
                fm = Engine()
                key = ("Customer", CUST) if where == "customer" else ("Customer Group", "Commercial")
                fm.records[key]["accounts"] = rows
                if entries is None:
                    self.assertEqual(_code(self, fm), "statement_account_not_receivable")
                    self.assertEqual(_ledger_reads(fm), [])
                else:
                    self.assertEqual(_read(fm)[1], entries)  # the company default, as the engine goes on to it

    def test_two_companies_are_told_apart_only_by_the_customers_own_entries(self):
        fm = Engine()
        fm.companies = [CO, OTHER_CO]
        html, entries = _read(fm)  # the ledger holds this customer's entries on ACC only
        self.assertEqual(entries, 2)
        tie = [json.loads(c[2]) for c in _counts(fm) if "account" not in json.loads(c[2])]
        self.assertEqual(tie, [{"party_type": "Customer", "party": CUST, "company": company,
                                "posting_date": ["<=", "2026-11-30"], "is_cancelled": 0}
                               for company in (CO, OTHER_CO)])  # one per company, on any account
        for both in (True, False):
            with self.subTest(both_have_entries=both):
                fm = Engine()
                fm.companies = [CO, OTHER_CO]
                if both:
                    fm.ledger.append(base._gle("2026-10-01", "1", "0", account=OTHER_ACC, company=OTHER_CO))
                else:
                    fm.ledger = []
                self.assertEqual(_code(self, fm), "statement_account_not_receivable")

    def test_entries_on_another_account_of_the_company_refuse_the_route_statement(self):
        """A moved default or invoices on a second debtors account: the chosen account alone would print a part of
        the customer's ledger as if it were the whole, with a ledger sum that agrees."""
        fm = Engine()
        fm.ledger.append(base._gle("2026-10-01", "5", "0", account="1320 - Other - ANT"))
        self.assertEqual(_code(self, fm), "statement_entries_on_other_account")
        self.assertEqual([c for c in fm.calls if c[0] == "run"], [])
        other = [json.loads(c[2]) for c in _counts(fm) if "account" in json.loads(c[2])]
        self.assertEqual(other[0], {"party_type": "Customer", "party": CUST, "company": CO,
                                    "posting_date": ["<=", "2026-11-30"], "is_cancelled": 0,
                                    "account": ["!=", ACC]})
        for later in (base._gle("2026-12-01", "5", "0", account="1320 - Other - ANT"),
                      base._gle("2026-10-01", "5", "0", account="1320 - Other - ANT", is_cancelled=1),
                      base._gle("2026-10-01", "5", "0", account="1320 - Other - OT", company=OTHER_CO)):
            with self.subTest(entry=later):
                fm = Engine()
                fm.ledger.append(later)
                self.assertEqual(_read(fm)[1], 2)  # after the end, cancelled, or another company's: not this one
        fm = Engine()
        fm.ledger.append(base._gle("2026-10-01", "5", "0", account="1320 - Other - ANT"))
        base._statement(fm)  # the page names its account; it has no such check (slice 6 is unchanged)

    def test_a_company_whose_entries_are_on_another_account_still_counts_in_a_tie(self):
        fm = Engine()
        fm.companies = [CO, OTHER_CO]
        fm.ledger.append(base._gle("2026-10-01", "5", "0", account="1320 - Other - OT", company=OTHER_CO))
        self.assertEqual(_code(self, fm), "statement_account_not_receivable")

    def test_a_named_company_narrows_the_choice_and_must_own_the_account(self):
        fm = Engine()
        fm.companies = [CO, OTHER_CO]
        fm.ledger.append(base._gle("2026-10-01", "1", "0", account=OTHER_ACC, company=OTHER_CO))
        html, entries = _read(fm, company=CO)
        self.assertEqual(entries, 2)
        self.assertNotIn(("get_list", "Company", None, ["name"]), fm.calls)  # only the named one is looked at
        for where in ("company default", "customer row", "group row"):
            with self.subTest(where=where):  # an account of another company for the named one: the one 404 (#1195 L2)
                fm = Engine()
                if where == "company default":
                    fm.records[("Company", CO)]["default_receivable_account"] = OTHER_ACC
                else:
                    key = ("Customer", CUST) if where == "customer row" else ("Customer Group", "Commercial")
                    fm.records[key]["accounts"] = [{"company": CO, "account": OTHER_ACC}]
                self.assertEqual(_code(self, fm, company=CO), "document_not_available")
                self.assertEqual(_ledger_reads(fm), [])

    def test_each_second_account_case_refuses_with_its_own_code_before_the_report(self):
        """Card 25 A: an advance account, a moved default account, a second receivable account and an account in
        another currency not set on the customer each refuse the whole statement, never print the chosen account's
        part. A balance back at zero still refuses (the guard counts entries)."""
        advance = base._Doc(name="2110 - Advances Received - ANT", company=CO, is_group=0, account_type="Receivable",
                            account_currency="SAR")
        usd = base._Doc(name="1312 - Debtors USD - ANT", company=CO, is_group=0, account_type="Receivable",
                        account_currency="USD")
        for case in ("advance", "moved default", "second receivable", "foreign currency", "back at zero"):
            with self.subTest(case=case):
                fm = Engine()
                fm.records[("Account", advance["name"])], fm.records[("Account", usd["name"])] = advance, usd
                if case == "advance":
                    fm.ledger.append(base._gle("2026-10-20", "0", "300", account=advance["name"],
                                               voucher_type="Payment Entry"))
                elif case == "moved default":  # the old entries stay on ACC; the default is now GROUP_ACC
                    fm.records[("Company", CO)]["default_receivable_account"] = GROUP_ACC
                elif case == "second receivable":
                    fm.ledger.append(base._gle("2026-11-10", "40", "0", account=GROUP_ACC))
                elif case == "foreign currency":
                    fm.ledger.append(base._gle("2026-11-12", "10", "0", account=usd["name"], account_currency="USD"))
                else:
                    fm.ledger += [base._gle("2026-09-01", "5", "0", account=GROUP_ACC),
                                  base._gle("2026-09-02", "0", "5", account=GROUP_ACC)]
                self.assertEqual(_code(self, fm), "statement_entries_on_other_account")
                self.assertEqual([c for c in fm.calls if c[0] == "run"], [])  # before the report
                self.assertEqual(len(_counts(fm)), 1)  # the guard's count only: no length count after it

    def test_a_blank_group_goes_on_to_the_company_default_and_a_hidden_one_never_does(self):
        """#1195 review, Low 1: the engine's order goes on to the company default when the customer has no group."""
        for group, entries in ((None, 2), ("", 2), ("hidden", None)):
            with self.subTest(group=group):
                fm = Engine()
                if group == "hidden":
                    fm.records[("Customer", CUST)].hidden = ("customer_group",)
                else:
                    fm.records[("Customer", CUST)]["customer_group"] = group
                if entries is None:
                    self.assertEqual(_code(self, fm), "statement_account_not_receivable")
                    self.assertEqual(_ledger_reads(fm), [])
                else:
                    self.assertEqual(_read(fm)[1], entries)
                    self.assertFalse([c for c in fm.calls if c[1:2] == ("Customer Group",)])

    def test_one_companys_account_of_another_company_does_not_refuse_the_whole_request(self):
        fm = Engine()
        fm.companies = [CO, OTHER_CO]
        fm.records[("Company", OTHER_CO)]["default_receivable_account"] = ACC  # CO's account: absent for OTHER_CO
        self.assertEqual(_read(fm)[1], 2)

    def test_a_tie_the_users_count_may_not_tell_apart_is_no_single_account(self):
        fm = Engine()
        fm.companies = [CO, OTHER_CO]
        fm.denied.add(("GL Entry", "list", ""))  # the tie-break count is refused (a hidden filter field)
        self.assertEqual(_code(self, fm), "statement_account_not_receivable")
        fm = Engine()
        fm.companies = [CO, OTHER_CO]
        fm.get_list = mock.Mock(side_effect=lambda doctype, **kw: [{"name": CO}, {"name": OTHER_CO}]
                                if doctype == "Company" else 1 / 0)
        self.assertEqual(_code(self, fm), "statement_report_failed")  # any other fault keeps its own code

    def test_no_readable_company_or_a_list_fault(self):
        fm = Engine()
        fm.companies = []
        self.assertEqual(_code(self, fm), "statement_account_not_receivable")
        fm = Engine()
        fm.denied.add(("Company", "list", ""))
        self.assertEqual(_code(self, fm), "statement_account_not_receivable")
        fm = Engine()
        fm.get_list = mock.Mock(side_effect=RuntimeError("tabCompany"))
        self.assertEqual(_code(self, fm), "statement_report_failed")


class TestAnAccountPermission(unittest.TestCase):
    """The route's statement counts the customer's entries on the company's other accounts; a User Permission on Account
    that names the chosen account would hide exactly those from that count, so the route refuses any Account
    permission that applies to ledger entries, before any count. The page's statement names its account and keeps
    the exemption."""

    def engine(self, limit, second_account=True):
        fm = LimitedEngine()
        if limit is not None:
            fm.user_permissions = {**fm.user_permissions, "Account": limit}
        if second_account:  # this customer's entry on another account of the company
            fm.ledger.append(base._gle("2026-10-01", "5", "0", account="1320 - Other - ANT"))
        return fm

    def test_a_permission_on_the_chosen_or_another_account_refuses_before_any_count(self):
        for limit in ([{"doc": ACC, "applicable_for": None}], [{"doc": ACC, "applicable_for": ""}],
                      [{"doc": ACC, "applicable_for": "GL Entry"}],
                      [{"doc": ACC, "applicable_for": None}, {"doc": "1320 - Other - ANT", "applicable_for": None}],
                      [{"doc": "1320 - Other - ANT", "applicable_for": None}], [{"doc": None, "applicable_for": None}]):
            for second in (True, False):
                with self.subTest(limit=limit, second_account=second):
                    fm = self.engine(limit, second)
                    self.assertEqual(_code(self, fm), "statement_rows_may_be_hidden")
                    self.assertEqual(_ledger_reads(fm), [])

    def test_a_permission_for_another_record_type_or_none_leaves_the_guard_its_sight(self):
        for limit in ([{"doc": ACC, "applicable_for": "Sales Invoice"}], None):
            with self.subTest(limit=limit):
                self.assertEqual(_code(self, self.engine(limit)), reader.OTHER_ACCOUNT)
                self.assertEqual(_read(self.engine(limit, second_account=False))[1], 2)

    def test_the_page_statement_keeps_its_named_accounts_exemption(self):
        fm = self.engine([{"doc": ACC, "applicable_for": None}])
        base._statement(fm)  # it names its account and has no other-account count (slice 6 is unchanged)


class TestOneAnswerFirst(unittest.TestCase):
    def test_missing_hidden_or_other_company_is_the_one_answer_before_any_choice(self):
        answers = set()
        for case in ("missing customer", "customer read", "company read", "missing company", "ledger read",
                     "ledger report", "ledger print"):
            fm = Engine()
            overrides = {"company": CO}
            if case == "missing customer":
                overrides["customer"] = "CUST-9999"
            elif case == "customer read":
                fm.denied.add(("Customer", "read", CUST))
            elif case == "company read":
                fm.denied.add(("Company", "read", CO))
            elif case == "missing company":
                overrides["company"] = "Nowhere Trading"
            else:
                fm.denied.add(("GL Entry", case.split()[1], ""))
            fm.records[("Customer", CUST)]["accounts"] = [{"company": CO, "account": "9999 - Nowhere"}]  # no account
            fm.role = {"read": 0}  # rows may be hidden: never said before the one answer
            with self.subTest(case=case), self.assertRaises(DocumentReadRefused) as caught:
                _read(fm, **overrides)
            answers.add((caught.exception.code, str(caught.exception)))
            self.assertEqual(_ledger_reads(fm), [])
            self.assertFalse([c for c in fm.calls if c[0] == "get_doc" and c[1] == "Account"])
            self.assertGreaterEqual(fm.cleared, 1)
        self.assertEqual(answers, {("document_not_available", "document_not_available: the document is not available")})

    def test_the_request_has_exactly_its_keys(self):
        for request in ({"customer": CUST, "from_date": "2026-11-01"},
                        {"customer": CUST, "from_date": "2026-11-01", "to_date": "2026-11-30", "account": ACC},
                        {"customer": CUST, "from_date": "2026-11-30", "to_date": "2026-11-01"}):
            with self.subTest(request=request), self.assertRaises(DocumentReadRefused) as caught:
                reader.read_member_statement(request, frappe_module=Engine())
            self.assertEqual(caught.exception.code, "document_request_invalid")


class TestCheckedBeforeTheCountAndTheReport(unittest.TestCase):
    def test_not_receivable_then_hidden_rows_then_hidden_fields_then_the_count(self):
        fm = Engine()
        fm.records[("Account", ACC)]["account_type"] = "Payable"
        fm.role = {"read": 0}
        self.assertEqual(_code(self, fm), "statement_account_not_receivable")
        fm = Engine()
        fm.role = {"read": 0}
        fm.field_levels["voucher_no"] = 1
        self.assertEqual(_code(self, fm), "statement_rows_may_be_hidden")
        self.assertEqual(_ledger_reads(fm), [])
        self.assertFalse([c for c in fm.calls if c[0] == "get_permlevel_access"])  # the row check came first

    def test_each_ledger_field_hidden_in_turn_is_refused_before_the_count(self):
        for field in reader.LEDGER_FIELDS:
            with self.subTest(field=field):
                fm = Engine()
                fm.field_levels[field] = 1
                self.assertEqual(_code(self, fm), "statement_rows_may_be_hidden")
                self.assertEqual(_ledger_reads(fm), [])
                self.assertIn(("get_permlevel_access", "read", fm.session.user), fm.calls)
                fm.read_levels = (0, 1)  # the same user given read on that level prints
                self.assertEqual(_read(fm)[1], 2)

    def test_the_company_currency_sides_are_checked_by_name(self):
        for field in ("debit", "credit"):  # the report nets and sides its rows on them
            with self.subTest(field=field):
                fm = Engine()
                fm.field_levels[field] = 1
                self.assertEqual(_code(self, fm), "statement_rows_may_be_hidden")
                self.assertEqual(_ledger_reads(fm), [])

    def test_a_field_the_engine_lacks_or_a_fault_is_refused(self):
        fm = Engine()
        del fm.field_levels["voucher_subtype"]
        self.assertEqual(_code(self, fm), "statement_rows_may_be_hidden")
        fm = Engine()
        fm.read_levels = None  # list(None) raises
        self.assertEqual(_code(self, fm), "statement_balance_failed")

    def test_the_html_statement_has_the_field_check_and_no_count(self):
        fm = base.FakeEngine()
        fm.field_levels["posting_date"] = 2
        with self.assertRaises(ValueError) as caught:
            base._statement(fm)
        self.assertEqual(caught.exception.code, "statement_rows_may_be_hidden")
        fm = base.FakeEngine()
        base._statement(fm)
        self.assertEqual(_counts(fm), [])  # the page keeps MAX_ENTRIES; the PDF cap is the route's


class TestTheCheapCount(unittest.TestCase):
    def test_over_the_pdf_cap_is_refused_before_the_report(self):
        fm = Engine()
        with mock.patch.object(reader, "PDF_MAX_STATEMENT_ENTRIES", 1):
            self.assertEqual(_code(self, fm), "document_pdf_too_long")
        self.assertEqual([c for c in fm.calls if c[0] == "run"], [])
        count = [c for c in _counts(fm) if "between" in c[2]]
        self.assertEqual(len(count), 1)
        self.assertEqual(json.loads(count[0][2]), {
            "account": ACC, "party_type": "Customer", "party": CUST, "company": CO,
            "posting_date": ["between", ["2026-11-01", "2026-11-30"]], "is_cancelled": 0})
        with mock.patch.object(reader, "PDF_MAX_STATEMENT_ENTRIES", 2):
            self.assertEqual(_read(Engine())[1], 2)  # exactly the cap prints

    def test_a_finance_book_entry_up_to_the_end_refuses_before_the_report(self):
        """The report leaves finance-book entries out and the ledger sum keeps them, so a pair that nets to zero would
        print neither with sums that agree: the route refuses any such entry up to the end date."""
        pair = [base._gle(day, dr, cr, finance_book="ERP025 Book") for day, dr, cr in
                (("2026-10-02", "75", "0"), ("2026-11-03", "0", "75"))]
        refused = "statement_finance_book_entry"  # its own code (#1221 review, Low 2)
        for entries, code in ((pair, refused), (pair[:1], refused),
                              ([base._gle("2026-12-01", "5", "0", finance_book="ERP025 Book")], None),
                              ([dict(row, finance_book="") for row in pair], None)):  # a blank book is none
            with self.subTest(entries=entries):
                fm = Engine()
                fm.ledger += entries
                if code is None:
                    self.assertEqual(_read(fm)[1], 2)  # after the end date, or no book: not this check's
                else:
                    self.assertEqual(_code(self, fm), code)
                    self.assertEqual([c for c in fm.calls if c[0] == "run"], [])
                    self.assertEqual(json.loads(_counts(fm)[-1][2])["finance_book"], ["is", "set"])
        fm = Engine()
        fm.ledger += pair
        base._statement(fm)  # the page names its account; slice 6 is unchanged

    @staticmethod
    def _engine(case):
        """The stand-in with the engine's own report for one case (its ``get_accountwise_gle``, read in the pinned
        image, run on these rows): an entry marked as opening goes into the opening and the closing row, never into
        the entries or the total, and the closing is netted each time one is added."""
        day = lambda d: datetime.date(2026, 11, d)  # noqa: E731
        rows, ledger, opening, total, closing = {
            # a period entry, then an opening entry: the netted closing no longer equals opening + total
            "after": ([("GLE-A", 3, "100", "0")], [("2026-11-10", "0", "30")], (0, 30), (100, 0), (70, 0)),
            # an opening entry first: the sums agree, the entry is left off the page
            "before": ([("GLE-A", 3, "100", "0")], [("2026-11-01", "0", "30")], (0, 30), (100, 0), (100, 30)),
            "two then after": ([("GLE-A", 3, "50", "0"), ("GLE-B", 5, "0", "20")], [("2026-11-10", "100", "0")],
                               (100, 0), (50, 20), (130, 0)),
            "first then two": ([("GLE-A", 3, "50", "0"), ("GLE-B", 5, "0", "20")], [("2026-11-02", "100", "0")],
                               (100, 0), (50, 20), (150, 20)),
        }[case]
        fm = Engine()
        fm.report_rows = [
            {"account": "'Opening'", DR: float(opening[0]), CR: float(opening[1])},
            *(fm._row(name, day(d), "Sales Invoice", "Sales Invoice", f"INV-{name}", float(dr), float(cr))
              for name, d, dr, cr in rows),
            {"account": "'Total'", DR: float(total[0]), CR: float(total[1])},
            {"account": "'Closing (Opening + Total)'", DR: float(closing[0]), CR: float(closing[1])}]
        fm.gl_meta = {name: (CO, 0, "SAR") for name, *_ in rows}
        fm.ledger = [*(base._gle(f"2026-11-{d:02d}", dr, cr) for _, d, dr, cr in rows),
                     *(base._gle(when, dr, cr, voucher_type="Journal Entry", is_opening="Yes")
                       for when, dr, cr in ledger)]
        return fm

    CASES = {"after": "statement_balance_disagrees", "before": "70.00",
             "two then after": "statement_balance_disagrees", "first then two": "130.00"}

    def test_an_opening_entry_in_the_period_always_refuses_the_route_before_the_report(self):
        """#1221 review, Medium 2: whatever the order of the dates, a live opening entry in the period refuses with its
        own code before the report. The page's statement is unchanged: it prints in two of the four cases (the entry
        left off, the opening not the first day's balance) and refuses by the sums in the other two."""
        for case, page in self.CASES.items():
            with self.subTest(case=case):
                fm = self._engine(case)
                self.assertEqual(_code(self, fm), reader.OPENING_IN_PERIOD)
                self.assertEqual([c for c in fm.calls if c[0] == "run"], [])
                count = json.loads(_counts(fm)[-1][2])
                self.assertEqual(count, {"account": ACC, "party_type": "Customer", "party": CUST, "company": CO,
                                         "posting_date": ["between", ["2026-11-01", "2026-11-30"]],
                                         "is_cancelled": 0, "is_opening": "Yes"})
                fm = self._engine(case)
                if page.startswith("statement_"):
                    with self.assertRaises(ValueError) as caught:
                        base._statement(fm)
                    self.assertEqual(caught.exception.code, page)
                else:
                    self.assertIn(page, base._statement(fm))  # the arithmetic alone does not see it

    def test_a_cancelled_or_earlier_opening_entry_still_prints(self):
        """A cancelled opening entry is left out like the report leaves it out; one dated before the period is part of
        the opening, as the engine makes it."""
        fm = self._engine("before")
        fm.ledger[-1]["is_cancelled"] = 1
        fm.report_rows[0] = {"account": "'Opening'", DR: 0.0, CR: 0.0}
        fm.report_rows[-1] = {"account": "'Closing (Opening + Total)'", DR: 100.0, CR: 0.0}
        self.assertIn("100.00", _read(fm)[0])
        fm = self._engine("before")
        fm.ledger[-1]["posting_date"] = "2026-10-15"
        html, entries = _read(fm)
        self.assertEqual(entries, 1)
        self.assertIn("70.00", html)
        fm = Engine()  # the stand-in's own ledger holds an opening entry on 2026-01-01
        self.assertTrue(any(r.get("is_opening") == "Yes" for r in fm.ledger))
        self.assertEqual(_read(fm)[1], 2)

    def test_the_readers_count_after_the_report_stays_a_second_line(self):
        fm = Engine()
        fm.ledger = []  # the cheap count says 0; the report still gives two entries
        with mock.patch.object(reader, "PDF_MAX_STATEMENT_ENTRIES", 1):
            self.assertEqual(_code(self, fm), "document_pdf_too_long")
        self.assertEqual(len([c for c in fm.calls if c[0] == "run"]), 1)

    def test_a_count_that_is_not_a_count_or_a_refused_list(self):
        for got, code in ((mock.Mock(return_value=[{"value": "3"}]), "statement_report_failed"),
                          (mock.Mock(return_value=[{"value": -1}]), "statement_report_failed"),
                          (mock.Mock(side_effect=base._Denied("tabGL Entry")), "document_not_available"),
                          (mock.Mock(side_effect=RuntimeError("tabGL Entry")), "statement_report_failed")):
            with self.subTest(got=got):
                fm = Engine()
                real = fm.get_list
                fm.get_list = lambda doctype, fields=None, got=got, real=real, **kw: (
                    got() if fields == ["count(name) as value"] else real(doctype, fields=fields, **kw))
                self.assertEqual(_code(self, fm), code)
                self.assertEqual([c for c in fm.calls if c[0] == "run"], [])

    def test_every_ledger_field_the_reader_asks_for_is_checked(self):
        fm = Engine()
        _read(fm)
        asked = set()
        for call in fm.calls:
            if call[0] == "get_list" and call[1] == "GL Entry":
                asked |= set(json.loads(call[2]))
                asked |= {f for f in call[3] if "(" not in f} | {f.split("(")[1].split(")")[0] for f in call[3]
                                                                  if "(" in f}
        asked -= {"name"}
        self.assertLessEqual(asked, set(reader.LEDGER_FIELDS))
        html_fields = {"voucher_type", "voucher_subtype", "voucher_no", "account", "party_type", "party",
                       "posting_date", base.DR, base.CR}  # read from each report row
        self.assertLessEqual(html_fields, set(reader.LEDGER_FIELDS))


class _Db:
    def __init__(self, rows, fail=None):
        self.rows, self.fail, self.queries = rows, fail, []

    def sql(self, query, values=None):
        self.queries.append((query, values))
        if self.fail:
            raise self.fail
        return self.rows.get(values, [])


class TestRecordIds(unittest.TestCase):
    def mapped(self, db, data):
        with mock.patch.object(hook, "frappe", mock.Mock(db=db)):
            return hook.member_statement_request(data)

    def test_live_ids_map_to_engine_names_and_the_dates_pass_unchanged(self):
        db = _Db({(CUSTOMER_ID, "customer"): [(CUST,)], (COMPANY_ID, "company"): [(CO,)]})
        body = {"kind": "customer_statement", "customer": CUSTOMER_ID, "from_date": "2026-11-01",
                "to_date": "2026-11-30"}
        self.assertEqual(self.mapped(db, body), {"customer": CUST, "from_date": "2026-11-01", "to_date": "2026-11-30"})
        self.assertEqual(self.mapped(db, {**body, "company": COMPANY_ID})["company"], CO)
        for query, _ in db.queries:
            self.assertIn("AND entity = %s AND live = 1", query)  # a retired id never maps to a new record's name

    def test_a_missing_retired_malformed_or_crossed_id_is_the_one_answer(self):
        db = _Db({(CUSTOMER_ID, "customer"): [(CUST,)], (COMPANY_ID, "company"): [(CO,)]})
        body = {"customer": CUSTOMER_ID, "from_date": "2026-11-01", "to_date": "2026-11-30"}
        for change in ({"customer": "rec_01KDQ0V3C70R000000000000ZZ"}, {"customer": CUST},
                       {"customer": CUSTOMER_ID.lower()}, {"customer": CUSTOMER_ID + " "},
                       {"customer": COMPANY_ID}, {"company": CUSTOMER_ID}, {"customer": "rec_" + "I" * 26}):
            with self.subTest(change=change), self.assertRaises(DocumentReadRefused) as caught:
                self.mapped(db, {**body, **change})
            self.assertEqual((caught.exception.code, str(caught.exception)),
                             ("document_not_available", "document_not_available: the document is not available"))
        self.assertTrue(all(values[0].startswith("rec_") and len(values[0]) == 30 for _, values in db.queries))

    def test_an_id_that_is_not_a_plain_string_is_the_one_answer_before_any_lookup(self):
        class Text(str):
            pass

        db = _Db({(CUSTOMER_ID, "customer"): [(CUST,)]})
        with mock.patch.object(hook, "frappe", mock.Mock(db=db)):
            for value in (None, 7, [CUSTOMER_ID], CUSTOMER_ID.encode(), Text(CUSTOMER_ID)):
                with self.subTest(value=value), self.assertRaises(DocumentReadRefused) as caught:
                    hook._record_name("customer", value)
                self.assertEqual(caught.exception.code, "document_not_available")
        self.assertEqual(db.queries, [])

    def test_two_rows_or_a_lookup_fault(self):
        with self.assertRaises(DocumentReadRefused) as caught:
            self.mapped(_Db({(CUSTOMER_ID, "customer"): [(CUST,), ("CUST-0008",)]}),
                        {"customer": CUSTOMER_ID, "from_date": "2026-11-01", "to_date": "2026-11-30"})
        self.assertEqual(caught.exception.code, "document_not_available")
        with self.assertRaises(DocumentReadRefused) as caught:
            self.mapped(_Db({}, fail=RuntimeError("tabChange Engine Event Subject")),
                        {"customer": CUSTOMER_ID, "from_date": "2026-11-01", "to_date": "2026-11-30"})
        self.assertEqual((caught.exception.code, hook.answer_code(caught.exception)),
                         ("document_engine_unavailable", "other"))


if __name__ == "__main__":
    unittest.main()
