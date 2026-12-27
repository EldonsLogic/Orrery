"""CMP-046, ADR-0179 (Proposed): once the rate pin says signed, a UAE credit or debit note is compared
line by line with its original invoice: the same VAT rate on each line (OPEN 1 of ADR-0178), and a
credit note, with every earlier posted credit note on the same invoice, never takes back more
quantity, amount, VAT or total than the original carries (OPEN 2).

Every rule here is a strict reading for the accountant (ADR-0179); the real files stay unsigned, so
nothing of this runs today. Each refusal is paired with a near-identical note that posts, and every
assertion names the exact words, so a fake engine call that fails cannot pass for a refusal.
Synthetic data only.
"""

from __future__ import annotations

import unittest

from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats import uae_note_compare as compare
from change_engine.print_formats.document_labels import DOCUMENT_LABELS, UNREVIEWED_ARABIC_LABELS
from change_engine.tests import test_cmp_046_vat_rate_print as print_tests
from change_engine.tests.test_cmp_046_notes_posting import (
    KINDS,
    Deadlock,
    LockNotHadAtOnce,
    _books,
    _credit_line,
    _engine,
    _note,
    _original,
    _post,
    _tax,
    _words,
)
from change_engine.tests.test_cmp_046_uae_tax_invoice import _ENV_PATCH, VAT_ACCOUNT, _record, _vat_row
from change_engine.tests.test_cmp_046_vat_rate_file import use_signed_vat_copy

NEW_CODES = (compare.LINE_UNMATCHED, compare.VAT_DIFFERS, compare.ORIGINALS_SEVERAL, compare.CURRENCY_DIFFERS,
             compare.WRONG_DIRECTION, compare.EXCEEDS, compare.EARLIER_UNUSABLE, compare.VAT_AMOUNT_DIFFERS,
             compare.TRY_AGAIN)
DEBIT = KINDS[1]
ZERO_ON_VAT = '{"%s": 0}' % VAT_ACCOUNT  # a line at 0 % under the VAT account's key


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def _earlier(name="SYNTH-AE-CN-0", qty=-1.0, net=-100.0, vat=-5.0, link="L1", lines=None, **changes):
    """A posted credit note on SYNTH-AE-1, as stored: its head, its lines and its VAT row."""
    head = _original(name, **{"is_return": 1, "return_against": "SYNTH-AE-1", "net_total": net,
                              "grand_total": net + vat, facts.SUPPLY_DATE_FIELD: None, **changes})
    rows = lines if lines is not None else {f"{name}-1": {"parent": name, "stock_qty": qty, "net_amount": net,
                                                          "sales_invoice_item": link}}
    return head, rows, [_tax(name, amount=vat)]


def _site(*earlier, original=None, lines=None, taxes=None, **kw):
    """SYNTH-AE-1 (one line ``L1``: 2 pieces, 200, VAT 5 % = 10) and any earlier notes on it."""
    invoices, all_lines = [original or _original()], dict(lines or {})
    all_taxes = [_tax()] if taxes is None else list(taxes)
    for head, rows, tax_rows in earlier:
        invoices.append(head)
        all_lines.update(rows)
        all_taxes += tax_rows
    return _books(print_tests._Engine(), invoices, all_lines, taxes=all_taxes, **kw)


def _credit(qty, net, vat, link="L1", **changes):
    return _note(items=[_credit_line(qty, net, link)], net_total=net, total_taxes_and_charges=vat,
                 grand_total=net + vat, taxes=[_vat_row(5.0, vat, tax_amount=vat)], **changes)


class _Signed(unittest.TestCase):
    def setUp(self):
        use_signed_vat_copy(self)

    def assertRefused(self, code, doc, engine=None):
        self.assertIn(_words(code), _post(doc, engine or _site()) or "")

    def assertPosts(self, doc, engine=None):
        self.assertIsNone(_post(doc, engine or _site()))


