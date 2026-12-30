"""CMP-046: the partner's answers "EE: A", "GG: A" and "OO: A" (2026-12-24 22:47Z, on #1027).

* EE: while the VAT rate pin says unsigned, a UAE draft that carries a VAT rate gets one warning that
  its rate is not checked; it never stops a save and goes away once the pin says signed.
* OO: once the rate pin says signed, a tax amount typed by hand on an account whose type is blank or
  cannot be read is refused with its own words ("set the type of the account"); accounts of another
  type still post, and with today's unsigned files nothing changes.
* GG: VAT on another row's amount or total is refused once signed (built in slice 3d; checked here).
* Fix-check N1 on #1049: the cut of a row's description never leaves its account number.
* Fix round 1 on #1059: a draft whose VAT is only typed by hand is warned too (review M1, the
  coordinator's choice under the partner's delegation, 2026-12-25); the words of L1 and L2.
* Fix round 2 on #1059 (Eldon's side's read at 7e85f61b): with both files signed one failed read at
  any position refuses (item 1); a label file that cannot be loaded never stops a draft save (item
  2); both rate warnings say that a posted invoice cannot be changed (items 5 and 3).
* The own-account slice (coordinator 287): the VAT account file names a number per period (Eldon's
  Medium 3 on #982); an amount per piece and a computed row without any rate are judged as typed;
  the Lows of Eldon's side's reads at b2122741 and of its second reads.
* Card 15 (the partner, 2026-12-26, "go on, proceed with the recommendations"; recommended option A):
  once signed, a second row worked out from a rate on another account of type Tax, or of a blank or
  unreadable type, beside the VAT row is refused at posting; the rows are named from the same read;
  while the rate pin is unsigned a draft with two such rows is warned.
Synthetic data only.
"""

from __future__ import annotations

from datetime import date, datetime
import json
import re
import sys
from unittest import mock
import unittest

from change_engine.tests.test_cmp_046_uae_tax_invoice import render_frappe_sales_invoice_html  # posts first
from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats import uae_invoice_routing as routing
from change_engine.print_formats import uae_vat_account as account
from change_engine.print_formats import uae_vat_rates as rates
from change_engine.print_formats.document_labels import DOCUMENT_LABELS, UNREVIEWED_ARABIC_LABELS
from change_engine.tests.test_cmp_046_uae_tax_invoice import (_ENV_PATCH, CHART, VAT_ACCOUNT, _Site, _item, _pack,
                                                       _posted, _record, _vat_row)
from change_engine.tests.test_cmp_046_vat_rate_file import (REAL, REPO, signed_account_copy, trust_account,
                                                         use_signed_vat_copy)
from change_engine.tests import test_cmp_046_vat_rate_print as print_tests  # a module: its tests run there

WARNING = DOCUMENT_LABELS[account.RATE_UNCHECKED][1]
TYPED_WARNING = DOCUMENT_LABELS[getattr(account, "TYPED_UNCHECKED", account.RATE_UNCHECKED)][1]
HEAD = DOCUMENT_LABELS["uae_invoice_posts_but_will_not_print"][1]
INSIDE = DOCUMENT_LABELS["uae_tax_inclusive_prices_unsupported"][1]
UNTYPED, TYPED, OLD = account.UNTYPED, account.TYPED_BESIDE_VAT, account.NOT_PERCENTAGE
# The engine's UAE chart template has both without a type (ae_uae_chart_template_standard.json lines
# 376 and 381, 15.129.2); "Unknown - SC" is not in the company (its type cannot be read).
MORE = {"Shipping & Handling - SC": "", "Sales Tax Payable - SC": "", "Office - SC": "Expense Account"}
ZERO = [_item(custom_vat_category="Z")]


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def _engine():
    engine = print_tests._Engine()
    site = engine.db.get_all

    def get_all(doctype, filters, fields):
        if set(filters) == {"name", "company"} and filters["name"] in MORE:
            return [{"name": filters["name"], "company": filters["company"], "account_type": MORE[filters["name"]]}]
        return site(doctype, filters, fields)
    engine.db.get_all = get_all
    return engine


def _invoice(**changes):
    return print_tests.TestPostingComparesTheRateOnceTheFileIsReviewed._invoice(None, **changes)


def _typed(head="Shipping & Handling - SC", **fields):
    return _record(account_head=head, **{"rate": 0.0, "charge_type": "Actual", "tax_amount": 25.0,
                                         "tax_amount_after_discount_amount": 25.0, **fields})


def _signed(case, state):
    """The four states of the two files; "neither" is today's shipped files."""
    if state != "neither":
        use_signed_vat_copy(case, account=state in ("account", "both"), vat_file=state in ("rate", "both"))


