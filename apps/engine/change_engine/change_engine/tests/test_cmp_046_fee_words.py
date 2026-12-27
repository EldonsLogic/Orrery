"""CMP-046: the words of a refusal for a fee, freight or rounding typed beside a right VAT row, and
the rate kinds of the typed-amount check (rows "3, 5", 7 and 17 of Eldon's side's read of #1027;
items 1 and 6 of Eldon's side's read of #1049).

A tax amount typed by hand on another account of type Tax, beside a right VAT row, gets its own code
and words that name the row as the person typed it and say to enter it as an invoice line; the old
words stay where they are right. Which invoices post does not change (shown with today's unsigned
files and with files signed in a test). Synthetic data only.
"""

from __future__ import annotations

import unittest

from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats import uae_vat_account as account
from change_engine.print_formats.document_labels import DOCUMENT_LABELS
from change_engine.tests.test_cmp_046_uae_tax_invoice import _ENV_PATCH, CHART, VAT_ACCOUNT, _Site, _item, _record, _vat_row
from change_engine.tests.test_cmp_046_vat_rate_file import use_signed_vat_copy
from change_engine.tests import test_cmp_046_vat_rate_print as print_tests  # a module: its tests run there

TYPED = account.TYPED_BESIDE_VAT
OLD = account.NOT_PERCENTAGE
CITY_FEE = "2300 - City Fee - SC"  # a tax account whose name starts with its number
ACCOUNTANT = ("عندئذ تكون لهذا البند معاملته الضريبية الخاصة، فاسأل محاسب الشركة عنها.",
              "That line then has its own VAT treatment: ask the company's accountant about it.")  # review M1


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def _typed(head="VAT 5% - SC", **fields):
    fields = {"rate": 0.0, "charge_type": "Actual", "tax_amount": 30.0,
              "tax_amount_after_discount_amount": 30.0, **fields}
    return _record(account_head=head, **fields)


def _engine():
    """The synthetic site, plus a city fee account of type Tax whose name carries its number."""
    engine, site = print_tests._Engine(), _Site().db.get_all

    def get_all(doctype, filters, fields):
        if filters.get("name") == CITY_FEE:
            return [{"name": CITY_FEE, "company": filters["company"], "account_type": "Tax"}]
        return site(doctype, filters, fields)
    engine.db.get_all = get_all
    return engine


def _invoice(**changes):
    return print_tests.TestPostingComparesTheRateOnceTheFileIsReviewed._invoice(None, **changes)


def _refusals(doc):
    return facts.rate_refusals(doc, _engine())


def _posting_words(doc):
    try:
        facts.check_before_posting(doc, frappe_module=_engine())
    except ValueError as exc:
        return str(exc)
    return None