class TestOpen1EachLineCarriesItsOriginalLinesVat(_Signed):
    def test_a_mixed_original_is_credited_line_by_line(self):
        site = lambda: _site(lines={"L2": {"item_code": "ITEM-2", "item_tax_rate": ZERO_ON_VAT, "stock_qty": 1.0,
                                           "net_amount": 100.0}},
                             original=_original(net_total=300.0, grand_total=310.0))
        at_5 = _credit_line(-1.0, -100.0)
        at_0 = _credit_line(-1.0, -100.0, "L2", item_code="ITEM-2", item_tax_rate=ZERO_ON_VAT)
        both = dict(net_total=-200.0, total_taxes_and_charges=-5.0, grand_total=-205.0,
                    taxes=[_vat_row(5.0, -5.0, tax_amount=-5.0)])
        self.assertPosts(_note(items=[at_5, at_0], **both), site())
        wrong_0 = _credit_line(-1.0, -100.0, "L2", item_code="ITEM-2")  # the VAT row's 5 % on a 0 % line
        self.assertRefused(compare.VAT_DIFFERS, _note(items=[at_5, wrong_0], **both), site())
        wrong_5 = _credit_line(-1.0, -100.0, item_tax_rate=ZERO_ON_VAT)  # 0 % on the 5 % line
        self.assertRefused(compare.VAT_DIFFERS, _note(items=[wrong_5, at_0], **both), site())

    def test_no_vat_or_0_percent_against_a_taxed_line_and_the_other_way_round(self):
        for name, doc in (("no VAT row", _note(taxes=[], total_taxes_and_charges=0.0, grand_total=-200.0)),
                          ("0 % row", _note(rate=0.0, total_taxes_and_charges=0.0, grand_total=-200.0)),
                          ("line rate 0", _note(items=[_credit_line(item_tax_rate=ZERO_ON_VAT)]))):
            with self.subTest(name=name):
                self.assertRefused(compare.VAT_DIFFERS, doc)
        untaxed = lambda: _site(taxes=[], original=_original(grand_total=200.0))
        self.assertRefused(compare.VAT_DIFFERS, _note(), untaxed())
        self.assertPosts(_note(taxes=[], total_taxes_and_charges=0.0, grand_total=-200.0), untaxed())

    def test_a_line_that_names_no_original_line_or_another_item_is_refused(self):
        for kind in KINDS:
            with self.subTest(kind=kind):
                note = _note(kind)
                self.assertPosts(note)
                note.items[0].sales_invoice_item = None  # the header still names the invoice
                self.assertRefused(compare.LINE_UNMATCHED, note)
        self.assertRefused(compare.LINE_UNMATCHED, _note(items=[_credit_line(item_code="ITEM-9")]))

    def test_one_note_corrects_one_invoice(self):
        second = _original("SYNTH-AE-2")  # the same date of supply as SYNTH-AE-1
        engine = lambda: _books(print_tests._Engine(), [_original(), second], taxes=[_tax(), _tax("SYNTH-AE-2")])
        self.assertRefused(compare.ORIGINALS_SEVERAL,
                           _note(items=[_credit_line(-1.0, -100.0), _credit_line(-1.0, -100.0, "L-SYNTH-AE-2")]),
                           engine())
        self.assertRefused(compare.ORIGINALS_SEVERAL, _note(items=[_credit_line(link="L-SYNTH-AE-2")]), engine())
        self.assertPosts(_note(return_against="SYNTH-AE-2", items=[_credit_line(link="L-SYNTH-AE-2")]), engine())

    def test_an_original_whose_vat_cannot_be_read_refuses(self):
        site = _site(lines={"L1": {"item_tax_rate": "{not json"}})
        self.assertRefused(facts.NOTE_ORIGINAL_UNUSABLE, _note(), site)