class TestTheDraftWarningWhileTheRateFileIsUnsigned(unittest.TestCase):
    def _draft(self, doc, engine=None):
        engine = engine or _engine()
        facts.fill_defaults(doc, frappe_module=engine)
        return engine.messages

    def test_it_warns_in_both_unsigned_states_and_goes_away_once_signed(self):
        for state, warned in (("neither", True), ("account", True), ("rate", False), ("both", False)):
            with self.subTest(state=state):
                _signed(self, state)
                self.assertEqual(self._draft(_invoice()), [WARNING] if warned else [])
                # A draft without a date of supply too: the pin decides, not the date.
                self.assertEqual(self._draft(_invoice(custom_uae_supply_date="")), [WARNING] if warned else [])

    def test_only_an_invoice_the_print_refuses_for_that_reason(self):
        fee = _record(rate=7.0, account_head="Fees - SC", charge_type="On Net Total", tax_amount=14.0)
        for doc in (_invoice(taxes=[fee]), _invoice(items=[_item(item_tax_rate='{"A": five}')], taxes=[]),
                    _invoice(taxes=[_vat_row(rate="five")])):
            with self.subTest(doc=doc):  # a fee with a rate, and values that cannot be read: warned
                self.assertEqual(self._draft(doc), [WARNING])
        for doc in (_invoice(items=ZERO, taxes=[]), _invoice(items=ZERO, taxes=[_vat_row(0.0, 0.0)]),
                    _invoice(items=ZERO, taxes=[_typed("Freight - SC")])):  # no rate: not for that reason
            with self.subTest(doc=doc):
                self.assertEqual(self._draft(doc), [])
        other = print_tests._Engine()
        other.db.get_value = lambda doctype, name, field: "Saudi Arabia"
        self.assertEqual(self._draft(_invoice(), other), [])
        self.assertEqual(self._draft(_invoice(is_return=1)), [])

    def test_never_two_messages_and_never_a_stopped_save(self):
        inside = _invoice(taxes=[_vat_row(included_in_print_rate=1)])
        self.assertEqual(self._draft(inside), [" ".join([HEAD, INSIDE, WARNING])])
        with mock.patch.object(facts, "print_blockers", side_effect=RuntimeError("unreadable")):
            self.assertEqual(self._draft(_invoice()), [f"{HEAD} {WARNING}"])
        with mock.patch.object(facts, "draft_rate_warning", side_effect=RuntimeError("unreadable"), create=True):
            self.assertEqual(self._draft(_invoice()), [])  # the save goes on; posting decides
        posting = _invoice()
        posting.docstatus = 1
        self.assertEqual(self._draft(posting), [])  # the save that posts is not warned

    def test_posting_while_unsigned_stays_allowed(self):
        engine = _engine()
        facts.check_before_posting(_invoice(taxes=[_vat_row(15.0)]), frappe_module=engine)
        self.assertEqual(engine.messages, [])

    def test_the_words_in_both_languages(self):
        for code in (account.RATE_UNCHECKED, UNTYPED):
            with self.subTest(code=code):
                arabic, english = DOCUMENT_LABELS[code]
                self.assertTrue(arabic.strip() and english.strip())
                self.assertIn(code, UNREVIEWED_ARABIC_LABELS)
                self.assertNotIn("Frappe", arabic + english)
                self.assertNotIn("ERPNext", arabic + english)
        self.assertIn("before that file is signed", WARNING)  # never "until": other reasons may remain
        self.assertIn("set the type of the account", DOCUMENT_LABELS[UNTYPED][1].lower())
        for words in (WARNING, TYPED_WARNING):  # review L1 on #1059: true also when posting is refused
            self.assertIn("This does not stop you posting it", words)
            self.assertNotIn("You can go on", words)
        # Review L2 on #1059: a way out also for an account of another company or a failed read.
        self.assertIn("check that the account exists in this company", DOCUMENT_LABELS[UNTYPED][1])
        self.assertIn("or correct the row", DOCUMENT_LABELS[UNTYPED][1])
        # Items 5 and 3 of Eldon's side's read of #1059: true for a right rate, a wrong one and a typed amount.
        self.assertTrue(WARNING.endswith(" Check the rate first: a posted invoice cannot be changed."))
        self.assertTrue(TYPED_WARNING.endswith(" Check this row first: a posted invoice cannot be changed."))
        for code in (account.RATE_UNCHECKED, account.TYPED_UNCHECKED):
            self.assertIn("لا يمكن تعديل الفاتورة بعد ترحيلها", DOCUMENT_LABELS[code][0])


class TestADraftWithVatOnlyTypedByHand(unittest.TestCase):
    """Review M1 on #1059: warned while the rate pin says unsigned, with words true for that case."""

    def _draft(self, doc):
        engine = _engine()
        facts.fill_defaults(doc, frappe_module=engine)
        return engine.messages

    def _warned(self):
        return {head: _invoice(taxes=[_typed(head, tax_amount=10.0, tax_amount_after_discount_amount=10.0)])
                for head in (VAT_ACCOUNT, "VAT 5% - SC", "Sales Tax Payable - SC", "Unknown - SC")}

    def test_warned_in_both_unsigned_states_only(self):
        for state, warned in (("neither", True), ("account", True), ("rate", False), ("both", False)):
            _signed(self, state)
            cases = {**self._warned(), "zero-rated": _invoice(items=ZERO, taxes=[_typed("VAT 5% - SC")],
                                                              total_taxes_and_charges=25.0)}
            for name, doc in cases.items():
                with self.subTest(state=state, name=name):
                    self.assertEqual(self._draft(doc), [TYPED_WARNING] if warned else [])

    def test_the_words_are_true_the_print_refuses_it_in_every_state(self):
        self.assertNotEqual(TYPED_WARNING, WARNING)
        self.assertIn("usually cannot be printed as a UAE tax invoice", TYPED_WARNING)  # review F7: not "never"
        self.assertNotIn("never", TYPED_WARNING)
        self.assertIn("enter it as a percentage of the net amount", TYPED_WARNING)
        self.assertNotIn("before that file is signed", TYPED_WARNING)  # signing does not help here
        for state in ("neither", "account", "rate", "both"):
            _signed(self, state)
            for head, doc in self._warned().items():
                zero = _typed(head, tax_amount=25.0, tax_amount_after_discount_amount=25.0)
                for items, taxes, total in (([_item()], doc.taxes, 10.0), (ZERO, [zero], 25.0)):
                    with self.subTest(state=state, head=head, zero=items is ZERO), \
                            mock.patch.object(routing, "_load_ae_pack", return_value=_pack()), \
                            self.assertRaises(routing.UaeInvoiceNotPrintable) as printed:
                        render_frappe_sales_invoice_html(_posted(items=items, taxes=taxes, total_taxes_and_charges=total,
                                                                 grand_total=200.0 + total), frappe_module=_Site())
                    if items is ZERO and head != VAT_ACCOUNT:  # the total tax rule itself, not another reason
                        self.assertIn("uae_invoice_details_disagree", printed.exception.codes)

    def test_not_warned_where_it_prints_or_the_row_has_another_type(self):
        cancelled = _invoice(items=ZERO, taxes=[_typed("VAT 5% - SC"), _typed("VAT 5% - SC", tax_amount=-25.0,
                             tax_amount_after_discount_amount=-25.0)], total_taxes_and_charges=0.0)
        with mock.patch.object(routing, "_load_ae_pack", return_value=_pack()):  # it prints, so no warning
            render_frappe_sales_invoice_html(_posted(items=ZERO, taxes=cancelled.taxes, total_taxes_and_charges=0.0,
                                                     grand_total=200.0), frappe_module=_Site())
        for doc in (cancelled, _invoice(taxes=[_typed("Freight - SC")]), _invoice(taxes=[_typed("Office - SC")])):
            with self.subTest(doc=doc):  # "V: B": a row on an account of another type is not warned
                self.assertEqual(self._draft(doc), [])

    def test_one_message_about_the_rate_and_never_a_stopped_save(self):
        # Beside a rate the typed row is named too (line 4 of the read at b2122741), in one message.
        self.assertEqual(self._draft(_invoice(taxes=[_vat_row(), _typed("VAT 5% - SC")])), [WARNING + " " + TYPED_WARNING])
        self.assertEqual(self._draft(_invoice(taxes=[_vat_row(), _typed("Freight - SC")])), [WARNING])  # "V: B"
        per_piece = _typed("VAT 5% - SC", charge_type="On Item Quantity", rate=1.0)
        self.assertEqual(self._draft(_invoice(taxes=[_vat_row(), per_piece])), [WARNING])  # its words would be wrong
        cancel = [_typed("VAT 5% - SC"), _typed("VAT 5% - SC", tax_amount=-25.0, tax_amount_after_discount_amount=-25.0)]
        self.assertEqual(self._draft(_invoice(taxes=[_vat_row(), *cancel])), [WARNING])  # they add up to 0
        inside = _invoice(taxes=[_typed("VAT 5% - SC", included_in_print_rate=1)])
        self.assertEqual(self._draft(inside), [" ".join([HEAD, INSIDE, TYPED_WARNING])])
        broken = _engine()
        broken.db.get_all = mock.Mock(side_effect=RuntimeError("read failed"))
        facts.fill_defaults(_invoice(taxes=[_typed("VAT 5% - SC")]), frappe_module=broken)  # no raise
        self.assertEqual(broken.messages, [TYPED_WARNING])  # a type that cannot be read: warned
        self.assertEqual(TYPED_WARNING, DOCUMENT_LABELS["uae_vat_typed_not_printable_draft"][1])
        self.assertIn("uae_vat_typed_not_printable_draft", UNREVIEWED_ARABIC_LABELS)


