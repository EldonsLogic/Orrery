"""CMP-046 notes slice: a UAE credit or debit note gets the invoice's VAT account, VAT row and rate
checks at posting once the rate pin says signed, read on its original invoice's date of supply.

Which date counts for a note is an UNVERIFIED tax reading for the accountant and the lawyer (the
ADR on notes at posting). While the files are unsigned nothing changes, and other countries are
untouched. The facts of a note (Art. 60) and its print stay refused as before. Synthetic data only;
the signed files are test-only copies, the real files stay unsigned drafts.
"""

from __future__ import annotations

import copy
import random
import unittest
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from change_engine.print_formats import uae_invoice_facts as facts
from change_engine.print_formats import uae_note_compare as compare
from change_engine.print_formats import uae_vat_account as account
from change_engine.print_formats.document_labels import DOCUMENT_LABELS, UNREVIEWED_ARABIC_LABELS
from change_engine.print_formats.uae_vat_rates import UNAVAILABLE
from change_engine.tests import test_cmp_046_vat_rate_print as print_tests
from change_engine.tests.test_cmp_046_draft_warning import NEW_VAT, _two_numbers_site
from change_engine.tests.test_cmp_046_uae_tax_invoice import _ENV_PATCH, VAT_ACCOUNT, _item, _record, _vat_row
from change_engine.tests.test_cmp_046_vat_rate_file import (
    period,
    signed_account_copy,
    trust_account,
    use_signed_vat_copy,
)

SUPPLY = facts.SUPPLY_DATE_FIELD
NOTE_CODES = (facts.NOTE_ORIGINAL_MISSING, facts.NOTE_ORIGINAL_UNUSABLE, facts.NOTE_ORIGINAL_NO_SUPPLY_DATE,
              facts.NOTE_ORIGINALS_DISAGREE)
KINDS = ({"is_return": 1}, {"is_debit_note": 1}, {"is_return": 1, "is_debit_note": 1})  # the last ticks both


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def _original(name="SYNTH-AE-1", **changes):
    return {"name": name, "docstatus": 1, "company": "Synthetic Co", "customer": "CUST", "is_return": 0,
            "is_debit_note": 0, SUPPLY: "2026-12-08", "return_against": None, "currency": "AED",
            "conversion_rate": 1.0, "net_total": 200.0, "grand_total": 210.0, **changes}


def _line(name="L1", parent="SYNTH-AE-1", **changes):
    """A stored invoice line (``Sales Invoice Item``); a note's line names one in ``sales_invoice_item``."""
    return {"name": name, "parent": parent, "parenttype": "Sales Invoice", "item_code": "ITEM-1",
            "item_tax_rate": None, "stock_qty": 2.0, "net_amount": 200.0, "sales_invoice_item": None, **changes}


def _tax(parent="SYNTH-AE-1", rate=5.0, amount=10.0, **changes):
    """A stored VAT row (``Sales Taxes and Charges``) on the synthetic VAT account."""
    return {"parent": parent, "parenttype": "Sales Invoice", "account_head": VAT_ACCOUNT,
            "charge_type": "On Net Total", "rate": rate, "tax_amount": amount,
            "tax_amount_after_discount_amount": amount, **changes}


def _matches(row, filters):
    return all(row.get(key) in want[1] if isinstance(want, list) and want[:1] == ["in"] else row.get(key) == want
               for key, want in filters.items())


class LockNotHadAtOnce(Exception):
    """As the engine's ``QueryTimeoutError``: MariaDB error 1205, also given at once for ``NOWAIT``."""


class Deadlock(Exception):
    """As the engine's ``QueryDeadlockError``."""


# The column a read is looked up by: an index, which a locking read scans, locking every row it meets
# (drafts too) before the other filters drop it.
_INDEXED = ("name", "return_against", "customer", "parent")


def _scanned(row, filters):
    key = next((key for key in _INDEXED if key in filters), None)
    return key is None or _matches(row, {key: filters[key]})