class TestOpen2ACreditNoteTakesBackNoMoreThanIsLeft(_Signed):
    def test_more_quantity_or_amount_than_the_line_is_refused(self):
        self.assertPosts(_note())
        self.assertRefused(compare.EXCEEDS, _credit(-3.0, -200.0, -10.0))
        self.assertRefused(compare.EXCEEDS, _credit(-2.0, -201.0, -10.0))

    def test_earlier_posted_credit_notes_are_added_up(self):
        self.assertRefused(compare.EXCEEDS, _note(), _site(_earlier()))
        self.assertPosts(_credit(-1.0, -100.0, -5.0), _site(_earlier()))
        two = _site(_earlier(), _earlier("SYNTH-AE-CN-00"))
        self.assertRefused(compare.EXCEEDS, _credit(-1.0, -100.0, -5.0), two)

    def test_a_cancelled_or_draft_earlier_note_and_an_earlier_debit_note_are_not_counted(self):
        for name, changes in (("cancelled", {"docstatus": 2}), ("draft", {"docstatus": 0})):
            with self.subTest(name=name):
                self.assertPosts(_note(), _site(_earlier(**changes)))
        debit = _earlier("SYNTH-AE-DN-0", qty=1.0, net=100.0, vat=5.0, is_return=0, is_debit_note=1)
        self.assertPosts(_note(), _site(debit))  # a debit note neither lowers nor raises what is left
        self.assertRefused(compare.EXCEEDS, _credit(-3.0, -300.0, -15.0), _site(debit))

    def test_the_same_line_twice_and_the_same_item_on_two_lines(self):
        halves = [_credit_line(-1.5, -150.0), _credit_line(-1.5, -150.0)]
        self.assertRefused(compare.EXCEEDS, _note(items=halves, net_total=-300.0, grand_total=-315.0,
                                                  taxes=[_vat_row(5.0, -15.0, tax_amount=-15.0)]))
        twice = lambda: _site(lines={"L2": {}}, original=_original(net_total=400.0, grand_total=420.0),
                              taxes=[_tax(amount=20.0)])  # ITEM-1 on L1 and on L2
        both = dict(net_total=-400.0, grand_total=-420.0, taxes=[_vat_row(5.0, -20.0, tax_amount=-20.0)])
        self.assertPosts(_note(items=[_credit_line(), _credit_line(link="L2")], **both), twice())
        self.assertRefused(compare.EXCEEDS,
                           _note(items=[_credit_line(-3.0, -300.0), _credit_line(-1.0, -100.0, "L2")], **both),
                           twice())

    def test_each_line_is_held_even_when_the_invoice_has_room(self):
        twice = lambda *earlier: _site(*earlier, lines={"L2": {}}, taxes=[_tax(amount=20.0)],
                                       original=_original(net_total=400.0, grand_total=420.0))
        both = dict(net_total=-300.0, grand_total=-315.0, taxes=[_vat_row(5.0, -15.0, tax_amount=-15.0)])
        self.assertPosts(_note(items=[_credit_line(-2.0, -200.0), _credit_line(-1.0, -100.0, "L2")], **both), twice())
        self.assertRefused(compare.EXCEEDS,  # 250 of L1's 200; the invoice's 400 is not reached
                           _note(items=[_credit_line(-2.0, -250.0), _credit_line(-1.0, -50.0, "L2")], **both), twice())
        all_of_l1 = _earlier(qty=-2.0, net=-200.0, vat=-10.0)
        self.assertPosts(_credit(-1.0, -100.0, -5.0, link="L2"), twice(all_of_l1))
        self.assertRefused(compare.EXCEEDS, _credit(-1.0, -100.0, -5.0), twice(all_of_l1))

    def test_an_earlier_debit_note_is_not_matched_line_by_line(self):
        loose = _earlier("SYNTH-AE-DN-0", qty=1.0, net=100.0, vat=5.0, link=None, is_return=0, is_debit_note=1)
        self.assertPosts(_note(), _site(loose))

    def test_a_credit_note_names_its_invoice_and_older_notes_that_do_not_still_count(self):
        # Round 1 fix (B1): later notes find a credit note by return_against only, so it must be set.
        for site in (_site(), _site(_earlier(return_against=None))):
            self.assertRefused(compare.ORIGINAL_MISSING, _credit(-1.0, -100.0, -5.0, return_against=None), site)
        # A credit note from before the signature that names no invoice is found by a plain read.
        older = lambda: _site(_earlier(return_against=None))
        self.assertPosts(_credit(-1.0, -100.0, -5.0), older())
        self.assertRefused(compare.EXCEEDS, _note(), older())
        engine = older()
        self.assertIsNone(_post(_credit(-1.0, -100.0, -5.0), engine))
        self.assertIn(("Sales Invoice", ("customer", "docstatus", "is_return"), False), engine.reads)

    def test_an_earlier_note_that_cannot_be_matched_line_by_line_refuses(self):
        cases = {
            "an unlinked line": _earlier(link=None),
            "another currency": _earlier(currency="USD", conversion_rate=3.6725),
            "a line of this invoice on a note for another": _earlier(return_against="SYNTH-AE-9"),
        }
        for name, earlier in cases.items():
            with self.subTest(name=name):
                self.assertRefused(compare.EARLIER_UNUSABLE, _credit(-1.0, -100.0, -5.0), _site(earlier))

    def test_signs_negative_and_zero_lines(self):
        self.assertRefused(compare.WRONG_DIRECTION, _note(items=[_credit_line(1.0, 100.0)], net_total=100.0))
        self.assertPosts(_note(items=[_credit_line(), _credit_line(0.0, 0.0)]))  # a zero line takes nothing
        discount = lambda: _site(lines={"L2": {"item_code": "DISC", "stock_qty": 1.0, "net_amount": -20.0}},
                                 original=_original(net_total=180.0, grand_total=189.0), taxes=[_tax(amount=9.0)])
        back = _credit_line(-1.0, 20.0, "L2", item_code="DISC")  # the discount line taken back: opposite sign
        both = dict(net_total=-180.0, grand_total=-189.0, taxes=[_vat_row(5.0, -9.0, tax_amount=-9.0)])
        self.assertPosts(_note(items=[_credit_line(), back], **both), discount())
        wrong = _credit_line(-1.0, -20.0, "L2", item_code="DISC")  # more discount on a credit note
        self.assertRefused(compare.WRONG_DIRECTION, _note(items=[_credit_line(), wrong], **both), discount())

    def test_more_vat_or_a_larger_total_than_the_invoice_is_refused(self):
        self.assertRefused(compare.EXCEEDS, _credit(-2.0, -200.0, -20.0))  # VAT row above the original's
        freight = _record(rate=0.0, account_head="Freight - SC", charge_type="Actual", tax_amount=-500.0,
                          tax_amount_after_discount_amount=-500.0, description="Freight")
        self.assertRefused(compare.EXCEEDS, _note(taxes=[_vat_row(5.0, -10.0, tax_amount=-10.0), freight],
                                                  grand_total=-710.0))
        self.assertRefused(compare.EXCEEDS, _note(grand_total=-210.5))

    def test_partial_credits_that_round_up_each_time_reach_the_end(self):
        # 3 pieces at 0.10: the original's VAT 0.015 is stored as 0.02, each third's 0.005 as 0.01.
        site = lambda *earlier: _site(*earlier, lines={"L1": {"stock_qty": 3.0, "net_amount": 0.3}},
                                      original=_original(net_total=0.3, grand_total=0.32), taxes=[_tax(amount=0.02)])
        third = lambda name: _earlier(name, qty=-1.0, net=-0.1, vat=-0.01)
        last = _credit(-1.0, -0.1, -0.01)
        self.assertPosts(last, site(third("SYNTH-AE-CN-0"), third("SYNTH-AE-CN-00")))
        self.assertRefused(compare.EXCEEDS, last, site(third("A"), third("B"), third("C")))
        self.assertRefused(compare.EXCEEDS, _credit(-1.0, -0.1, -0.05), site())  # beyond half a fils per figure


    def test_zero_lines_do_not_widen_the_rounding_allowance(self):
        zeros = [_credit_line(0.0, 0.0) for _ in range(40)]
        self.assertPosts(_note(items=[_credit_line(), *zeros]))
        twice = _site(lines={"L2": {}}, taxes=[_tax(amount=20.0)],
                      original=_original(net_total=400.0, grand_total=420.0))
        line_over = _note(items=[_credit_line(-2.0, -200.1), *zeros], net_total=-200.1, grand_total=-210.1)
        self.assertRefused(compare.EXCEEDS, line_over, twice)  # the line, the invoice has room
        vat_over = _note(items=[_credit_line(), *zeros], total_taxes_and_charges=-10.03, grand_total=-210.03,
                         taxes=[_vat_row(5.0, -10.03, tax_amount=-10.03)])
        self.assertRefused(compare.EXCEEDS, vat_over)  # the invoice's VAT, every line within

    def test_a_price_only_credit_an_inclusive_price_and_an_invoice_discount(self):
        price_only = _credit(0.0, -50.0, -2.5)  # no goods back, a lower price
        self.assertPosts(price_only)
        self.assertRefused(compare.EXCEEDS, price_only, _site(_earlier(qty=0.0, net=-160.0, vat=-8.0)))
        inclusive = _credit_line(rate=105.0, included_in_print_rate=1)  # the net amount is read, never qty x rate
        self.assertPosts(_note(items=[inclusive]))
        discounted = lambda: _site(lines={"L1": {"net_amount": 180.0}}, original=_original(net_total=180.0,
                                                                                          grand_total=189.0),
                                   taxes=[_tax(amount=9.0)])  # 200 less 20 of invoice discount, spread to the line
        back = dict(net_total=-180.0, grand_total=-189.0, taxes=[_vat_row(5.0, -9.0, tax_amount=-9.0)])
        self.assertPosts(_note(items=[_credit_line(-2.0, -180.0, amount=-200.0)], **back), discounted())
        self.assertRefused(compare.EXCEEDS, _note(items=[_credit_line(-2.0, -200.0)], **back), discounted())

    def test_a_quantity_still_in_memory_is_read_as_it_will_be_stored(self):
        site = _site(lines={"L1": {"stock_qty": 0.3}})
        self.assertPosts(_note(items=[_credit_line(-0.30000000000000004, -200.0)]), site)  # 3 x 0.1 in floats
        self.assertRefused(compare.EXCEEDS, _note(items=[_credit_line(-0.300000001, -200.0)]), _site(
            lines={"L1": {"stock_qty": 0.3}}))