class TestOneFailedReadNeverLetsAnAmountThrough(unittest.TestCase):
    """Item 1 of Eldon's side's read of #1059: both files signed, one read that fails at any position
    refuses; with every read working the same invoices post or are refused as before."""

    CASES = {  # name: (invoice, posts with every read working)
        "VAT typed on VAT 5%": (lambda: _invoice(taxes=[_typed("VAT 5% - SC")]), False),
        "fee beside a right 5 % row": (lambda: _invoice(taxes=[_vat_row(), _typed("VAT 5% - SC")]), False),
        "fee on a zero-rated invoice": (lambda: _invoice(items=ZERO, taxes=[_typed("VAT 5% - SC")]), False),
        "freight beside a right 5 % row": (lambda: _invoice(taxes=[_vat_row(), _typed("Freight - SC")]), True),
        "freight on a zero-rated invoice": (lambda: _invoice(items=ZERO, taxes=[_typed("Freight - SC")]), True),
    }

    def _post(self, doc, fail_at=None):
        """(posted, reads, words) with the ``fail_at``-th account read failing."""
        engine, calls = _engine(), []
        read = engine.db.get_all

        def get_all(*args, **kwargs):
            calls.append(args)
            if len(calls) == fail_at:
                raise RuntimeError("read failed")
            return read(*args, **kwargs)
        engine.db.get_all = get_all
        try:
            facts.check_before_posting(doc, frappe_module=engine)
        except ValueError as exc:
            return False, len(calls), str(exc)
        return True, len(calls), None

    def test_one_failed_read_at_any_position_refuses(self):
        _signed(self, "both")
        rows = DOCUMENT_LABELS["uae_tax_row_typed_rows"][1]
        for name, (make, posts) in self.CASES.items():
            posted, reads, _ = self._post(make())
            self.assertEqual(posted, posts, name)
            self.assertGreaterEqual(reads, 2, name)
            for position in range(1, reads + 1):
                with self.subTest(name=name, position=position):
                    posted, _, words = self._post(make(), fail_at=position)
                    self.assertFalse(posted)
                    # The names come from the same read as the code: never "Row as entered:" and no row.
                    self.assertIsNone(re.search(re.escape(rows) + r'(?! ["#])', words))

    def test_the_names_are_the_rows_the_check_refused(self):
        _signed(self, "both")
        doc = _invoice(taxes=[_vat_row(), _typed("VAT 5% - SC", description="City fee")])
        engine, seen = _engine(), []
        read = engine.db.get_all

        def get_all(doctype, filters, fields):  # the type read fails the first time only
            if set(filters) == {"name", "company"} and not seen:
                seen.append(filters["name"])
                raise RuntimeError("read failed")
            return read(doctype, filters, fields)
        engine.db.get_all = get_all
        with self.assertRaises(ValueError) as caught:
            facts.check_before_posting(doc, frappe_module=engine)
        self.assertIn(f'{DOCUMENT_LABELS[UNTYPED][1]} {DOCUMENT_LABELS["uae_tax_row_typed_rows"][1]} "City fee"',
                      str(caught.exception))
        self.assertEqual(seen, ["VAT 5% - SC"])