def _books(engine, invoices=(), lines=None, country="United Arab Emirates", broken=False, taxes=None, precision=2):
    """``engine`` with stored invoices, their lines and tax rows; ``broken``: every such read fails.
    Each original has one line, ``L1`` for SYNTH-AE-1 and ``L-<name>`` otherwise, and one 5 % VAT row;
    ``lines`` (name -> line, filled from ``_line``) adds lines or replaces them, ``taxes`` all tax rows.
    ``engine.reads`` lists every record read: ``get_value`` as (doctype, name),
    ``get_values`` as (doctype, filters, for_update), ``get_precision`` as ("precision", field);
    ``engine.waits`` the ``wait`` of each locking read, in order.
    Two sessions: ``engine.other_holds`` names the invoices (and so their lines and tax rows) another
    session holds locked, as a note being posted holds its own row from the engine's
    ``check_if_latest``. A locking read whose scan meets one fails at once with ``wait=False``
    (``LockNotHadAtOnce``), and with ``wait=True`` ends in ``Deadlock``: the other session waits for
    this one's lock on the original. ``engine.after_snapshot`` names invoices committed after this
    transaction's snapshot: a plain read does not see them or their rows, a locking read does."""
    invoices = list(invoices)
    held = {row["name"]: row for row in invoices}
    known = {("L1" if row["name"] == "SYNTH-AE-1" else f"L-{row['name']}"): {"parent": row["name"]}
             for row in invoices if not (row.get("is_return") or row.get("is_debit_note"))}
    stored_lines = {name: _line(name, **row) for name, row in {**known, **(lines or {})}.items()}
    stored_taxes = list(taxes) if taxes is not None else [
        _tax(row["name"]) for row in invoices if not (row.get("is_return") or row.get("is_debit_note"))]
    engine.reads, engine.waits, engine.other_holds, engine.after_snapshot = [], [], set(), set()
    engine.QueryTimeoutError, engine.QueryDeadlockError = LockNotHadAtOnce, Deadlock
    tables = {"Sales Invoice": lambda: list(held.values()), "Sales Invoice Item": lambda: list(stored_lines.values()),
              "Sales Taxes and Charges": lambda: stored_taxes}

    def get_value(doctype, name, field, as_dict=False, for_update=False):
        engine.reads.append((doctype, name))
        if doctype not in tables:
            return country
        if broken:
            raise RuntimeError("read failed")
        row = held.get(name) if doctype == "Sales Invoice" else stored_lines.get(name)
        return dict(row) if row else None

    def get_values(doctype, filters, fields, as_dict=False, for_update=False, wait=True, order_by=None):
        engine.reads.append((doctype, tuple(sorted(filters)), for_update))
        if for_update:
            engine.waits.append(wait)
        if broken or doctype not in tables:
            raise RuntimeError("read failed")
        owner = (lambda row: row.get("name")) if doctype == "Sales Invoice" else (lambda row: row.get("parent"))
        rows = [row for row in tables[doctype]() if _scanned(row, filters)]
        if for_update and any(owner(row) in engine.other_holds for row in rows):
            raise (Deadlock if wait else LockNotHadAtOnce)("a row another session holds")
        if not for_update:
            rows = [row for row in rows if owner(row) not in engine.after_snapshot]
        return [{field: row.get(field) for field in fields} for row in rows if _matches(row, filters)]

    def get_precision(doctype, field, currency=None):
        engine.reads.append(("precision", field))
        return precision
    engine.db.get_value, engine.db.get_values, engine.get_precision = get_value, get_values, get_precision
    engine.held, engine.lines, engine.taxes = held, stored_lines, stored_taxes
    return engine


def _engine(*invoices, **kw):
    return _books(print_tests._Engine(), invoices or (_original(),), **kw)


def _credit_line(qty=-2.0, net=-200.0, link="L1", **changes):
    return _item(qty=qty, stock_qty=qty, net_amount=net, sales_invoice_item=link, **changes)


def _note(kind=None, rate=5.0, **changes):
    """A credit note against SYNTH-AE-1 that takes back all of its one line (``L1``): amounts
    negative, no date of supply of its own, in the original's currency and exchange rate. A debit
    note (``is_debit_note`` alone) adds as much again: the same amounts, positive."""
    kind = kind or KINDS[0]
    sign = 1 if kind.get("is_debit_note") and not kind.get("is_return") else -1
    fields = {"name": "SYNTH-AE-CN-1", "return_against": "SYNTH-AE-1", SUPPLY: None, "posting_date": "2026-12-20",
              "net_total": sign * 200.0, "total_taxes_and_charges": sign * 10.0, "grand_total": sign * 210.0,
              "conversion_rate": 1.0, "items": [_credit_line(sign * 2.0, sign * 200.0)],
              "taxes": [_vat_row(rate, sign * 2 * rate, tax_amount=sign * 2 * rate)], **kind, **changes}
    return print_tests.TestPostingComparesTheRateOnceTheFileIsReviewed._invoice(None, **fields)