class TestRound1TheAllowanceDoesNotGrowWithLinesOrNotes(_Signed):
    """Round 1 fix (B2), as changed by fix round 2 (N1): half a unit per figure of the original and
    half once per original line a credit note took from, never per note or note line."""

    def test_a_hundred_lines_on_one_original_line_do_not_widen_it(self):
        lines = [_credit_line(-0.02, -2.01) for _ in range(50)] + [_credit_line(-0.02, -2.0) for _ in range(50)]
        # The reviewer's run: 50 lines of -2.01 and 50 of -2.00 on L1, VAT as on the original.
        self.assertRefused(compare.EXCEEDS, _note(items=lines, net_total=-200.5, grand_total=-210.5))
        fine = [_credit_line(-0.02, -2.0) for _ in range(100)]
        self.assertPosts(_note(items=fine))

    def test_forty_thousand_lines_of_one_fils_do_not_take_back_twice_the_line(self):
        lines = [_credit_line(0.0, -0.01) for _ in range(40000)]
        # The reviewer's run: no quantity, -400.00 in all, VAT as on the original.
        self.assertRefused(compare.EXCEEDS, _note(items=lines, net_total=-400.0, grand_total=-410.0))

    def test_after_a_full_credit_one_more_unit_at_most(self):
        full = _earlier(qty=-2.0, net=-200.0, vat=-10.0)
        fils = lambda name=None: _credit(0.0, -0.01, 0.0, **({"name": name} if name else {}))
        self.assertPosts(fils(), _site(full))  # half a unit of the original line, half of this note's
        once = _earlier("SYNTH-AE-CN-00", qty=0.0, net=-0.01, vat=0.0)
        self.assertRefused(compare.EXCEEDS, fils(), _site(full, once))
        self.assertRefused(compare.EXCEEDS, _credit(0.0, -0.02, 0.0), _site(full))

    def test_each_line_is_held_to_one_unit_when_the_invoice_has_room(self):
        twice = lambda *earlier: _site(*earlier, lines={"L2": {}}, taxes=[_tax(amount=20.0)],
                                       original=_original(net_total=400.0, grand_total=420.0))
        lines = [_credit_line(-0.02, -2.01) for _ in range(50)] + [_credit_line(-0.02, -2.0) for _ in range(50)]
        vat = dict(total_taxes_and_charges=-10.03, taxes=[_vat_row(5.0, -10.03, tax_amount=-10.03)])
        self.assertRefused(compare.EXCEEDS, _note(items=lines, net_total=-200.5, grand_total=-210.53, **vat),
                           twice())  # L1's own limit: 100 lines name it, one half counts
        full = _earlier(qty=-2.0, net=-200.0, vat=-10.0)
        once = _earlier("SYNTH-AE-CN-00", qty=0.0, net=-0.01, vat=0.0)
        self.assertPosts(_credit(0.0, -0.01, 0.0), twice(full))
        # The earlier note earns nothing.
        self.assertRefused(compare.EXCEEDS, _credit(0.0, -0.01, 0.0), twice(full, once))

    def test_an_invoice_total_is_held_by_the_lines_named_not_the_lines_typed(self):
        fine = [_credit_line(-0.02, -2.0) for _ in range(100)]  # 200.00 on L1, a net total typed 0.50 higher
        self.assertRefused(compare.EXCEEDS, _note(items=fine, net_total=-200.5, grand_total=-210.5))

    def test_piece_by_piece_returns_that_round_up_are_refused_at_the_end(self):
        # Six pieces at 10.10: VAT 3.03 on the invoice, 0.505 stored as 0.51 on each return of one piece.
        back = lambda n: _earlier(f"SYNTH-AE-R{n}", qty=-1.0, net=-10.1, vat=-0.51)  # earlier returns of one piece
        site = lambda count: _site(*[back(n) for n in range(count)],
                                   lines={"L1": {"stock_qty": 6.0, "net_amount": 60.6}}, taxes=[_tax(amount=3.03)],
                                   original=_original(net_total=60.6, grand_total=63.63))
        self.assertPosts(_credit(-1.0, -10.1, -0.51), site(4))  # the fifth: 2.55 of 3.03
        self.assertRefused(compare.EXCEEDS, _credit(-1.0, -10.1, -0.51), site(5))  # the sixth: 3.06 of 3.03
        self.assertPosts(_credit(-1.0, -10.1, -0.5), site(5))  # the sixth with 0.50: 3.05, within one unit

    def test_small_tax_rows_do_not_widen_the_vat(self):
        freight = lambda amount: _record(rate=0.0, account_head="Freight - SC", charge_type="Actual", tax_amount=amount,
                                         tax_amount_after_discount_amount=amount, description="Freight")
        rows = [freight(0.01) for _ in range(6)] + [freight(-0.01) for _ in range(4)]  # 0.02 in all
        earlier = _earlier(qty=-1.0, net=-100.0, vat=-5.02)  # stored before the signature
        note = _note(items=[_credit_line(-1.0, -100.0)], net_total=-100.0, total_taxes_and_charges=-4.99,
                     grand_total=-104.99, taxes=[_vat_row(5.0, -5.01, tax_amount=-5.01), *rows])
        self.assertRefused(compare.EXCEEDS, note, _site(earlier))  # VAT 10.03 of 10.00; grand total 210.01

    def test_many_small_tax_rows_do_not_widen_the_grand_total(self):
        freight = lambda amount: _record(rate=0.0, account_head="Freight - SC", charge_type="Actual", tax_amount=amount,
                                         tax_amount_after_discount_amount=amount, description="Freight")
        rows = [freight(-0.01) for _ in range(30)] + [freight(sign * 0.01) for _ in range(35) for sign in (1, -1)]
        self.assertRefused(compare.EXCEEDS, _note(taxes=[_vat_row(5.0, -10.0, tax_amount=-10.0), *rows],
                                                  grand_total=-210.3))
        self.assertPosts(_note(taxes=[_vat_row(5.0, -10.0, tax_amount=-10.0), *rows[30:]]))