class TestALabelFileThatCannotBeLoadedNeverStopsASave(unittest.TestCase):
    """Item 2 of Eldon's side's read of #1059, and the same for the late-invoice warning."""

    MODULE = "change_engine.print_formats.document_labels"

    def _saves(self, doc):
        engine = _engine()
        for broken in ({self.MODULE: None}, None):  # the import fails; a label is missing
            with self.subTest(broken=broken), mock.patch.dict(sys.modules, broken or {}), \
                    mock.patch.dict(DOCUMENT_LABELS, {}, clear=broken is None):
                facts.fill_defaults(doc, frappe_module=engine)  # no raise: the draft is saved
        return engine.messages

    def test_the_draft_is_saved(self):
        self.assertEqual(self._saves(_invoice(items=ZERO, taxes=[])), [])  # nothing to say
        self.assertEqual(self._saves(_invoice()), [])  # a rate warning that cannot be shown
        self.assertEqual(self._saves(_invoice(posting_date="2026-03-31", custom_uae_supply_date="2026-03-01")), [])
        engine = _engine()  # and with the file loaded, the late draft is still warned
        facts.fill_defaults(_invoice(posting_date="2026-03-31", custom_uae_supply_date="2026-03-01"),
                            frappe_module=engine)
        self.assertIn(DOCUMENT_LABELS["uae_invoice_late_after_supply"][1], engine.messages)


class TestATypedAmountOnAnAccountWithoutAType(unittest.TestCase):
    def _refusals(self, doc):
        return facts.rate_refusals(doc, _engine())

    def test_refused_once_the_rate_pin_is_signed_and_unchanged_before(self):
        beside = _invoice(taxes=[_vat_row(), _typed()])
        alone = _invoice(items=ZERO, taxes=[_typed("Sales Tax Payable - SC")])
        unread = _invoice(taxes=[_vat_row(), _typed("Unknown - SC")])
        for state, refused in (("neither", False), ("account", False), ("rate", True), ("both", True)):
            with self.subTest(state=state):
                _signed(self, state)
                expected = [UNTYPED] if refused else []
                self.assertEqual(self._refusals(alone), expected)
                self.assertEqual(self._refusals(unread), [*(["uae_vat_account_not_named"] if state == "rate"
                                                            else []), *expected])
                self.assertEqual(self._refusals(beside), [*(["uae_vat_account_not_named"] if state == "rate"
                                                            else []), *expected])

    def test_accounts_of_another_type_still_post(self):
        use_signed_vat_copy(self)
        for head in ("Freight - SC", "Fees - SC", "Office - SC"):  # Chargeable, Expense Account
            with self.subTest(head=head):
                self.assertEqual(self._refusals(_invoice(taxes=[_vat_row(), _typed(head)])), [])
                self.assertEqual(self._refusals(_invoice(items=ZERO, taxes=[_typed(head)])), [])

    def test_the_words_name_the_row_and_no_account_number(self):
        use_signed_vat_copy(self)
        engine = _engine()
        doc = _invoice(taxes=[_vat_row(), _typed(description="2300 - Shipping"), _typed("VAT 5% - SC",
                                                                                      description="City fee")])
        self.assertEqual(self._refusals(doc), [TYPED, UNTYPED])  # each with its own rows
        with self.assertRaises(ValueError) as caught:
            facts.check_before_posting(doc, frappe_module=engine)
        words, rows = str(caught.exception), DOCUMENT_LABELS["uae_tax_row_typed_rows"][1]
        self.assertIn(f'{DOCUMENT_LABELS[TYPED][1]} {rows} "City fee"', words)
        self.assertIn(f'{DOCUMENT_LABELS[UNTYPED][1]} {rows} "2300 - Shipping"', words)
        self.assertEqual(account.typed_row_names(_invoice(taxes=[_vat_row(), _typed(description="")]), engine,
                                                 untyped=True), ["#2"])
        self.assertNotIn("2210", words)

    def test_a_signed_pin_without_a_usable_rate(self):
        vat_file = use_signed_vat_copy(self)
        vat_file.unlink()
        self.assertEqual(self._refusals(_invoice(items=ZERO, taxes=[_typed()])), [UNTYPED])
        self.assertEqual(self._refusals(_invoice(taxes=[_vat_row(), _typed()])),
                         ["uae_standard_rate_unavailable", UNTYPED])

    def test_a_percentage_on_an_account_without_a_type_is_refused_beside_vat(self):
        # Beside a right VAT row it is refused once signed since card 15 (A) (the print refuses the
        # totals too); alone, the VAT row is missing.
        use_signed_vat_copy(self)
        share = _record(rate=2.0, account_head="Shipping & Handling - SC", charge_type="On Net Total", tax_amount=4.0)
        self.assertEqual(self._refusals(_invoice(taxes=[_vat_row(), share])), [account.OTHER_TAX])
        self.assertEqual(self._refusals(_invoice(taxes=[share])), ["uae_vat_row_missing"])
        with mock.patch.object(routing, "_load_ae_pack", return_value=_pack()), \
                self.assertRaises(routing.UaeInvoiceNotPrintable) as printed:
            render_frappe_sales_invoice_html(_posted(taxes=[_vat_row(), share], total_taxes_and_charges=14.0,
                                                     grand_total=214.0), frappe_module=_Site())
        self.assertIn("uae_invoice_details_disagree", printed.exception.codes)

    def test_the_chart_of_the_tests_is_the_one_of_the_other_files(self):
        self.assertEqual(CHART[VAT_ACCOUNT], "Tax")
        self.assertFalse(set(MORE) & set(CHART))


class TestVatOnAnotherRowIsRefusedOnceSigned(unittest.TestCase):
    def test_each_kind_that_is_not_a_percentage_of_the_net_amount(self):
        use_signed_vat_copy(self)
        for kind in ("On Previous Row Amount", "On Previous Row Total", "On Item Quantity", "Actual", "", None):
            with self.subTest(kind=kind):
                self.assertEqual(facts.rate_refusals(_invoice(taxes=[_vat_row(charge_type=kind)]), _engine()), [OLD])


