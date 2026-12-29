"""CMP-046, ADR-0179 (Proposed), fix 3 of review 6523855989 on the note comparison.

M1: a credit note gives back, on each account other than VAT that it carries an amount on (a fee,
freight), with every earlier posted credit note on the same invoice, no more than the invoice charged
on that account, and nothing on an account the invoice charged nothing on. A strict reading proposed
to both founders (ADR-0179 point 3). Every case below stays inside the invoice's grand total, so the
old check alone would let it post: each refusal asserts the old words are absent.

M3: the original is judged again under its lock; each part of that guard has its own test, and the
stand-in read takes the arguments the real one gets.

Low 2: the words for a note with no original, or a line with no original line, do not send a person
in a circle. Synthetic data only; the real files stay unsigned.
"""

from __future__ import annotations

from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats import uae_note_compare as compare
from change_engine.print_formats.document_labels import DOCUMENT_LABELS, UNREVIEWED_ARABIC_LABELS
from change_engine.tests.test_cmp_046_notes_compare import _credit, _earlier, _Signed, _site
from change_engine.tests.test_cmp_046_notes_posting import KINDS, _credit_line, _note, _original, _post, _tax, _words
from change_engine.tests.test_cmp_046_uae_tax_invoice import _ENV_PATCH, _record, _vat_row

FREIGHT, FEES = "Freight - SC", "Fees - SC"


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def _charge(amount, account=FREIGHT):
    """A charge row on a note, on an account other than VAT, as the return maker copies it."""
    return _record(rate=0.0, account_head=account, charge_type="Actual", tax_amount=amount,
                   tax_amount_after_discount_amount=amount, description=account)


def _stored(amount, account=FREIGHT, parent="SYNTH-AE-1"):
    return _tax(parent, rate=0.0, amount=amount, account_head=account, charge_type="Actual")


def _returning(qty, net, vat, *charges):
    """A credit note: ``qty`` pieces of L1 back for ``net``, its VAT, and the charge rows given."""
    rows = list(charges)
    return _note(items=[_credit_line(qty, net)], net_total=net, total_taxes_and_charges=vat + sum(
        r.tax_amount for r in rows), grand_total=net + vat + sum(r.tax_amount for r in rows),
                 taxes=[_vat_row(5.0, vat, tax_amount=vat), *rows])


def _with_freight(*earlier, freight=50.0, fees=None):
    """SYNTH-AE-1 with 50.00 of freight (and ``fees`` on another account): grand total 260.00 (+ fees)."""
    taxes = [_tax(), _stored(freight)] + ([_stored(fees, FEES)] if fees else [])
    return _site(*earlier, taxes=taxes, original=_original(grand_total=210.0 + freight + (fees or 0.0)))


def _earlier_with(name, qty, net, vat, *charges):
    """A posted credit note on SYNTH-AE-1 that gave back ``charges`` (account, amount) as well."""
    head, rows, taxes = _earlier(name, qty=qty, net=net, vat=vat)
    head["grand_total"] = net + vat + sum(amount for _, amount in charges)
    return head, rows, taxes + [_stored(amount, account, name) for account, amount in charges]