class TestRound1TheVatAmountIsNetTimesRate(_Signed):
    """Round 1 fix (B3): each note's VAT is its lines' net amounts times their rates."""

    def test_a_credit_note_with_all_the_vat_on_half_the_goods_or_too_little_vat(self):
        self.assertRefused(compare.VAT_AMOUNT_DIFFERS, _credit(-1.0, -100.0, -10.0))
        self.assertRefused(compare.VAT_AMOUNT_DIFFERS, _credit(-2.0, -200.0, -5.0))
        self.assertPosts(_credit(-1.0, -100.0, -5.0))
        # Fix 2 (N2): half a unit, the one rounding of the VAT row; 200 x 5 % is 10.00 exactly.
        self.assertRefused(compare.VAT_AMOUNT_DIFFERS, _credit(-2.0, -200.0, -10.01))
        self.assertPosts(_credit(-2.0, -200.0, -10.0))

    def test_a_debit_note_with_net_10_and_vat_1000_or_with_no_vat(self):
        raise_by = lambda net, vat: _note(DEBIT, items=[_credit_line(0.0, net)], net_total=net,
                                          total_taxes_and_charges=vat, grand_total=net + vat,
                                          taxes=[_vat_row(5.0, vat, tax_amount=vat)])
        self.assertRefused(compare.VAT_AMOUNT_DIFFERS, raise_by(10.0, 1000.0))
        self.assertRefused(compare.VAT_AMOUNT_DIFFERS, raise_by(10.0, 0.0))
        self.assertPosts(raise_by(10.0, 0.5))

    def test_a_mixed_note_counts_each_lines_own_rate(self):
        site = lambda: _site(lines={"L2": {"item_code": "ITEM-2", "item_tax_rate": ZERO_ON_VAT, "stock_qty": 1.0,
                                           "net_amount": 100.0}},
                             original=_original(net_total=300.0, grand_total=310.0))
        items = [_credit_line(-1.0, -100.0), _credit_line(-1.0, -100.0, "L2", item_code="ITEM-2",
                                                          item_tax_rate=ZERO_ON_VAT)]
        both = lambda vat: dict(net_total=-200.0, total_taxes_and_charges=vat, grand_total=-200.0 + vat,
                                taxes=[_vat_row(5.0, vat, tax_amount=vat)])
        self.assertPosts(_note(items=items, **both(-5.0)), site())
        self.assertRefused(compare.VAT_AMOUNT_DIFFERS, _note(items=items, **both(-10.0)), site())