class TestTheCutNeverLeavesTheAccountNumber(unittest.TestCase):
    def _names(self, description):
        doc = _invoice(taxes=[_vat_row(), _typed("2300 - City Fee - SC", description=description)])
        return account.typed_row_names(doc, _engine(), untyped=True)

    def test_padding_before_the_number(self):  # fix-check N1 on #1049
        for pad in range(290, 300):
            with self.subTest(pad=pad):
                names = self._names(" " * pad + "2300 - City Fee")
                self.assertNotIn("230", "".join(names).replace("#2", ""))
        self.assertEqual(self._names(" " * 299 + "2300 - City Fee"), ["#2"])
        self.assertEqual(self._names("2300"), ["#2"])
        self.assertEqual(self._names("2300 - City Fee"), ['"City Fee"'])

    def test_only_a_number_is_dropped(self):  # Eldon's item 4 on #1049: a head without a number
        doc = _invoice(taxes=[_vat_row(), _typed("Sales Tax Payable - SC", description="Sales Tax Payable - July")])
        self.assertEqual(account.typed_row_names(doc, _engine(), untyped=True), ['"Sales Tax Payable - July"'])
        doc = _invoice(taxes=[_vat_row(), _typed("Sales Tax Payable - SC", description="Sales")])
        self.assertEqual(account.typed_row_names(doc, _engine(), untyped=True), ['"Sales"'])

    def test_the_cut_is_300_characters(self):
        self.assertEqual(self._names(" " * 295 + "Tower Bridge Fee"), ['"Tower"'])
        self.assertEqual(self._names(" " * 294 + "Tower Bridge Fee"), ['"Tower"'])
        self.assertEqual(self._names(" " * 293 + "Tower Bridge Fee"), ['"Tower B"'])

NEW_VAT = "2211 - New VAT - SC"  # a second number of a test-only signed file


def _two_numbers_site():
    """The synthetic site, plus a second VAT account with the number 2211."""
    site, engine = _Site(), _engine()
    base = engine.db.get_all

    def get_all(doctype, filters, fields):
        if filters == {"company": "Synthetic Co", "account_number": "2211"}:
            return [{"name": NEW_VAT, "company": "Synthetic Co", "account_number": "2211", "account_type": "Tax",
                     "root_type": "Liability", "is_group": 0}]
        return base(doctype, filters, fields)
    site.db = _record(get_single_value=site.db.get_single_value, get_all=get_all)
    engine.db.get_all = get_all
    return site, engine


class TestTheVatAccountHasAStartDate(unittest.TestCase):
    """Eldon's Medium 3 on #982: each number from its start to the day before the next start; an
    invoice is judged by the number in force on its date of supply, the date of its VAT rate."""

    def setUp(self):
        use_signed_vat_copy(self)
        CHART[NEW_VAT] = "Tax"
        self.addCleanup(CHART.pop, NEW_VAT)
        self.site, self.engine = _two_numbers_site()

    def _file(self, *starts):
        entries = [{"account_number": number, "valid_from": start} for number, start in starts]
        trust_account(self, signed_account_copy(rates.search_roots()[0], entries=entries))

    def _print(self, doc):
        try:
            render_frappe_sales_invoice_html(doc, frappe_module=self.site)
        except routing.UaeInvoiceNotPrintable as exc:
            return list(exc.codes)
        return "printed"

    def _post(self, **changes):
        doc = _invoice(**changes)
        try:
            facts.check_before_posting(doc, frappe_module=self.engine)
        except ValueError as exc:
            return facts.rate_refusals(doc, self.engine), str(exc)
        return [], None

    def test_an_old_invoice_keeps_its_number_after_a_later_one(self):
        self._file(("2210", "2018-01-01"), ("2211", "2026-12-09"))
        new_row = _record(rate=5.0, account_head=NEW_VAT, charge_type="On Net Total", tax_amount_after_discount_amount=10.0)
        for day, row, posts in (("2026-12-08", _vat_row(), True), ("2026-12-09", new_row, True),
                                ("2026-12-08", new_row, False), ("2026-12-09", _vat_row(), False)):
            with self.subTest(day=day, row=row.account_head):
                codes, words = self._post(custom_uae_supply_date=day, taxes=[row])
                self.assertEqual(codes, [] if posts else [account.ROW_MISSING])
                printed = self._print(_posted(custom_uae_supply_date=day, taxes=[row]))
                self.assertEqual(printed, "printed" if posts else [account.ROW_MISSING])
                if not posts:  # the number to look for is the one in force on that date
                    self.assertIn(" " + ("2210" if day == "2026-12-08" else "2211"), words)

    def test_before_the_first_start_or_without_a_date_nothing_is_guessed(self):
        self._file(("2210", "2026-12-09"))
        self.assertEqual(self._post()[0], [account.NOT_IN_FORCE])
        self.assertEqual(self._print(_posted()), [account.NOT_IN_FORCE])
        typed = _typed("Freight - SC")  # no rate: refused only because an amount is on a row
        self.assertEqual(self._post(items=ZERO, taxes=[typed])[0], [account.NOT_IN_FORCE])
        self.assertEqual(self._post(items=ZERO, taxes=[], total_taxes_and_charges=0.0)[0], [])
        self.assertEqual(self._print(_posted(custom_uae_supply_date="")), ["uae_supply_date_missing"])
        self.assertIsNone(account.named_number(_posted()))

    def test_a_file_with_two_starts_on_one_day_out_of_order_or_an_end_is_refused(self):
        root = rates.search_roots()[0]
        for entries in ([{"valid_from": "2026-12-09"}, {"account_number": "2211", "valid_from": "2026-12-09"}],
                        [{"valid_from": "2026-12-09"}, {"account_number": "2211", "valid_from": "2018-01-01"}],
                        [{"valid_from": "2018-01-01", "valid_to": None}], [{"valid_from": "2026-13-01"}],
                        [{"valid_from": "20181201"}], [{"valid_from": None}], []):
            with self.subTest(entries=entries):
                trust_account(self, signed_account_copy(root, entries=entries))
                self.assertIsNone(account.signed_accounts())
                self.assertEqual(self._post()[0], [account.NOT_NAMED])

    def test_in_force_and_the_date_read_as_posting_reads_it(self):
        two = [{"from": date(2018, 1, 1), "number": "2210"}, {"from": date(2026, 12, 9), "number": "2211"}]
        for day, number in ((date(2017, 12, 31), None), (date(2018, 1, 1), "2210"), (date(2026, 12, 8), "2210"),
                            (date(2026, 12, 9), "2211"), (datetime(2026, 12, 9), None), ("2026-12-09", None)):
            with self.subTest(day=day):
                self.assertEqual((account.in_force(two, day) or {}).get("number"), number)
        for value in ("2026-12-08", date(2026, 12, 8), "08/12/2026", "", None, datetime(2026, 12, 8), "٢٠٢٦-١٢-٠٨"):
            with self.subTest(value=value):
                doc = _record(custom_uae_supply_date=value)
                self.assertEqual(account.supply_day(doc), facts._as_date(value))
        self.assertEqual(account.SUPPLY_DATE_FIELD, facts.SUPPLY_DATE_FIELD)