def _post(doc, engine=None):
    """None when it posts, else the refusal's words."""
    try:
        facts.check_before_posting(doc, frappe_module=engine or _engine())
    except ValueError as exc:
        return str(exc)
    return None


def _words(code):
    return DOCUMENT_LABELS[code][1]


class TestNothingChangesWhileUnsignedOrAbroad(unittest.TestCase):
    def test_unsigned_files_post_every_note_and_read_no_invoice(self):
        for kind in KINDS:
            for doc in (_note(kind, 15.0), _note(kind, 15.0, return_against=None)):
                with self.subTest(kind=kind, against=doc.return_against):
                    engine = _engine(broken=True)
                    self.assertIsNone(_post(doc, engine))
                    self.assertEqual(engine.reads, [])

    def test_other_countries_post_every_note_with_signed_files(self):
        use_signed_vat_copy(self)
        for kind in KINDS:
            engine = _engine(broken=True, country="Saudi Arabia")
            with self.subTest(kind=kind):
                self.assertIsNone(_post(_note(kind, 15.0, return_against=None), engine))
                self.assertEqual(engine.reads, [("Company", "Synthetic Co")])  # its country; no invoice


class TestASignedNoteGetsTheInvoiceChecks(unittest.TestCase):
    def setUp(self):
        use_signed_vat_copy(self)

    def test_the_standard_rate_posts_and_a_wrong_rate_is_refused(self):
        for kind in KINDS:  # a return, a debit note, and a note that ticks both boxes
            with self.subTest(kind=kind):
                self.assertIsNone(_post(_note(kind)))
                self.assertIn(_words("uae_vat_rate_not_standard"), _post(_note(kind, 15.0)) or "")

    def test_the_cases_of_a_note(self):
        fee = _record(rate=0.0, account_head="Freight - SC", charge_type="Actual", tax_amount=-20.0,
                      tax_amount_after_discount_amount=-20.0, description="Freight")
        cases = {  # name: (note, posts at 5 %)
            "partial return": _note(items=[_credit_line(-1.0, -100.0)], net_total=-100.0,
                                    total_taxes_and_charges=-5.0, grand_total=-105.0,
                                    taxes=[_vat_row(5.0, -5.0, tax_amount=-5.0)]),
            "negative amounts": _note(grand_total=-210.0),
            "fee row beside the VAT": _note(taxes=[_vat_row(5.0, -10.0), fee], grand_total=-230.0),
            # A rounded total is refused now, as on an invoice (review 6529776478): test_cmp_046_notes_totals.
            "no rounding": _note(rounding_adjustment=0.0, rounded_total=-210.0, taxes=[_vat_row(5.0, -10.0)]),
        }
        # The original charged 20 of freight, so the note may give it back (ADR-0179 point 3, fix 3, M1);
        # its grand total is its rows (review 6529776478, N-A).
        freight = lambda: _engine(_original(grand_total=230.0), taxes=[
            _tax(), _tax(account_head="Freight - SC", charge_type="Actual", rate=0.0, amount=20.0)])
        for name, doc in cases.items():
            with self.subTest(name=name):
                self.assertIsNone(_post(doc, freight()))
                doc.taxes[0].rate = 15.0
                self.assertIn(_words("uae_vat_rate_not_standard"), _post(doc, freight()) or "")

    def test_another_currency_or_exchange_rate_than_the_original_is_refused(self):
        # Turned (ADR-0179): a note in another currency than its original posted here before.
        for changes in ({"currency": "USD", "conversion_rate": 3.6725}, {"conversion_rate": 1.1}):
            with self.subTest(changes=changes):
                self.assertIn(_words(compare.CURRENCY_DIFFERS), _post(_note(**changes)) or "")

    def test_a_tax_amount_typed_on_a_tax_account_is_refused_and_named(self):
        typed = _record(rate=0.0, account_head="VAT 5% - SC", charge_type="Actual", tax_amount=-30.0,
                        tax_amount_after_discount_amount=-30.0, description="City fee")
        words = _post(_note(taxes=[_vat_row(5.0, -10.0), typed])) or ""
        self.assertIn(_words(account.TYPED_BESIDE_VAT), words)
        self.assertIn('"City fee"', words)

    def test_the_facts_of_a_note_are_not_asked(self):
        blank = dict.fromkeys(facts.ANSWER_FIELDS, "")
        self.assertIsNone(_post(_note(tax_id="", **blank)))

    def test_nothing_is_written_to_the_note(self):
        doc = _note(**{SUPPLY: "2027-02-01"})
        _post(doc)
        self.assertEqual(getattr(doc, SUPPLY), "2027-02-01")