class TestFix2ALineTheNoteDoesNotNameDoesNotDecide(_Signed):
    """Fix round 2 (N1): quantity on every original line; the amount on the lines the note names, each
    held to its own amount and one unit; the invoice totals count once each line any note took from."""

    def _two(self, *earlier):  # L1: 3 pieces, 20.00 (6.67 each, VAT 0.33); L2: 2 pieces, 200.00
        return _site(*earlier, lines={"L1": {"stock_qty": 3.0, "net_amount": 20.0}, "L2": {}},
                     original=_original(net_total=220.0, grand_total=231.0), taxes=[_tax(amount=11.0)])

    def test_a_correct_note_on_one_line_posts_after_another_line_passed_by_one_unit(self):
        piece = lambda n: _earlier(f"SYNTH-AE-P{n}", qty=-1.0, net=-6.67, vat=-0.33)
        self.assertPosts(_credit(-1.0, -6.67, -0.33), self._two(piece(0), piece(1)))  # L1 reaches 20.01
        self.assertPosts(_credit(-2.0, -200.0, -10.0, link="L2"), self._two(piece(0), piece(1), piece(2)))
        full_and_fils = (_earlier(qty=-3.0, net=-20.0, vat=-1.0), _earlier("SYNTH-AE-F", qty=0.0, net=-0.01, vat=0.0))
        self.assertPosts(_credit(-2.0, -200.0, -10.0, link="L2"), self._two(*full_and_fils))
        self.assertRefused(compare.EXCEEDS, _credit(0.0, -0.01, 0.0), self._two(*full_and_fils))  # L1: 20.02

    def test_the_invoice_totals_count_each_line_any_note_took_from(self):
        lines = {f"L{i}": {"stock_qty": 3.0, "net_amount": 20.0} for i in (1, 2, 3)}
        site = lambda *earlier: _site(*earlier, lines=lines, original=_original(net_total=60.0, grand_total=63.0),
                                      taxes=[_tax(amount=3.0)])
        pieces = [_earlier(f"SYNTH-AE-P{n}", qty=-1.0, net=-6.67, vat=-0.33, link=f"L{1 + n // 3}") for n in range(8)]
        self.assertPosts(_credit(-1.0, -6.67, -0.33, link="L3"), site(*pieces))  # the ninth: each line 20.01
        ninth = _earlier("SYNTH-AE-P8", qty=-1.0, net=-6.67, vat=-0.33, link="L3")
        self.assertRefused(compare.EXCEEDS, _credit(0.0, -0.01, 0.0, link="L3"), site(*pieces, ninth))

    def test_the_invoice_totals_do_not_count_a_line_no_note_took_from(self):
        site = lambda: _site(lines={"L2": {"stock_qty": 1.0, "net_amount": 0.01}},
                             original=_original(net_total=200.01, grand_total=210.01))
        typed = lambda net: _note(items=[_credit_line(-2.0, -200.01)], net_total=net, grand_total=net - 10.0)
        self.assertPosts(typed(-200.02), site())  # half each for L1's and L2's figure, half for L1 taken from
        self.assertRefused(compare.EXCEEDS, typed(-200.03), site())

    def test_an_unnamed_line_already_beyond_does_not_decide_the_amount(self):
        three = lambda *earlier: _site(*earlier, lines={"L2": {}, "L3": {}}, taxes=[_tax(amount=30.0)],
                                       original=_original(net_total=600.0, grand_total=630.0))
        beyond = _earlier(qty=-1.0, net=-250.0, vat=-12.5)  # stored before the signature: 250 of L1's 200
        self.assertPosts(_credit(-2.0, -200.0, -10.0, link="L2"), three(beyond))
        named = _note(items=[_credit_line(-2.0, -200.0, "L2"), _credit_line(0.0, 0.0)])  # L1 named with 0
        self.assertRefused(compare.EXCEEDS, named, three(beyond))

    def test_quantity_is_held_on_every_line_and_with_amount_0(self):
        self.assertRefused(compare.EXCEEDS, _note(items=[_credit_line(), _credit_line(-1.0, 0.0)]))
        nothing = dict(net_total=0.0, total_taxes_and_charges=0.0, grand_total=0.0,
                       taxes=[_vat_row(5.0, 0.0, tax_amount=0.0)])
        self.assertRefused(compare.EXCEEDS, _note(items=[_credit_line(-3.0, 0.0)], **nothing))  # 3 of 2, amount 0
        self.assertPosts(_note(items=[_credit_line(-2.0, 0.0)], **nothing))
        twice = lambda *earlier: _site(*earlier, lines={"L2": {}}, taxes=[_tax(amount=20.0)],
                                       original=_original(net_total=400.0, grand_total=420.0))
        too_many = _earlier(qty=-3.0, net=-100.0, vat=-5.0)  # stored before the signature: 3 of L1's 2 pieces
        self.assertRefused(compare.EXCEEDS, _credit(-1.0, -100.0, -5.0, link="L2"), twice(too_many))
        self.assertPosts(_credit(-1.0, -100.0, -5.0, link="L2"), twice(_earlier(qty=-2.0, net=-100.0, vat=-5.0)))

    def test_vat_roundings_on_one_line_can_still_refuse_another_lines_note(self):
        # The amount limit is per line, the VAT per invoice: L1, 8 pieces at 10.10, each return's 0.505
        # stored as 0.51 (4.08 of VAT for 4.04), then an exact L2 brings 14.08 of the invoice's 14.04 (limit
        # 14.04 and six halves). Documented in ADR-0179 point 7 and question 4; per-note allowance would reopen B2.
        back = lambda n: _earlier(f"SYNTH-AE-R{n}", qty=-1.0, net=-10.1, vat=-0.51)
        site = lambda count: _site(*[back(n) for n in range(count)], lines={"L1": {"stock_qty": 8.0,
                                                                                  "net_amount": 80.8}, "L2": {}},
                                   original=_original(net_total=280.8, grand_total=294.84), taxes=[_tax(amount=14.04)])
        self.assertPosts(_credit(-1.0, -10.1, -0.51), site(7))
        self.assertRefused(compare.EXCEEDS, _credit(-2.0, -200.0, -10.0, link="L2"), site(8))
        self.assertPosts(_credit(-2.0, -200.0, -10.0, link="L2"), site(7))

    def test_seven_pieces_at_14_29_are_refused_at_the_seventh(self):
        # 100.00 for 7 pieces: 14.29 each, 100.03 in all, past the line's one unit (ADR-0179 question 4).
        back = lambda n: _earlier(f"SYNTH-AE-S{n}", qty=-1.0, net=-14.29, vat=-0.71)
        site = lambda count: _site(*[back(n) for n in range(count)], lines={"L1": {"stock_qty": 7.0,
                                                                                  "net_amount": 100.0}},
                                   original=_original(net_total=100.0, grand_total=105.0), taxes=[_tax(amount=5.0)])
        self.assertPosts(_credit(-1.0, -14.29, -0.71), site(5))
        self.assertRefused(compare.EXCEEDS, _credit(-1.0, -14.29, -0.71), site(6))
        self.assertPosts(_credit(-1.0, -14.26, -0.71), site(6))  # the rest: 100.00