class TestAnAmountPerPieceIsJudgedAsTyped(unittest.TestCase):
    """Eldon's side's Medium on #1027 and #1059: "On Item Quantity" left ``_RATE_KINDS``."""

    @staticmethod
    def _per_piece(head):
        return _typed(head, charge_type="On Item Quantity", rate=2.0, tax_amount=4.0,
                      tax_amount_after_discount_amount=4.0, description="Excise per piece")

    def test_refused_on_a_tax_or_untyped_account_once_signed_and_posts_on_others(self):
        cases = {"VAT 5% - SC": [TYPED], "Shipping & Handling - SC": [UNTYPED], "Unknown - SC": [UNTYPED],
                 "Freight - SC": [], "Office - SC": []}
        for head in cases:  # today's unsigned files: posting does not change
            self.assertEqual(facts.rate_refusals(_invoice(taxes=[_vat_row(), self._per_piece(head)]), _engine()), [])
        use_signed_vat_copy(self)
        for head, codes in cases.items():
            with self.subTest(head=head):
                doc = _invoice(taxes=[_vat_row(), self._per_piece(head)])
                self.assertEqual(facts.rate_refusals(doc, _engine()), codes)
        self.assertIn("or an amount per piece", DOCUMENT_LABELS[TYPED][1])
        self.assertIn("or an amount per piece", DOCUMENT_LABELS[UNTYPED][1])


class TestAComputedRowWithoutAnyRateIsJudgedAsTyped(unittest.TestCase):
    """Line 1 of Eldon's side's read at b2122741: a row computed as a share, at rate 0 with an amount
    on the VAT account and no rate anywhere, no longer posts when only the account file cannot be read."""

    @staticmethod
    def _doc(kind, **changes):
        row = _record(account_head=VAT_ACCOUNT, charge_type=kind, rate=0.0, tax_amount=10.0,
                      tax_amount_after_discount_amount=10.0)
        return _invoice(**{"items": ZERO, "taxes": [row], **changes})

    def test_refused_in_every_signed_state_and_unchanged_while_unsigned(self):
        kinds = ("On Previous Row Total", "On Previous Row Amount", "On Net Total")
        for kind in kinds:
            self.assertEqual(facts.rate_refusals(self._doc(kind), _engine()), [])
        use_signed_vat_copy(self, account=False)  # the rate pin signed, the account file unusable
        for kind in kinds:
            with self.subTest(kind=kind, account="unusable"):
                self.assertEqual(facts.rate_refusals(self._doc(kind), _engine()), [OLD])
        use_signed_vat_copy(self)  # every read working
        for kind in kinds:
            with self.subTest(kind=kind, account="signed"):
                self.assertEqual(facts.rate_refusals(self._doc(kind), _engine()), [OLD])

    def test_a_vat_row_at_0_whose_rate_stands_on_the_line_still_posts(self):
        use_signed_vat_copy(self)
        line = _item(item_tax_rate=f'{{"{VAT_ACCOUNT}": 5}}')
        self.assertEqual(facts.rate_refusals(self._doc("On Net Total", items=[line]), _engine()), [])