class TestTheOriginalInvoicesDateOfSupplyCounts(unittest.TestCase):
    def test_the_rate_on_the_originals_date_counts_not_the_notes(self):
        use_signed_vat_copy(self, [period(end="2026-12-31"), period(rate="0.1", start="2027-01-01")])
        late = {"posting_date": "2027-01-05", SUPPLY: "2027-01-05"}  # a date typed on the note is not read
        self.assertIsNone(_post(_note(**late)))
        self.assertIn(_words("uae_vat_rate_not_standard"), _post(_note(rate=10.0, **late)) or "")

    def test_the_account_in_force_on_the_originals_date_counts(self):
        use_signed_vat_copy(self)
        _, engine = _two_numbers_site()
        _books(engine, [_original()])
        trust_account(self, signed_account_copy(print_tests.rates.search_roots()[0], entries=[
            {"account_number": "2210", "valid_from": "2018-01-01"},
            {"account_number": "2211", "valid_from": "2026-12-09"}]))
        on_new = _note(taxes=[_record(rate=5.0, account_head=NEW_VAT, charge_type="On Net Total",
                                      tax_amount_after_discount_amount=-10.0)], **{SUPPLY: "2026-12-10"})
        self.assertIsNone(_post(_note(), engine))  # 2210, in force on 2026-12-08
        words = _post(on_new, engine) or ""  # the message names the original's account, not the note's
        self.assertIn(_words(account.ROW_MISSING), words)
        self.assertIn(_words("uae_vat_account_number") + " 2210", words)