class TestATypedRowBesideARightVatRowIsNamed(unittest.TestCase):
    def setUp(self):
        use_signed_vat_copy(self)

    def test_own_code_beside_a_right_vat_row_old_code_where_it_is_right(self):
        self.assertEqual(_refusals(_invoice(taxes=[_vat_row(), _typed(description="City fee")])), [TYPED])
        zero = [_item(custom_vat_category="Z")]
        right_zero = _invoice(items=zero, taxes=[_vat_row(0.0, 0.0), _typed(description="Rounding")])
        self.assertEqual(_refusals(right_zero), [TYPED])  # a right VAT row at 0 % counts too
        # No row on the VAT account at all: its own words, which fit a fee too (Eldon's item 1 on #1049).
        self.assertEqual(_refusals(_invoice(items=zero, taxes=[_typed()])), [account.ROW_MISSING])
        self.assertEqual(_refusals(_invoice(taxes=[_typed(VAT_ACCOUNT)])), [OLD])  # VAT typed on its account
        on_net_wrong = _invoice(taxes=[_vat_row(charge_type="On Previous Row Total"), _typed()])
        self.assertEqual(_refusals(on_net_wrong), [OLD])  # the VAT row is not right
        for rows in ([_vat_row(0.0, 0.0, charge_type="On Previous Row Total")], [_vat_row(0.0, 0.0)] * 2):
            with self.subTest(rows=rows):  # without a rate: a VAT row of another kind, or two
                self.assertEqual(_refusals(_invoice(items=zero, taxes=[*rows, _typed()])), [OLD])

    def test_a_wrong_rate_and_a_typed_row_give_both_reasons(self):  # Eldon's item 1 on #1049
        doc = _invoice(taxes=[_vat_row(15.0), _typed(description="City fee")])
        self.assertEqual(_refusals(doc), ["uae_vat_rate_not_standard", TYPED])
        words = _posting_words(doc)
        self.assertIn(DOCUMENT_LABELS["uae_vat_rate_not_standard"][1], words)
        self.assertIn(DOCUMENT_LABELS[TYPED][1], words)

    def test_the_words_name_each_row_as_plain_text_and_no_account_number(self):
        doc = _invoice(taxes=[_vat_row(), _typed(CITY_FEE, description="City Fee"),
                              _typed(description="<img src=x onerror=alert(1)> R&D  fee"),
                              _typed(description="   ")])
        words = _posting_words(doc)
        english = DOCUMENT_LABELS[TYPED][1]
        self.assertIn(english, words)
        self.assertIn("enter it as an invoice line", english)
        # Eldon's item 6 on #1049: the engine refuses a negative line at posting unless a setting is on
        # (status_updater.py lines 259-269, 15.129.2), so a rounding difference is not sent there.
        self.assertNotIn("rounding", english)
        self.assertNotIn("تقريب", DOCUMENT_LABELS[TYPED][0])
        self.assertIn(DOCUMENT_LABELS["uae_tax_row_typed_rows"][1] + ' "City Fee", "R&amp;D fee", #4', words)
        self.assertNotIn("<img", words)
        self.assertNotIn("2300", words)
        self.assertNotIn("2210", words)
        self.assertNotIn(DOCUMENT_LABELS[OLD][1], words)
        self.assertNotIn(DOCUMENT_LABELS["uae_vat_account_number"][1], words)
        for filled in ("2300 - City Fee", "2300 - City Fee - SC"):  # as the engine fills it from the head
            with self.subTest(filled=filled):
                words = _posting_words(_invoice(taxes=[_vat_row(), _typed(CITY_FEE, description=filled)]))
                self.assertNotIn("2300", words)
                self.assertIn('"City Fee', words)
        kept = _posting_words(_invoice(taxes=[_vat_row(), _typed(CITY_FEE, description="Fee 2300 - city")]))
        self.assertIn('"Fee 2300 - city"', kept)  # only the row's own leading number is dropped
        only = _posting_words(_invoice(taxes=[_vat_row(), _typed(CITY_FEE, description="2300 - ")]))
        self.assertIn(DOCUMENT_LABELS["uae_tax_row_typed_rows"][1] + " #2", only)
        long = _invoice(taxes=[_vat_row(), _typed(description="x" * 200)])
        self.assertIn('"' + "x" * 59 + "\u2026" + '"', _posting_words(long))

    def _names(self, description):
        doc = _invoice(taxes=[_vat_row(), _typed(CITY_FEE, description=description)])
        return account.typed_row_names(doc, _engine())

    def test_controls_and_direction_marks_are_dropped_arabic_marks_stay(self):  # review L2
        for mark in ("\u202a", "\u202e", "\u2066", "\u2069", "\u200b", "\x00", "\x07", "\x1b", "\x7f", "\x9b"):
            with self.subTest(mark=repr(mark)):
                self.assertEqual(self._names(f"City{mark} fee{mark}"), ['"City fee"'])
        self.assertEqual(self._names("City\nFee\tdue"), ['"City Fee due"'])  # a line break is a space
        self.assertEqual(self._names("\u202e2300 - City Fee"), ['"City Fee"'])  # no number leaks past a mark
        self.assertEqual(self._names("\u202e\u200b\x00"), ["#2"])
        arabic = "رسم البلديّة \u0631\u064b"  # shadda and tanwin, and the zero-width non-joiner below
        self.assertEqual(self._names(arabic + "\u200c"), [f'"{arabic}\u200c"'])

    def test_a_long_description_is_cut_before_the_tags_are_read(self):  # review L3
        self.assertEqual(self._names("<" * 40000), ["#2"])  # an open tag to the cut is dropped
        self.assertEqual(self._names("<" * 40000 + ">City fee"), ["#2"])  # the tag is never closed in reach
        self.assertEqual(self._names("x" * 290 + "<div style='" + "y" * 50), ['"' + "x" * 59 + "\u2026" + '"'])
        self.assertEqual(self._names("Fee < 5"), ['"Fee &lt; 5"'])  # a short text keeps its "<"

    def test_the_old_words_stay_for_vat_typed_on_its_own_account(self):
        words = _posting_words(_invoice(taxes=[_typed(VAT_ACCOUNT, description="VAT")]))
        self.assertIn(DOCUMENT_LABELS[OLD][1], words)
        self.assertNotIn(DOCUMENT_LABELS[TYPED][1], words)

    def test_arabic_is_marked_for_a_native_reader_and_names_no_engine(self):
        for key in (TYPED, "uae_tax_row_typed_rows"):
            arabic, english = DOCUMENT_LABELS[key]
            self.assertTrue(arabic.strip() and english.strip())
            self.assertNotIn("frappe", english.lower())
            self.assertNotIn("erpnext", english.lower())
        self.assertNotIn(TYPED, account.NUMBERED)