class TestTheLowsOfTheReadsAtB2122741(unittest.TestCase):
    def test_the_real_file_starts_with_the_rate_file_and_stays_an_unsigned_draft(self):
        real = json.loads((REPO / account.ACCOUNT_FILE).read_text(encoding="utf-8"))
        first = json.loads(REAL.read_text(encoding="utf-8"))["treatments"]["domestic_sale_standard"]["rates"][0]
        self.assertEqual(real["vat_output_accounts"][0]["valid_from"], first["valid_from"])
        self.assertIn("start date is UNVERIFIED", real["vat_output_accounts"][0]["note"])
        self.assertEqual((real["status"], real["signoffs"]["accountant"]), ("draft", None))
        self.assertIs(account.PINNED_ACCOUNT_FILE[2], False)

    def test_beside_a_rate_the_typed_words_are_true_the_print_refuses_it(self):  # line 4
        use_signed_vat_copy(self)
        with mock.patch.object(routing, "_load_ae_pack", return_value=_pack()), \
                self.assertRaises(routing.UaeInvoiceNotPrintable) as printed:
            render_frappe_sales_invoice_html(_posted(taxes=[_vat_row(), _typed("VAT 5% - SC")], total_taxes_and_charges=35.0,
                                                     grand_total=235.0), frappe_module=_Site())
        self.assertIn("uae_invoice_details_disagree", printed.exception.codes)

    def test_the_typed_words_say_usually_a_cancelling_row_of_another_type_prints(self):  # review F7, F4
        # 5 % VAT, 25 typed on a Tax account, -25 on a "Chargeable" one: warned on the draft, prints
        # once both files are signed (the print compares the totals), and posting then refuses it.
        taxes = [_vat_row(), _typed("VAT 5% - SC"), _typed("Freight - SC", tax_amount=-25.0,
                                                            tax_amount_after_discount_amount=-25.0)]
        engine = _engine()
        facts.fill_defaults(_invoice(taxes=taxes), frappe_module=engine)
        self.assertEqual(engine.messages, [WARNING + " " + TYPED_WARNING])
        # A row of type "Actual" may carry a rate the engine ignores: the words no longer say "no rate".
        engine = _engine()
        facts.fill_defaults(_invoice(taxes=[_typed("VAT 5% - SC", rate=5.0)]), frappe_module=engine)
        self.assertEqual(engine.messages, [WARNING + " " + TYPED_WARNING])
        self.assertNotIn("no rate", TYPED_WARNING)
        self.assertIn("not worked out from a rate", TYPED_WARNING)
        use_signed_vat_copy(self)
        with mock.patch.object(routing, "_load_ae_pack", return_value=_pack()):
            render_frappe_sales_invoice_html(_posted(taxes=taxes, total_taxes_and_charges=10.0, grand_total=210.0),
                                             frappe_module=_Site())
        with self.assertRaises(ValueError):
            facts.check_before_posting(_invoice(taxes=taxes, total_taxes_and_charges=10.0), frappe_module=_engine())
        self.assertIn("usually cannot be printed", TYPED_WARNING)

    def test_a_total_tax_that_cannot_be_read_warns(self):  # line 5
        engine = _engine()
        facts.fill_defaults(_invoice(items=ZERO, taxes=[_typed("VAT 5% - SC")], total_taxes_and_charges="x"),
                            frappe_module=engine)
        self.assertEqual(engine.messages, [TYPED_WARNING])

    def test_the_words_say_which_type_and_new_codes_have_unreviewed_arabic(self):
        self.assertIn("(a tax account gets the type Tax;", DOCUMENT_LABELS[UNTYPED][1])
        # c302 (#1059): the same F4 words, so nobody picks a type that posts and never prints.
        self.assertIn("with a type other than Tax the invoice posts but usually cannot print", DOCUMENT_LABELS[UNTYPED][1])
        self.assertIn("لا يمكن طباعتها عادةً", DOCUMENT_LABELS[UNTYPED][0])
        self.assertIn("«Tax»", DOCUMENT_LABELS[UNTYPED][0])
        for code in (account.NOT_IN_FORCE, account.NOT_APPLICABLE_LINE):
            with self.subTest(code=code):
                self.assertIn(code, UNREVIEWED_ARABIC_LABELS)
                self.assertNotIn(code, account.NUMBERED)
        self.assertIn("rate 0 %", DOCUMENT_LABELS[account.NOT_APPLICABLE_LINE][1])


def _share(head="VAT 5% - SC", description="City levy", **fields):
    """A second row worked out from a rate: 2 % of the net amount."""
    return _record(**{"account_head": head, "charge_type": "On Net Total", "rate": 2.0, "tax_amount": 4.0,
                      "tax_amount_after_discount_amount": 4.0, "description": description, **fields})


