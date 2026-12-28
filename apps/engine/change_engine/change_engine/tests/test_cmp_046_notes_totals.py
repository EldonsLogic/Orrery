"""CMP-046, ADR-0179 (Proposed), review 6529776478 of the note comparison: a note's totals add up.

N-A: a credit note gave back more than its lines, VAT and charge rows through a cash discount on the
grand total, which the engine takes off the grand total alone. Now a note's grand total must be its
net total plus every tax and charge row, within half a unit per such figure (ADR-0179 point 7), for
a credit and a debit note, whichever discount made it so; the stored figures decide, never the
discount fields. A credit note on an original invoice whose own totals do not add up (a discount
after VAT, which an invoice may still be posted with; only its print refuses it) is refused for the
accountant, and so is a note with a rounded total, as the invoice print refuses one. Low 1: the
charges of an earlier credit note found only by a line are counted. Low 2: the words for a charge
row fit a discount row too. Synthetic data only; the real files stay unsigned.
"""

from __future__ import annotations

from change_engine.print_formats import uae_note_compare as compare
from change_engine.print_formats.document_labels import DOCUMENT_LABELS, UNREVIEWED_ARABIC_LABELS
from change_engine.tests.test_cmp_046_notes_charges import FREIGHT, _charge, _returning, _stored, _with_freight
from change_engine.tests.test_cmp_046_notes_compare import _earlier, _Signed, _site
from change_engine.tests.test_cmp_046_notes_posting import KINDS, _credit_line, _note, _original, _post, _tax, _words
from change_engine.tests.test_cmp_046_uae_tax_invoice import _ENV_PATCH, _vat_row

ROUNDED = "uae_rounded_total_unsupported"  # the invoice print's code (``uae_invoice_routing``)
CASH = {"apply_discount_on": "Grand Total", "is_cash_or_non_trade_discount": 1}


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def _half(grand, net=-100.0, vat=-5.0, **changes):
    """A credit note for one of SYNTH-AE-1's two pieces (net 100.00, VAT 5.00) with ``grand`` as its total."""
    return _note(items=[_credit_line(-1.0, net)], net_total=net, total_taxes_and_charges=vat, grand_total=grand,
                 taxes=[_vat_row(5.0, vat, tax_amount=vat)], **changes)


def _discounted(grand=189.0):
    """SYNTH-AE-1 posted with a cash discount of 21.00 after VAT: net 200.00, VAT 10.00, total 189.00."""
    return _site(original=_original(grand_total=grand, discount_amount=21.0, **CASH))