class TestFix2TheVatAmountIsHeldToOneRounding(_Signed):
    """Fix round 2 (N2): the engine rounds the VAT row once (``round_row_wise_tax`` off, its default and
    our provisioning's), so a note's VAT is its lines' net times rate within half a unit, however many lines."""

    def test_the_allowance_does_not_grow_with_the_lines(self):
        many = lambda count, **line: {f"L{i}": dict(stock_qty=1.0, net_amount=1.0, **line) for i in range(count)}
        raise_by = lambda count, vat, **line: _note(DEBIT, items=[_credit_line(0.0, 0.01, f"L{i}", **line)
                                                                  for i in range(count)],
                                                    net_total=count / 100, total_taxes_and_charges=vat,
                                                    grand_total=count / 100 + vat,
                                                    taxes=[_vat_row(5.0, vat, tax_amount=vat)])
        zero = lambda: _site(lines=many(1000, item_tax_rate=ZERO_ON_VAT), taxes=[_tax(amount=0.0)],
                             original=_original(net_total=1000.0, grand_total=1000.0))
        self.assertRefused(compare.VAT_AMOUNT_DIFFERS, raise_by(1000, 5.0, item_tax_rate=ZERO_ON_VAT), zero())
        self.assertPosts(raise_by(1000, 0.0, item_tax_rate=ZERO_ON_VAT), zero())
        taxed = lambda: _site(lines=many(200), taxes=[_tax(amount=10.0)],
                              original=_original(net_total=200.0, grand_total=210.0))
        credit = lambda vat: _note(items=[_credit_line(-1.0, -1.0, f"L{i}") for i in range(200)], net_total=-200.0,
                                   total_taxes_and_charges=vat, grand_total=-200.0 + vat,
                                   taxes=[_vat_row(5.0, vat, tax_amount=vat)])
        self.assertRefused(compare.VAT_AMOUNT_DIFFERS, credit(-9.99), taxed())
        self.assertPosts(credit(-10.0), taxed())

    def test_a_tie_may_round_either_way_and_no_further(self):
        site = lambda: _site(lines={"L1": {"stock_qty": 6.0, "net_amount": 60.6}}, taxes=[_tax(amount=3.03)],
                             original=_original(net_total=60.6, grand_total=63.63))
        for vat in (-0.5, -0.51):  # 10.10 x 5 % = 0.505
            self.assertPosts(_credit(-1.0, -10.1, vat), site())
        for vat in (-0.49, -0.52):
            self.assertRefused(compare.VAT_AMOUNT_DIFFERS, _credit(-1.0, -10.1, vat), site())


class TestOpen2DebitNotes(_Signed):
    def test_a_debit_note_may_raise_the_price_without_a_ceiling(self):
        self.assertPosts(_note(DEBIT))
        big = _note(DEBIT, items=[_credit_line(2.0, 200000.0)], net_total=200000.0, total_taxes_and_charges=10000.0,
                    grand_total=210000.0, taxes=[_vat_row(5.0, 10000.0, tax_amount=10000.0)])
        self.assertPosts(big)

    def test_a_debit_note_never_lowers_the_invoice(self):
        self.assertRefused(compare.WRONG_DIRECTION, _note(DEBIT, items=[_credit_line(2.0, -50.0)]))
        self.assertRefused(compare.WRONG_DIRECTION, _note(DEBIT, taxes=[_vat_row(5.0, -10.0, tax_amount=-10.0)]))
        self.assertRefused(compare.WRONG_DIRECTION, _note(DEBIT, grand_total=-5.0))

    def test_a_debit_note_line_has_no_more_quantity_than_its_original_line(self):
        self.assertRefused(compare.EXCEEDS, _note(DEBIT, items=[_credit_line(3.0, 200.0)]))
        self.assertRefused(compare.EXCEEDS, _note(DEBIT, items=[_credit_line(1.5, 100.0), _credit_line(1.5, 100.0)]))

    def test_a_debit_note_carries_the_original_lines_rate_and_currency(self):
        at_0 = _credit_line(2.0, 200.0, item_tax_rate=ZERO_ON_VAT)
        self.assertRefused(compare.VAT_DIFFERS, _note(DEBIT, items=[at_0]))
        self.assertRefused(compare.CURRENCY_DIFFERS, _note(DEBIT, conversion_rate=1.1))

    def test_a_record_that_ticks_both_boxes_is_judged_as_a_credit_note(self):
        both = KINDS[2]
        self.assertPosts(_note(both))
        self.assertRefused(compare.WRONG_DIRECTION, _note(both, items=[_credit_line(2.0, 200.0)], net_total=200.0))