class TestM1AChargeIsGivenBackNoMoreThanTheInvoiceCharged(_Signed):
    def assertCharge(self, doc, engine, *accounts):
        words = _post(doc, engine) or ""
        self.assertIn(_words(compare.CHARGE_EXCEEDS), words)
        self.assertNotIn(_words(compare.EXCEEDS), words)  # the old check alone lets it post
        for account in accounts:
            self.assertIn(f'"{account}"', words)
        return words

    def test_the_three_cases_of_the_review(self):
        # The invoice has no fee: 1 piece back and a fee of 105.00 given back, 210.00 in all.
        self.assertCharge(_returning(-1.0, -100.0, -5.0, _charge(-105.0, FEES)), _site(), FEES)
        # A price credit of 1.00 and a fee of 208.95.
        price = _note(items=[_credit_line(0.0, -1.0)], net_total=-1.0, total_taxes_and_charges=-209.0,
                      grand_total=-210.0, taxes=[_vat_row(5.0, -0.05, tax_amount=-0.05), _charge(-208.95, FEES)])
        self.assertCharge(price, _site(), FEES)
        # 50.00 of freight on the invoice, 155.00 given back.
        self.assertCharge(_returning(-1.0, -100.0, -5.0, _charge(-155.0)), _with_freight(), FREIGHT)

    def test_the_freight_charged_given_back_in_full_posts(self):
        self.assertPosts(_returning(-2.0, -200.0, -10.0, _charge(-50.0)), _with_freight())
        self.assertPosts(_returning(-1.0, -100.0, -5.0), _with_freight())  # no charge row: nothing to hold

    def test_earlier_credit_notes_are_counted_on_the_account(self):
        part = lambda: _with_freight(_earlier_with("SYNTH-AE-CN-0", 0.0, 0.0, 0.0, (FREIGHT, -20.0)))
        self.assertPosts(_returning(-1.0, -100.0, -5.0, _charge(-30.0)), part())  # the rest of it
        self.assertCharge(_returning(-1.0, -100.0, -5.0, _charge(-31.0)), part(), FREIGHT)
        # After 50.00 given back, the honest return of the second piece still posts.
        full = lambda: _with_freight(_earlier_with("SYNTH-AE-CN-0", -1.0, -100.0, -5.0, (FREIGHT, -50.0)))
        self.assertPosts(_returning(-1.0, -100.0, -5.0), full())

    def test_an_earlier_note_that_added_to_the_charge_does_not_raise_the_limit(self):
        added = lambda: _with_freight(_earlier_with("SYNTH-AE-CN-0", 0.0, 0.0, 0.0, (FREIGHT, 10.0)))
        self.assertPosts(_returning(-1.0, -100.0, -5.0, _charge(-50.0)), added())
        self.assertCharge(_returning(-1.0, -100.0, -5.0, _charge(-55.0)), added(), FREIGHT)

    def test_one_unit_for_rounding_and_no_more(self):
        full = lambda: _with_freight(_earlier_with("SYNTH-AE-CN-0", -1.0, -100.0, -5.0, (FREIGHT, -50.0)))
        self.assertPosts(_returning(-1.0, -100.0, -5.0, _charge(-0.01)), full())
        self.assertCharge(_returning(-1.0, -100.0, -5.0, _charge(-0.02)), full(), FREIGHT)
        self.assertPosts(_returning(-2.0, -200.0, -10.0, _charge(-50.01)), _with_freight())
        self.assertCharge(_returning(-2.0, -200.0, -10.0, _charge(-50.02)), _with_freight(), FREIGHT)

    def test_each_account_is_held_to_its_own_charge_and_only_the_one_over_is_named(self):
        site = lambda: _with_freight(fees=10.0)
        self.assertPosts(_returning(-2.0, -200.0, -10.0, _charge(-50.0), _charge(-10.0, FEES)), site())
        words = self.assertCharge(_returning(-1.0, -100.0, -5.0, _charge(-40.0), _charge(-11.0, FEES)), site(), FEES)
        self.assertNotIn(f'"{FREIGHT}"', words)
        # Freight given back as fees: each account is its own limit, though the sum is the same.
        self.assertCharge(_returning(-1.0, -100.0, -5.0, _charge(-5.0), _charge(-55.0, FEES)), site(), FEES)

    def test_an_account_this_note_does_not_carry_does_not_decide(self):
        # An earlier note (before the signature) gave back 55.00 of the invoice's 50.00 freight.
        over = lambda: _with_freight(_earlier_with("SYNTH-AE-CN-0", 0.0, 0.0, 0.0, (FREIGHT, -55.0)))
        self.assertPosts(_returning(-1.0, -100.0, -5.0), over())
        self.assertPosts(_returning(-1.0, -100.0, -5.0, _charge(0.0)), over())  # 0 gives nothing back
        self.assertCharge(_returning(-1.0, -100.0, -5.0, _charge(-0.01)), over(), FREIGHT)

    def test_a_charge_the_invoice_does_not_carry_is_refused_either_way(self):
        self.assertCharge(_returning(-2.0, -200.0, -10.0, _charge(5.0, FEES)), _site(), FEES)  # a fee added
        self.assertCharge(_returning(-2.0, -200.0, -10.0, _charge(-0.01, FEES)), _site(), FEES)  # no unit here
        self.assertPosts(_returning(-2.0, -200.0, -10.0, _charge(0.0, FEES)), _site())

    def test_a_charge_added_on_an_account_the_invoice_carries_is_left_as_before(self):
        # Not in M1 (ADR-0179 point 3): a credit note that adds to a charge of the invoice posts as before.
        self.assertPosts(_returning(-2.0, -200.0, -10.0, _charge(5.0)), _with_freight())

    def test_more_on_an_account_the_invoice_carries_below_0_gives_money_back(self):
        # The invoice took 10.00 off on that account (a discount row): a note below 0 there pays out more.
        discount = lambda: _with_freight(freight=-10.0)
        self.assertCharge(_returning(-1.0, -100.0, -5.0, _charge(-95.0)), discount(), FREIGHT)
        self.assertCharge(_returning(-1.0, -100.0, -5.0, _charge(-0.01)), discount(), FREIGHT)
        self.assertPosts(_returning(-2.0, -200.0, -10.0, _charge(10.0)), discount())  # the discount taken back
        self.assertCharge(_returning(-2.0, -200.0, -10.0, _charge(10.02)), discount(), FREIGHT)

    def test_a_debit_note_is_not_held_on_its_charges(self):
        debit = _note(KINDS[1], taxes=[_vat_row(5.0, 10.0, tax_amount=10.0), _charge(20.0, FEES)], grand_total=230.0)
        self.assertPosts(debit, _site())

    def test_the_account_is_named_as_plain_text(self):
        # The engine shows a refusal as HTML: the name is the note's own row's, quoted and escaped.
        odd = "Fee <b>R&D</b> - SC"
        doc = _returning(-1.0, -100.0, -5.0, _charge(-5.0, odd))
        self.assertEqual(compare._account_names(_site(), doc, doc.taxes, [odd]), ['"Fee R&amp;D - SC"'])