class TestNAANotesTotalIsItsRows(_Signed):
    def assertTotals(self, doc, engine=None):
        words = _post(doc, engine or _site()) or ""
        self.assertIn(_words(compare.TOTALS_DIFFER), words)
        return words

    def test_the_case_of_the_review_is_refused(self):
        # One piece back, net -100.00, VAT -5.00, a cash discount of +105.00: 210.00 given back.
        words = self.assertTotals(_half(-210.0, discount_amount=105.0, **CASH))
        self.assertNotIn(_words(compare.EXCEEDS), words)  # within the invoice's grand total: the old check let it post
        self.assertNotIn(_words(compare.CHARGE_EXCEEDS), words)

    def test_then_the_honest_return_of_each_piece_posts(self):
        self.assertPosts(_half(-105.0))
        self.assertPosts(_half(-105.0), _site(_earlier()))  # the second piece, after the first

    def test_half_a_unit_per_figure_and_no_more(self):
        # Net and one VAT account: two figures, 0.01 either way.
        for grand in (-105.01, -104.99):
            with self.subTest(grand=grand):
                self.assertPosts(_half(grand))
        for grand in (-105.02, -104.98):
            with self.subTest(grand=grand):
                self.assertTotals(_half(grand))

    def test_a_note_with_nothing_on_it_has_no_allowance(self):
        price = _note(items=[_credit_line(0.0, 0.0)], net_total=0.0, total_taxes_and_charges=0.0, grand_total=-0.01,
                      taxes=[_vat_row(5.0, 0.0, tax_amount=0.0)])
        self.assertTotals(price)

    def test_a_debit_note_charges_no_more_and_no_less_than_its_rows(self):
        debit = lambda grand, **kw: _note(KINDS[1], grand_total=grand, **kw)
        self.assertPosts(debit(210.0))
        self.assertTotals(debit(260.0, discount_amount=-50.0, **CASH))  # charges more than its rows
        self.assertTotals(debit(160.0, discount_amount=50.0, **CASH))  # less: its VAT is then on money not charged

    def test_a_credit_note_giving_back_less_than_its_rows_is_refused_too(self):
        # The strict reading: the VAT row reverses 5.00 on 100.00 that is not given back in full.
        self.assertTotals(_half(-84.0, discount_amount=-21.0, **CASH))

    def test_the_discount_fields_do_not_decide(self):
        self.assertPosts(_half(-105.0, discount_amount=0.0, **CASH))  # the cash box ticked, nothing taken off
        # A percentage below 0 gives the same +105.00 (neither field is held to 0 or more by the engine).
        self.assertTotals(_half(-210.0, additional_discount_percentage=-100.0, discount_amount=105.0, **CASH))
        self.assertTotals(_half(-210.0, discount_amount=0.0, apply_discount_on="Net Total"))  # the field says nothing

    def test_a_trade_discount_spread_into_the_lines_posts(self):
        # On the net total: the engine spreads it into the line amounts, so the rows add up.
        self.assertPosts(_half(-94.5, net=-90.0, vat=-4.5, apply_discount_on="Net Total", discount_amount=-10.0))
        # On the grand total, not cash: the same, with the engine's own rounding left over (worked out
        # as ``taxes_and_totals.py`` does, 15.129.2): net -9.88, VAT -0.49, total -10.38 (rows -10.37).
        self.assertPosts(_half(-10.38, net=-9.88, vat=-0.49, apply_discount_on="Grand Total", discount_amount=-0.27))
        self.assertPosts(_half(-9.57, net=-9.12, vat=-0.46, apply_discount_on="Grand Total", discount_amount=-1.0))

    def test_every_charge_row_counts(self):
        self.assertPosts(_returning(-2.0, -200.0, -10.0, _charge(-50.0)), _with_freight())
        over = _returning(-2.0, -200.0, -10.0, _charge(-50.0))
        over.grand_total = -310.0
        self.assertTotals(over, _with_freight())
        # Three figures (net, VAT, freight): 0.015, so 0.01 posts and 0.02 does not.
        near = _returning(-2.0, -200.0, -10.0, _charge(-50.0))
        near.grand_total = -260.01
        self.assertPosts(near, _with_freight())
        near.grand_total = -260.02
        self.assertTotals(near, _with_freight())


class TestAnOriginalWithADiscountAfterVat(_Signed):
    """An invoice that took a cash discount off its grand total (it posts; only its print refuses it):
    which part of it a return carries is for the accountant, so every credit note on it is refused."""

    def assertOriginal(self, doc, engine):
        words = _post(doc, engine) or ""
        self.assertIn(_words(compare.ORIGINAL_TOTALS_DIFFER), words)
        return words

    def test_full_partial_and_without_the_discount_are_refused(self):
        self.assertOriginal(_note(grand_total=-189.0, discount_amount=-21.0, **CASH), _discounted())
        self.assertOriginal(_half(-84.0, discount_amount=-21.0, **CASH), _discounted())  # the return maker's copy
        self.assertOriginal(_half(-94.5, discount_amount=-10.5, **CASH), _discounted())  # shared out
        self.assertOriginal(_note(), _discounted())  # the discount removed

    def test_an_original_that_adds_up_is_not_refused_and_a_debit_note_is_not_held_to_it(self):
        self.assertPosts(_note(), _site(original=_original(grand_total=210.01)))  # within its allowance
        self.assertOriginal(_note(), _site(original=_original(grand_total=210.02)))
        self.assertPosts(_note(KINDS[1]), _discounted())  # a debit note raises: held to its own rows only