class TestReadsLocksAndFailures(_Signed):
    def test_the_original_is_locked_first_and_only_it_is_waited_for(self):
        engine = _site(_earlier())
        self.assertIsNone(_post(_credit(-1.0, -100.0, -5.0), engine))
        locked = [read[:2] for read in engine.reads if len(read) == 3 and read[2] is True]
        self.assertEqual(locked[0], ("Sales Invoice", ("name",)))  # the original itself, first
        self.assertEqual(engine.waits, [True] + [False] * (len(locked) - 1))  # then nothing waits
        self.assertIn(("Sales Invoice", ("docstatus", "return_against")), locked)  # found by the indexed link
        self.assertFalse([read for read in locked if "customer" in read[1]])  # no other invoice is locked

    def test_two_notes_of_one_customer_at_once(self):
        # Another session posts a note on the same invoice: it holds its own row and waits for ours.
        same = _earlier("SYNTH-AE-CN-2", docstatus=0)
        engine = _site(same)
        engine.other_holds.add("SYNTH-AE-CN-2")
        self.assertRefused(compare.TRY_AGAIN, _credit(-1.0, -100.0, -5.0), engine)
        # On another invoice of the same customer: nothing it holds is read with a lock.
        other = _earlier("SYNTH-AE-CN-3", docstatus=0, return_against="SYNTH-AE-2")
        engine = _site(other)
        engine.other_holds.add("SYNTH-AE-CN-3")
        self.assertPosts(_credit(-1.0, -100.0, -5.0), engine)

    def test_a_note_committed_after_the_snapshot_is_counted(self):
        engine = _site(_earlier(qty=-2.0, net=-200.0, vat=-10.0))
        engine.after_snapshot.add("SYNTH-AE-CN-0")  # a plain read would not see it
        self.assertRefused(compare.EXCEEDS, _credit(-1.0, -100.0, -5.0), engine)
        # Its lines too: the invoice has room, only L1's own limit can refuse.
        engine = _site(_earlier(qty=-2.0, net=-200.0, vat=-10.0), lines={"L2": {}}, taxes=[_tax(amount=20.0)],
                       original=_original(net_total=400.0, grand_total=420.0))
        engine.after_snapshot.add("SYNTH-AE-CN-0")
        self.assertRefused(compare.EXCEEDS, _credit(-1.0, -100.0, -5.0), engine)

    def test_a_lock_not_had_or_a_deadlock_says_try_again_and_any_other_failure_does_not(self):
        for error in (LockNotHadAtOnce, Deadlock):
            with self.subTest(error=error.__name__):
                engine = _site()
                engine.db.get_values = lambda *a, **k: (_ for _ in ()).throw(error("lock"))
                self.assertRefused(compare.TRY_AGAIN, _note(), engine)
        engine = _site()
        engine.db.get_values = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("read failed"))
        words = _post(_note(), engine)
        self.assertIn(_words(facts.NOTE_ORIGINAL_UNUSABLE), words)
        self.assertNotIn(_words(compare.TRY_AGAIN), words)

    def test_the_original_is_judged_again_under_the_lock(self):
        engine = _site()
        real = engine.db.get_values

        def cancelled_meanwhile(doctype, filters, fields, as_dict=False, for_update=False):
            rows = real(doctype, filters, fields, as_dict=as_dict, for_update=for_update)
            return [{**row, "docstatus": 2} for row in rows] if set(filters) == {"name"} else rows
        engine.db.get_values = cancelled_meanwhile
        self.assertRefused(facts.NOTE_ORIGINAL_UNUSABLE, _note(), engine)

    def test_any_failed_read_refuses(self):
        for name in ("get_values", "get_precision"):
            with self.subTest(name=name):
                engine = _site()
                target = engine.db if name == "get_values" else engine
                setattr(target, name, lambda *a, **k: (_ for _ in ()).throw(RuntimeError("read failed")))
                self.assertRefused(facts.NOTE_ORIGINAL_UNUSABLE, _note(), engine)
        self.assertRefused(facts.NOTE_ORIGINAL_UNUSABLE, _note(), _site(precision=None))



class TestNothingChangesWhileUnsigned(unittest.TestCase):
    def test_a_note_that_breaks_every_rule_posts_and_nothing_is_read(self):
        engine = _engine(broken=True)  # the real files: unsigned
        self.assertIsNone(_post(_note(items=[_credit_line(5.0, 900.0, None)]), engine))
        self.assertEqual(engine.reads, [])


class TestTheNewWords(unittest.TestCase):
    def test_both_languages_marked_for_the_native_reader_and_no_engine_name(self):
        self.assertEqual(compare.UNUSABLE, facts.NOTE_ORIGINAL_UNUSABLE)
        self.assertEqual(compare.ORIGINAL_MISSING, facts.NOTE_ORIGINAL_MISSING)
        for code in NEW_CODES:
            arabic, english = DOCUMENT_LABELS[code]
            with self.subTest(code=code):
                self.assertTrue(arabic.strip() and english.strip())
                self.assertIn(code, UNREVIEWED_ARABIC_LABELS)
                for name in ("frappe", "erpnext", "sales invoice item"):
                    self.assertNotIn(name, (arabic + english).lower())


if __name__ == "__main__":
    unittest.main()