class TestAFeeWithoutVatSaysWhatToDo(unittest.TestCase):
    """Row 7: the words for an invoice without VAT but with a fee as a percentage (no rule change)."""

    def test_both_messages_carry_the_sentence(self):
        for code in ("uae_vat_row_missing", "uae_vat_account_not_in_books"):
            with self.subTest(code=code):
                arabic, english = DOCUMENT_LABELS[code]
                self.assertTrue(english.endswith("If no VAT is due, enter the fee as an invoice line. " + ACCOUNTANT[1]))
                self.assertTrue(arabic.endswith("فأدخل الرسم بنداً في الفاتورة. " + ACCOUNTANT[0]))

    def test_the_typed_row_words_send_to_the_accountant_or_the_chart_keeper(self):  # review M1, L4
        arabic, english = DOCUMENT_LABELS[TYPED]
        self.assertIn("instead of a tax row. " + ACCOUNTANT[1], english)
        self.assertIn("بدلاً من سطر ضريبة. " + ACCOUNTANT[0], arabic)
        self.assertTrue(english.endswith("If it is not a fee, ask whoever keeps the chart of accounts to check the row."))
        self.assertTrue(arabic.endswith("وإن لم يكن رسماً، فاطلب ممن يدير دليل الحسابات مراجعة السطر."))

    def test_the_rule_is_unchanged(self):
        use_signed_vat_copy(self)
        fee = _record(rate=7.0, account_head="Fees - SC", charge_type="On Net Total",
                      tax_amount_after_discount_amount=14.0)
        self.assertEqual(_refusals(_invoice(taxes=[fee])), [account.ROW_MISSING])
        self.assertIn("enter the fee as an invoice line", _posting_words(_invoice(taxes=[fee])))


class TestTheRateKindsAreNotTyped(unittest.TestCase):
    """Row 17: "On Previous Row Amount" and "On Previous Row Total" are computed as a share, never
    typed. "On Item Quantity" left the list (Eldon's side's Medium on #1027 and #1059): an amount per
    piece is judged as typed (``test_cmp_046_draft_warning.TestAnAmountPerPieceIsJudgedAsTyped``)."""

    def test_each_rate_kind_with_an_amount_on_a_tax_account_is_not_typed(self):
        use_signed_vat_copy(self)
        for kind in ("On Previous Row Amount", "On Previous Row Total"):
            with self.subTest(kind=kind):
                row = _typed(charge_type=kind, rate=1.0, tax_amount=2.0, tax_amount_after_discount_amount=2.0)
                doc = _invoice(taxes=[_vat_row(), row])
                self.assertFalse(account.typed_on_tax_account(doc, _engine()))
                # Not typed, but a second tax row on a Tax account: refused once signed (card 15, A).
                self.assertEqual(_refusals(doc), [account.OTHER_TAX])
        self.assertTrue(account.typed_on_tax_account(_invoice(taxes=[_vat_row(), _typed()]), _engine()))


class TestWhatPostsIsUnchanged(unittest.TestCase):
    """Freight and fees on Chargeable and Expense Account, zero-rated, exempt, credit note."""

    def _cases(self):
        expense = _typed("Expense - SC", description="Bank charge")
        return {
            "freight on Chargeable": _invoice(taxes=[_vat_row(), _typed("Freight - SC", description="Freight")]),
            "fee on Chargeable": _invoice(taxes=[_vat_row(), _typed("Fees - SC", charge_type="")]),
            "fee on Expense Account": _invoice(taxes=[_vat_row(), expense]),
            "zero-rated": _invoice(items=[_item(custom_vat_category="Z")], taxes=[_vat_row(0.0, 0.0)],
                                   total_taxes_and_charges=0.0, grand_total=200.0),
            "exempt": _invoice(items=[_item(is_exempt=1)], taxes=[], total_taxes_and_charges=0.0,
                               grand_total=200.0),
        }

    def test_unsigned_files_post_everything_as_before(self):
        note = _invoice(is_return=1, taxes=[_vat_row(), _typed(description="City fee")])
        for name, doc in {**self._cases(), "typed beside VAT": _invoice(taxes=[_vat_row(), _typed()]),
                          "credit note": note}.items():
            with self.subTest(name=name):
                self.assertEqual(_refusals(doc), [])
                self.assertIsNone(_posting_words(doc))

    def test_signed_files_post_the_same_invoices(self):
        use_signed_vat_copy(self)
        CHART.setdefault("Expense - SC", "Expense Account")
        self.addCleanup(CHART.pop, "Expense - SC")
        for name, doc in self._cases().items():
            with self.subTest(name=name):
                self.assertEqual(_refusals(doc), [])
                self.assertIsNone(_posting_words(doc))
        # Turned (CMP-046 notes slice): a credit note with a city fee typed on a Tax account beside
        # the VAT row posted with signed files; it now gets the invoice's checks and words
        # (test_cmp_046_notes_posting.py).


if __name__ == "__main__":
    unittest.main()