class TestARoundedTotalOnANote(_Signed):
    def test_a_rounding_adjustment_is_refused_as_on_an_invoice(self):
        for kind in (KINDS[0], KINDS[1]):
            with self.subTest(kind=kind):
                self.assertRefused(ROUNDED, _note(kind, rounding_adjustment=0.4, rounded_total=-209.6))
        self.assertRefused(ROUNDED, _note(rounding_adjustment=-0.4, rounded_total=-210.4))

    def test_a_rounded_original_does_not_refuse_an_unrounded_note(self):
        # Asked 210.00 for 210.40: the full return gives back 210.40 (ADR-0179 point 7, accountant question 4).
        rounded = lambda: _site(original=_original(grand_total=210.4, net_total=200.38, rounding_adjustment=-0.4,
                                                   rounded_total=210.0), lines={"L1": {"net_amount": 200.38}},
                                taxes=[_tax(amount=10.02)])
        full = lambda **kw: _note(items=[_credit_line(-2.0, -200.38)], net_total=-200.38, grand_total=-210.4,
                                  taxes=[_vat_row(5.0, -10.02, tax_amount=-10.02)], **kw)
        self.assertPosts(full(), rounded())
        self.assertRefused(ROUNDED, full(rounding_adjustment=0.4, rounded_total=-210.0), rounded())

    def test_no_adjustment_posts(self):
        self.assertPosts(_note(rounding_adjustment=0.0, rounded_total=-210.0))
        self.assertPosts(_note(rounding_adjustment=None, rounded_total=0.0))
        self.assertPosts(_note())  # the field not there at all


class TestLow1ChargesOfOlderNotesFoundByALine(_Signed):
    def test_freight_given_back_by_a_note_that_names_only_a_line_is_counted(self):
        head, rows, taxes = _earlier("SYNTH-AE-CN-0", qty=-1.0, net=-100.0, vat=-5.0, return_against=None)
        head["grand_total"] = -155.0
        older = (head, rows, taxes + [_stored(-50.0, FREIGHT, "SYNTH-AE-CN-0")])
        words = _post(_returning(-1.0, -100.0, -5.0, _charge(-50.0)), _with_freight(older)) or ""
        self.assertIn(_words(compare.CHARGE_EXCEEDS), words)
        self.assertIn(f'"{FREIGHT}"', words)
        self.assertPosts(_returning(-1.0, -100.0, -5.0), _with_freight(older))


class TestLow2TheWordsFitADiscountRow(_Signed):
    def test_a_discount_row_is_not_said_to_be_charged(self):
        english = _words(compare.CHARGE_EXCEEDS)
        self.assertNotIn("more than the original invoice charged", english)
        self.assertIn("discount", english)
        self.assertTrue(english.rstrip().endswith("Account:"))  # the account's name follows
        self.assertTrue(DOCUMENT_LABELS[compare.CHARGE_EXCEEDS][0].rstrip().endswith(":"))
        discount = _with_freight(freight=-10.0)
        self.assertIn(english, _post(_returning(-1.0, -100.0, -5.0, _charge(-0.01)), discount) or "")


class TestTheNewWords(_Signed):
    def test_both_languages_marked_for_the_native_reader_and_no_engine_name(self):
        for code in (compare.TOTALS_DIFFER, compare.ORIGINAL_TOTALS_DIFFER):
            arabic, english = DOCUMENT_LABELS[code]
            with self.subTest(code=code):
                self.assertTrue(arabic.strip() and english.strip())
                self.assertIn(code, UNREVIEWED_ARABIC_LABELS)
                for name in ("frappe", "erpnext", "sales taxes and charges", "grand_total", "discount_amount"):
                    self.assertNotIn(name, (arabic + english).lower())


if __name__ == "__main__":
    import unittest

    unittest.main()