class TestANoteWithoutAUsableOriginalIsRefused(unittest.TestCase):
    def setUp(self):
        use_signed_vat_copy(self)

    def test_each_reason(self):
        other = _original("SYNTH-AE-2", **{SUPPLY: "2026-12-01"})
        same = _original("SYNTH-AE-3", **{SUPPLY: date(2026, 12, 8)})  # the database gives a date
        line = lambda ref: _credit_line(-1.0, -100.0, ref)
        lines = {"L2": {"parent": "SYNTH-AE-2", "parenttype": "Sales Invoice"},
                 "L3": {"parent": "SYNTH-AE-3", "parenttype": "Sales Invoice"},
                 "LP": {"parent": "SYNTH-AE-1", "parenttype": "POS Invoice"}}
        cases = [  # (name, invoices on the books, note changes, code)
            ("names none", [_original()], {"return_against": None, "items": [_item()]}, facts.NOTE_ORIGINAL_MISSING),
            ("not found", [], {}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("draft", [_original(docstatus=0)], {}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("cancelled", [_original(docstatus=2)], {}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("another company", [_original(company="Other Co")], {}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("another customer", [_original(customer="CUST-2")], {}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("itself a note", [_original(is_return=1)], {}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("no date of supply", [_original(**{SUPPLY: None})], {}, facts.NOTE_ORIGINAL_NO_SUPPLY_DATE),
            ("date not a date", [_original(**{SUPPLY: "08/12/2026"})], {}, facts.NOTE_ORIGINAL_NO_SUPPLY_DATE),
            ("two dates", [_original(), other], {"items": [_item(), line("L2")]}, facts.NOTE_ORIGINALS_DISAGREE),
            ("line of another kind", [_original()], {"items": [line("LP")]}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("line not found", [_original()], {"items": [line("L9")]}, facts.NOTE_ORIGINAL_UNUSABLE),
            ("no header, a line unlinked", [same], {"return_against": None, "items": [line("L3"), _item()]},
             facts.NOTE_ORIGINAL_MISSING),
        ]
        for name, invoices, changes, code in cases:
            with self.subTest(name=name):
                words = _post(_note(**changes), _books(print_tests._Engine(), invoices, lines))
                self.assertIn(_words(code), words or "")
        # Turned (ADR-0179, one note for one invoice): two invoices with the same date now refuse.
        several = _note(items=[_credit_line(-1.0, -100.0), line("L3")])
        self.assertIn(_words(compare.ORIGINALS_SEVERAL),
                      _post(several, _books(print_tests._Engine(), [_original(), same], lines)) or "")
        # Turned again (round 1 fix of ADR-0179): a credit note names its invoice itself, even with every
        # line linked, so that later notes find it by that indexed field; a debit note need not.
        self.assertIn(_words(compare.ORIGINAL_MISSING),
                      _post(_note(return_against=None, items=[line("L3")]),  # every line linked
                            _books(print_tests._Engine(), [same], lines)) or "")
        debit = _note(KINDS[1], return_against=None, items=[_credit_line(1.0, 100.0, "L3")], net_total=100.0,
                      total_taxes_and_charges=5.0, grand_total=105.0, taxes=[_vat_row(5.0, 5.0, tax_amount=5.0)])
        self.assertIsNone(_post(debit, _books(print_tests._Engine(), [same], lines)))
        self.assertIn(_words(facts.NOTE_ORIGINAL_UNUSABLE), _post(_note(), _engine(broken=True)) or "")

    def test_every_original_is_judged_not_only_one(self):
        lines = {"L2": {"parent": "SYNTH-AE-2", "parenttype": "Sales Invoice"}}
        two = {"items": [_credit_line(-1.0, -100.0), _credit_line(-1.0, -100.0, "L2")]}
        for name, second in (("another company", {"company": "Other Co"}), ("another customer", {"customer": "CUST-2"}),
                             ("a debit note", {"is_debit_note": 1}), ("same date, usable", {})):
            with self.subTest(name=name):  # the same date as SYNTH-AE-1, so only the second's flaw refuses
                words = _post(_note(**two), _books(print_tests._Engine(), [_original(), _original("SYNTH-AE-2",
                                                                                                    **second)], lines))
                # Turned (ADR-0179): two usable invoices with the same date are refused too, as one note
                # corrects one invoice.
                code = facts.NOTE_ORIGINAL_UNUSABLE if second else compare.ORIGINALS_SEVERAL
                self.assertIn(_words(code), words or "")

    def test_the_new_words_are_in_both_languages_and_name_no_engine(self):
        for code in NOTE_CODES:
            arabic, english = DOCUMENT_LABELS[code]
            with self.subTest(code=code):
                self.assertTrue(arabic.strip() and english.strip())
                self.assertIn(code, UNREVIEWED_ARABIC_LABELS)
                for name in ("frappe", "erpnext"):
                    self.assertNotIn(name, (arabic + english).lower())


class TestEveryInvoiceCodeReachesANote(unittest.TestCase):
    def setUp(self):
        self.path = use_signed_vat_copy(self)

    def test_a_note_as_a_dict_is_judged_on_its_originals_date(self):
        for rate, posts in ((5.0, True), (15.0, False)):
            with self.subTest(rate=rate):
                words = _post(dict(vars(_note(rate=rate))))  # no date of supply of its own
                self.assertEqual(words is None, posts)

    def test_untyped_other_tax_and_an_unusable_rate_file(self):
        fee = {"rate": 0.0, "charge_type": "Actual", "tax_amount": -30.0, "tax_amount_after_discount_amount": -30.0}
        cases = {account.UNTYPED: _record(account_head="Unknown - SC", description="Fee", **fee),
                 account.OTHER_TAX: _record(account_head="VAT 5% - SC", charge_type="On Net Total", rate=7.0,
                                            tax_amount=-14.0, tax_amount_after_discount_amount=-14.0)}
        for code, row in cases.items():  # beside a right VAT row, so this code is the only one
            with self.subTest(code=code):
                self.assertIn(_words(code), _post(_note(taxes=[_vat_row(5.0, -10.0, tax_amount=-10.0), row])) or "")
        self.path.unlink()  # signed pin, rate file gone
        self.assertIn(_words(UNAVAILABLE), _post(_note()) or "")


_CENT, _HALF = Decimal("0.01"), Decimal("0.005")


def _r2(value):
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)  # half away from 0: "Commercial Rounding", as provisioned


class _Walk:
    """A generated invoice SYNTH-AE-1 (2 to 4 lines at 5 % or 0 %, each a number of pieces whose
    rounded piece price adds up to its amount or one unit more) and the credit notes posted on it."""

    def __init__(self, rng, count=(2, 4), rates=(Decimal("0.05"), Decimal(0))):
        self.lines = {}  # link -> (pieces, net amount, VAT rate, rounded piece price)
        for i in range(1, rng.randint(*count) + 1):
            pieces, price = rng.randint(2, 7), Decimal(rng.randint(100, 30000)) / 100
            net = pieces * price - rng.choice((0, _CENT))
            assert _r2(net / pieces) == price
            self.lines[f"L{i}"] = (pieces, net, rng.choice(rates), price)
        self.net = sum(line[1] for line in self.lines.values())
        self.vat = self.vat_of([(link, 0, line[1]) for link, line in self.lines.items()])
        self.notes = []  # (name, [(link, quantity, net amount)], VAT), as posted

    def vat_of(self, rows):  # the engine's VAT row: each line's net times its rate, rounded once
        return _r2(sum((net * self.lines[link][2] for link, _, net in rows), Decimal(0)))

    def _rate(self, link):
        return None if self.lines[link][2] else '{"%s": 0}' % VAT_ACCOUNT

    def taken(self, link, rows=()):
        mine = [row for _, note, _ in self.notes for row in note] + list(rows)
        return (-sum((q for name, q, _ in mine if name == link), Decimal(0)),
                -sum((n for name, _, n in mine if name == link), Decimal(0)))

    def within_documented_bound(self, rows, vat):
        """ADR-0179 point 7, by arithmetic on the data: each line within its amount and one unit; each
        invoice total within half a unit per line, half per line a credit note took from, and the VAT
        rows (VAT) or tax accounts (grand total) of the original and this note."""
        if any(self.taken(link, rows)[1] > line[1] + _CENT for link, line in self.lines.items()):
            return False
        figures = len(self.lines) + sum(1 for link in self.lines if self.taken(link, rows)[1] > 0)
        rows_ = (self.vat != 0) + (vat != 0)
        net = sum(self.taken(link, rows)[1] for link in self.lines)
        vats = -sum((v for *_, v in self.notes), vat)
        return (net <= self.net + _HALF * figures and vats <= self.vat + _HALF * (figures + rows_)
                and net + vats <= self.net + self.vat + _HALF * (figures + rows_))

    def note(self, name, rows, vat):
        net = sum((n for _, _, n in rows), Decimal(0))
        return _note(name=name, items=[_credit_line(float(q), float(n), link, item_tax_rate=self._rate(link))
                                       for link, q, n in rows],
                     net_total=float(net), total_taxes_and_charges=float(vat), grand_total=float(net + vat),
                     taxes=[_vat_row(5.0, float(vat), tax_amount=float(vat))])

    def site(self):
        invoices = [_original(net_total=float(self.net), grand_total=float(self.net + self.vat))]
        lines = {link: {"stock_qty": float(pieces), "net_amount": float(net), "item_tax_rate": self._rate(link)}
                 for link, (pieces, net, _, _) in self.lines.items()}
        taxes = [_tax(amount=float(self.vat))]
        for name, rows, vat in self.notes:
            net = sum((n for _, _, n in rows), Decimal(0))
            invoices.append(_original(name, is_return=1, return_against="SYNTH-AE-1", net_total=float(net),
                                      grand_total=float(net + vat), **{SUPPLY: None}))
            lines.update({f"{name}-{j}": {"parent": name, "stock_qty": float(q), "net_amount": float(n),
                                          "sales_invoice_item": link, "item_tax_rate": self._rate(link)}
                          for j, (link, q, n) in enumerate(rows)})
            taxes.append(_tax(name, amount=float(vat)))
        return _books(print_tests._Engine(), invoices, lines, taxes=taxes)


class TestFix2GeneratedReturns(unittest.TestCase):
    """Fix round 2 (N1, N2), fixed seeds: correct returns piece by piece over several lines post, and
    greedy notes never take a line past its amount and one unit."""

    def setUp(self):
        use_signed_vat_copy(self)

    def test_piece_by_piece_returns_in_random_order_all_post(self):
        rng, kept, at_one_unit = random.Random(1126), 0, 0
        for case in range(40):
            walk = _Walk(rng)
            pieces = [link for link, line in walk.lines.items() for _ in range(line[0])]
            rng.shuffle(pieces)
            notes = []  # one or two pieces a note, of one line (named twice) or of two
            while pieces:
                size = rng.randint(1, 2)
                notes.append([(link, Decimal(-1), -walk.lines[link][3]) for link in pieces[:size]])
                pieces = pieces[size:]
            plan, fits = copy.copy(walk), True  # the same invoice, its own list of notes
            plan.notes = []
            for n, rows in enumerate(notes):  # beyond the documented bound: left out (question 4)
                fits = fits and plan.within_documented_bound(rows, plan.vat_of(rows))
                plan.notes.append((f"SYNTH-AE-W{n}", rows, plan.vat_of(rows)))
            if not fits:
                continue
            kept += 1
            ends = [pieces_ * price - net for pieces_, net, _, price in walk.lines.values()]
            at_one_unit += ends.count(_CENT) >= 2
            for n, rows in enumerate(notes):
                with self.subTest(case=case, note=n):
                    vat = walk.vat_of(rows)
                    self.assertIsNone(_post(walk.note(f"SYNTH-AE-W{n}", rows, vat), walk.site()))
                    walk.notes.append((f"SYNTH-AE-W{n}", rows, vat))
            for link, (pieces_, net, _, _) in walk.lines.items():
                self.assertEqual(walk.taken(link)[0], pieces_)
                self.assertLessEqual(walk.taken(link)[1], net + _CENT)
        self.assertGreaterEqual(kept, 35)
        self.assertGreaterEqual(at_one_unit, 10)  # not vacuous: two or more lines end one unit above

    def test_greedy_notes_never_pass_a_line_by_more_than_one_unit(self):
        rng, posted, refused = random.Random(4611), 0, 0
        for case in range(25):
            walk = _Walk(rng)
            for attempt in range(16):
                link = rng.choice(list(walk.lines))
                pieces, net, _, price = walk.lines[link]
                took_q, took_n = walk.taken(link)
                kind = rng.choice(("the rest and more", "one fils", "a piece too many"))
                if kind == "the rest and more":
                    rows = [(link, took_q - pieces, -(max(net - took_n, 0) + _CENT * rng.randint(0, 3)) or -_CENT)]
                elif kind == "one fils":
                    rows = [(link, Decimal(0), -_CENT)]
                else:
                    rows = [(link, took_q - pieces - 1, -price)]
                vat = walk.vat_of(rows) - _CENT * (rng.random() < 0.2)
                name = f"SYNTH-AE-G{attempt}"
                if _post(walk.note(name, rows, vat), walk.site()) is not None:
                    refused += 1
                    continue
                posted += 1
                walk.notes.append((name, rows, vat))
                with self.subTest(case=case, attempt=attempt):
                    for each, (pieces_, net_, _, _) in walk.lines.items():
                        self.assertLessEqual(walk.taken(each)[0], pieces_)
                        self.assertLessEqual(walk.taken(each)[1], net_ + _CENT)
                    self.assertLessEqual(-sum(v for *_, v in walk.notes), walk.vat + _HALF * (2 * len(walk.lines) + 2))
        self.assertGreaterEqual(posted, 100)
        self.assertGreaterEqual(refused, 200)

    def test_many_line_notes_post_with_the_engines_vat_and_no_other(self):
        rng = random.Random(179)
        for case, rates in enumerate([(Decimal("0.05"),), (Decimal(0),), (Decimal("0.05"), Decimal(0))] * 4):
            walk = _Walk(rng, count=(20, 80), rates=rates)
            rows = [(link, -Decimal(pieces), -net) for link, (pieces, net, _, _) in walk.lines.items()]
            vat = walk.vat_of(rows)  # all of the invoice back in one note: the original's own VAT
            with self.subTest(case=case, rates=rates, lines=len(rows)):
                self.assertIsNone(_post(walk.note("SYNTH-AE-M", rows, vat), walk.site()))
                for off in (-_CENT, _CENT):
                    self.assertIn(_words(compare.VAT_AMOUNT_DIFFERS),
                                  _post(walk.note("SYNTH-AE-M", rows, vat + off), walk.site()) or "")

if __name__ == "__main__":
    unittest.main()