class TestASecondRowWorkedOutFromARateIsRefusedOnceSigned(unittest.TestCase):
    """Card 15, A: beside the VAT row, a row worked out from a rate with an amount on another account
    of type Tax, or of a blank or unreadable type, is refused when the invoice is posted, once signed."""

    ROWS = DOCUMENT_LABELS["uae_tax_row_typed_rows"][1]
    HEADS = ("VAT 5% - SC", "Shipping & Handling - SC", "Unknown - SC")  # Tax, blank, cannot be read

    def _post(self, doc, engine=None):
        engine = engine or _engine()
        try:
            facts.check_before_posting(doc, frappe_module=engine)
        except ValueError as exc:
            return str(exc)
        return None

    def test_tax_blank_and_unreadable_types_refused_in_every_kind_once_signed(self):
        for kind in ("On Net Total", "On Previous Row Amount", "On Previous Row Total"):
            for head in self.HEADS:
                with self.subTest(kind=kind, head=head):
                    _signed(self, "both")
                    doc = _invoice(taxes=[_vat_row(), _share(head, charge_type=kind, row_id=1)])
                    self.assertEqual(facts.rate_refusals(doc, _engine()), [account.OTHER_TAX])
        keyed = _item(item_tax_rate='{"VAT 5% - SC": 15}')  # the rate only in the item's tax template
        doc = _invoice(items=[keyed], taxes=[_vat_row(), _share(rate=0.0, tax_amount=30.0,
                                                                tax_amount_after_discount_amount=30.0)])
        self.assertEqual(facts.rate_refusals(doc, _engine()), [account.OTHER_TAX])
        zero = _invoice(items=ZERO, taxes=[_vat_row(0.0, 0.0), _share("Shipping & Handling - SC", rate=15.0)])
        self.assertEqual(facts.rate_refusals(zero, _engine()), [account.OTHER_TAX])

    def test_unchanged_while_unsigned_and_other_types_still_post(self):
        for state, extra in (("neither", []), ("account", []), ("rate", ["uae_vat_account_not_named"])):
            for head in self.HEADS:
                with self.subTest(state=state, head=head):
                    _signed(self, state)
                    doc = _invoice(taxes=[_vat_row(), _share(head)])
                    self.assertEqual(facts.rate_refusals(doc, _engine()), extra)
        _signed(self, "both")
        for name, taxes in {"7 % fee on Chargeable": [_vat_row(), _share("Fees - SC", rate=7.0)],
                            "share on Expense Account": [_vat_row(), _share("Office - SC")],
                            "a row without an amount": [_vat_row(), _share(tax_amount=0.0,
                                                                           tax_amount_after_discount_amount=0.0)],
                            "VAT alone": [_vat_row()]}.items():
            with self.subTest(name=name):
                self.assertEqual(facts.rate_refusals(_invoice(taxes=taxes), _engine()), [])
                self.assertIsNone(self._post(_invoice(taxes=taxes)))

    def test_every_reason_at_once_and_the_rows_named_never_the_vat_row(self):
        _signed(self, "both")
        doc = _invoice(taxes=[_vat_row(15.0, 30.0, description="Output VAT"), _typed("VAT 5% - SC", description="Fee"),
                              _share("Shipping & Handling - SC", description="Tourism levy"), _share(description="")])
        self.assertEqual(facts.rate_refusals(doc, _engine()),
                         ["uae_vat_rate_not_standard", TYPED, account.OTHER_TAX])
        words = self._post(doc)
        self.assertIn(f'{DOCUMENT_LABELS[account.OTHER_TAX][1]} {self.ROWS} "Tourism levy", #4', words)
        self.assertIn(f'{DOCUMENT_LABELS[TYPED][1]} {self.ROWS} "Fee"', words)
        self.assertNotIn("Output VAT", words)
        self.assertNotIn("2210", words)

    def test_a_read_that_fails_once_refuses_and_names_the_row_each_type_read_once(self):
        _signed(self, "both")
        doc = _invoice(taxes=[_vat_row(), _share("Fees - SC", description="Freight share")])
        engine, reads = _engine(), []
        site = engine.db.get_all

        def get_all(doctype, filters, fields):  # the type read fails the first time only
            if set(filters) == {"name", "company"}:
                reads.append(filters["name"])
                if len(reads) == 1:
                    raise RuntimeError("read failed")
            return site(doctype, filters, fields)
        engine.db.get_all = get_all
        words = self._post(doc, engine)
        self.assertIn(f'{DOCUMENT_LABELS[account.OTHER_TAX][1]} {self.ROWS} "Freight share"', words)
        self.assertEqual(reads, ["Fees - SC"])  # read once; the VAT row's own account is not read
        counted, reads[:] = _engine(), []
        counted.db.get_all = get_all
        reads.append("primed")  # no failure this time: every type read once
        self.assertEqual(self._post(_invoice(taxes=[_vat_row(), _share("Fees - SC"), _typed("Freight - SC")]),
                                    counted), None)
        self.assertEqual(reads, ["primed", "Fees - SC", "Freight - SC"])

    def test_the_words_and_the_draft_sentence(self):
        english = DOCUMENT_LABELS[account.OTHER_TAX][1]
        self.assertIn("whose type is blank or cannot be read", english)
        self.assertNotIn("per piece", english)
        for code in (account.OTHER_TAX, account.OTHER_TAX_UNCHECKED):
            with self.subTest(code=code):
                self.assertIn(code, UNREVIEWED_ARABIC_LABELS)
                self.assertNotIn(code, account.NUMBERED)
                self.assertTrue(DOCUMENT_LABELS[code][0].strip())
                self.assertNotIn("2210", DOCUMENT_LABELS[code][1])
        self.assertIn("If one of these rows is not the VAT", DOCUMENT_LABELS[account.OTHER_TAX_UNCHECKED][1])
        self.assertIn("إن كان أحد هذه الأسطر ليس", DOCUMENT_LABELS[account.OTHER_TAX_UNCHECKED][0])
        for code in (account.OTHER_TAX, account.OTHER_TAX_UNCHECKED):  # the way out for an account without a type
            with self.subTest(code=code):
                self.assertIn("has no type, or its type cannot be read", DOCUMENT_LABELS[code][1])
                self.assertIn("دليل الحسابات", DOCUMENT_LABELS[code][0])
                # F4 of c300 (rules-stamp slice): never send the user to a type that posts and never prints.
                self.assertIn("with a type other than Tax the invoice posts but usually cannot print", DOCUMENT_LABELS[code][1])
                self.assertIn("لا يمكن طباعتها عادةً", DOCUMENT_LABELS[code][0])
                for old in ("set the type of the account", "set its type in the chart"):
                    self.assertNotIn(old, DOCUMENT_LABELS[code][1])


class TestADraftWithTwoRowsWorkedOutFromARate(unittest.TestCase):
    """Card 15, A, on the draft: while the rate pin says unsigned, two rows worked out from a rate on
    accounts of type Tax, or of a blank or unreadable type, are warned; once signed, posting decides."""

    OTHER = DOCUMENT_LABELS[getattr(account, "OTHER_TAX_UNCHECKED", account.RATE_UNCHECKED)][1]

    def _draft(self, doc, engine=None):
        engine = engine or _engine()
        facts.fill_defaults(doc, frappe_module=engine)
        return engine.messages

    def test_warned_while_unsigned_only(self):
        for state, warned in (("neither", True), ("account", True), ("rate", False), ("both", False)):
            for head in TestASecondRowWorkedOutFromARateIsRefusedOnceSigned.HEADS:
                with self.subTest(state=state, head=head):
                    _signed(self, state)
                    self.assertEqual(self._draft(_invoice(taxes=[_vat_row(), _share(head)])),
                                     [WARNING + " " + self.OTHER] if warned else [])

    def test_not_warned_for_one_such_row_or_another_type_and_never_a_stopped_save(self):
        for name, taxes in {"VAT alone": [_vat_row()], "7 % fee on Chargeable": [_vat_row(), _share("Fees - SC")],
                            "one levy, no VAT row": [_share()],
                            "a second row without an amount": [_vat_row(), _share(tax_amount=0.0,
                                                                                  tax_amount_after_discount_amount=0.0)]
                            }.items():
            with self.subTest(name=name):
                self.assertEqual(self._draft(_invoice(taxes=taxes)), [WARNING])
        broken = _engine()
        broken.db.get_all = mock.Mock(side_effect=RuntimeError("read failed"))
        facts.fill_defaults(_invoice(taxes=[_vat_row(), _share("Fees - SC")]), frappe_module=broken)  # no raise
        self.assertEqual(broken.messages, [WARNING + " " + self.OTHER])  # types that cannot be read: warned


if __name__ == "__main__":
    unittest.main()