class TestM3TheOriginalIsJudgedAgainUnderTheLock(_Signed):
    """Each part of the guard alone: the stored original is good, so ADR-0178 lets the note through,
    and only the locked read of the original (``wait=True``) says otherwise."""

    def _changed_under_the_lock(self, **changes):
        engine = _site()
        real = engine.db.get_values

        def get_values(doctype, filters, fields, **kw):  # the real read's wait and order_by too
            rows = real(doctype, filters, fields, **kw)
            locked = doctype == "Sales Invoice" and set(filters) == {"name"} and kw.get("for_update")
            return [{**row, **changes} for row in rows] if locked else rows
        engine.db.get_values = get_values
        return engine

    def test_unchanged_it_posts(self):
        self.assertPosts(_note(), self._changed_under_the_lock())

    def test_each_part_refuses_alone_and_nothing_is_read_after_it(self):
        cases = {"cancelled": {"docstatus": 2}, "a draft": {"docstatus": 0}, "a credit note": {"is_return": 1},
                 "a debit note": {"is_debit_note": 1}, "another company": {"company": "Other Co"},
                 "another customer": {"customer": "CUST-OTHER"}}
        for name, changes in cases.items():
            with self.subTest(name=name):
                engine = self._changed_under_the_lock(**changes)
                self.assertRefused(facts.NOTE_ORIGINAL_UNUSABLE, _note(), engine)
                self.assertEqual(engine.reads[-1], ("Sales Invoice", ("name",), True))  # the guard, not a later read
                self.assertEqual(engine.waits, [True])


class TestLow2TheWordsLeadSomewhere(_Signed):
    def test_a_debit_note_is_sent_to_the_accountant_not_back_to_the_invoice(self):
        for code in (facts.NOTE_ORIGINAL_MISSING, compare.LINE_UNMATCHED):
            english = _words(code)
            with self.subTest(code=code):
                self.assertIn("debit note", english)
                self.assertIn("accountant", english)
                self.assertNotIn("choose the original invoice on a debit note", english)
                self.assertNotIn("Create the note from the original invoice", english)
                self.assertIn(code, UNREVIEWED_ARABIC_LABELS)
        unmatched = _note(KINDS[1], items=[_credit_line(2.0, 200.0, None)])
        self.assertIn(_words(compare.LINE_UNMATCHED), _post(unmatched, _site()) or "")


class TestTheNewWords(_Signed):
    def test_both_languages_marked_for_the_native_reader_and_no_engine_name(self):
        arabic, english = DOCUMENT_LABELS[compare.CHARGE_EXCEEDS]
        self.assertTrue(arabic.strip() and english.strip())
        self.assertIn(compare.CHARGE_EXCEEDS, UNREVIEWED_ARABIC_LABELS)
        for name in ("frappe", "erpnext", "sales taxes and charges"):
            self.assertNotIn(name, (arabic + english).lower())


if __name__ == "__main__":
    import unittest

    unittest.main()
