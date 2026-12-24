"""ERP-025 slice 5: the tenant-branded bilingual customer statement of account. Synthetic data.

Coordinator's choice under the partner's overnight delegation (2026-12-24): option A, the statement
prints only what the engine's ledger report gives (opening balance, each entry, closing balance, in
the customer's account currency), no running balance computed by us, and it is refused if the
closing balance disagrees with opening plus entries. Adding up to compare is a check, never a
printed amount. One test class per item the coordinator listed.
"""

from __future__ import annotations

import os
import re
import unittest
from decimal import Decimal
from unittest import mock

from change_engine.print_formats import UNREVIEWED_ARABIC_LABELS, LockedLayoutViolation
from change_engine.print_formats import document_labels
from change_engine.print_formats.customer_statement import (
    MAX_ENTRIES,
    StatementRefused,
    render_customer_statement_html,
    verify_customer_statement_layout,
)
from change_engine.print_formats.document_labels import UnreviewedArabicLabelError
from change_engine.print_formats.document_text import joins_previous

_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})
DR, CR = "debit_in_account_currency", "credit_in_account_currency"
NEW_LABELS = (
    "statement_title", "statement_from", "statement_to", "opening_balance", "period_total",
    "entry_date", "document_type", "document_number", "debit", "credit",
    "no_entries", "stmt_invoice", "stmt_credit_note", "stmt_debit_note", "stmt_payment",
    "stmt_refund", "stmt_adjustment", "closing_totals", "amount_you_owe", "credit_in_your_favour",
    "nothing_owed",
)


def setUpModule():
    _ENV_PATCH.start()


def tearDownModule():
    _ENV_PATCH.stop()


def _entry(date, vtype, subtype, number, dr="0.00", cr="0.00", **extra) -> dict:
    row = {"posting_date": date, "voucher_type": vtype, "voucher_subtype": subtype,
           "voucher_no": number, DR: dr, CR: cr, "account_currency": "SAR",
           "company": "Al Nakhla Trading", "party_type": "Customer", "party": "CUST-0007",
           "account": "1310 - Debtors SAR - ANT", "is_cancelled": 0}
    row.update(extra)
    return row


def _close(dr: str, cr: str, balance: str | None = None) -> dict:
    """The report's closing row and the engine's get_balance_on for the end date.

    Fixture arithmetic stands in for the engine's figure (debit minus credit, account currency);
    the renderer never computes it, it only compares.
    """
    if balance is None:
        balance = str(Decimal(dr) - Decimal(cr))
    return {"closing": {DR: dr, CR: cr}, "ledger_balance_on_to_date": balance}


def _statement() -> dict:
    return {
        "company": "Al Nakhla Trading",
        "party_type": "Customer",
        "party": "CUST-0007",
        "account": "1310 - Debtors SAR - ANT",
        "account_currency": "SAR",
        "from_date": "2026-11-01",
        "to_date": "2026-11-30",
        "seller": {"name": "Al Nakhla Trading", "name_ar": "النخلة للتجارة",
                   "vat_number": "300000000000003"},
        "customer": {"name": "Gulf Office Supplies", "name_ar": "الخليج للوازم المكتبية"},
        "opening": {DR: "1000.00", CR: "0.00"},
        "entries": [
            _entry("2026-11-03", "Sales Invoice", "Sales Invoice", "INV-2026-0101", dr="5750.00"),
            _entry("2026-11-10", "Payment Entry", "Receive", "PAY-2026-0042", cr="4000.00"),
            _entry("2026-11-18", "Sales Invoice", "Credit Note", "CN-2026-0003", cr="575.00"),
            _entry("2026-11-30", "Journal Entry", "Write Off Entry", "ADJ-2026-0009", cr="0.50"),
        ],
        "total": {DR: "5750.00", CR: "4575.50"},
        **_close("6750.00", "4575.50"),
    }


def _code(test: unittest.TestCase, data) -> str:
    with test.assertRaises(StatementRefused) as caught:
        render_customer_statement_html(data)
    return caught.exception.code


def _rows(doc: str) -> list[str]:
    body = doc[doc.index("<tbody>"):doc.index("</tbody>")]
    return re.findall(r"<tr[^>]*>(.*?)</tr>", body, flags=re.S)


def _doc(test: unittest.TestCase, data=None, **kwargs) -> str:
    doc = render_customer_statement_html(data or _statement(), **kwargs)
    test.assertEqual(verify_customer_statement_layout(doc), [])
    return doc


class TestPrintsOnlyTheReportsFigures(unittest.TestCase):
    def test_bilingual_rtl_page_with_opening_entries_total_and_closing(self):
        doc = _doc(self, branding={"primary_color": "#0B5FA5", "accent_color": "#B43200"})
        self.assertEqual(re.findall(r'data-locked-region="([^"]+)"', doc),
                         ["header", "seller", "buyer", "lines", "footer"])
        self.assertIn('<html lang="ar" dir="rtl">', doc)
        self.assertIn('data-document-kind="customer_statement"', doc)
        for text in ("كشف حساب", "Statement of Account", "الرصيد الافتتاحي", "Amount you owe",
                     "Invoice", "Credit Note", "Payment", "Adjustment", "الخليج للوازم المكتبية"):
            self.assertIn(text, doc)
        rows = _rows(doc)
        self.assertEqual(len(rows), 8)  # opening, 4 entries, total, closing, closing balance
        for row, figures in zip(rows, (("1,000.00", "0.00"), ("5,750.00", "0.00"),
                                       ("0.00", "4,000.00"), ("0.00", "575.00"),
                                       ("0.00", "0.50"), ("5,750.00", "4,575.50"),
                                       ("6,750.00", "4,575.50"))):
            amounts = re.findall(r'<td class="num-col"><bdi dir="ltr">([^<]*)</bdi></td>', row)
            self.assertEqual(tuple(amounts[-2:]), figures)
        for value in ("2026-11-01", "2026-11-30", "SAR", "INV-2026-0101", "CN-2026-0003"):
            self.assertIn(f'<bdi dir="ltr">{value}</bdi>', doc)

    def test_no_running_balance_or_computed_figure_is_printed(self):
        doc = _doc(self)
        # Running balances would be 2,750.00 and 2,175.00; 2,174.50 is the engine's own closing
        # figure and prints once, in the closing balance row.
        for computed in ("2,750.00", "2,175.00", "2174.50"):
            self.assertNotIn(computed, doc)
        self.assertEqual(doc.count("2,174.50"), 1)
        self.assertIn("2,174.50", _rows(doc)[-1])
        head = doc[doc.index("<thead>"):doc.index("</thead>")]
        self.assertEqual(head.count("<th>"), 5)  # date, type, number, debit, credit

    def test_three_decimal_currency(self):
        data = _statement()
        data.update(account_currency="KWD", opening={DR: "0.125", CR: "0"},
                    entries=[_entry("2026-11-05", "Sales Invoice", "Sales Invoice", "INV-1",
                                    dr="10.250", account_currency="KWD")],
                    total={DR: "10.250", CR: "0"}, **_close("10.375", "0"))
        self.assertIn('<bdi dir="ltr">10.375</bdi>', _doc(self, data))

    def test_a_three_decimal_figure_off_by_0_001_is_refused(self):
        # 10.371, 10.372 and 10.373 are the same figure at 2 places under every rounding: the
        # check must compare all 3 places of the currency (review c228, Medium 1).
        data = _statement()
        data.update(account_currency="KWD", opening={DR: "0.122", CR: "0"},
                    entries=[_entry("2026-11-05", "Sales Invoice", "Sales Invoice", "INV-1",
                                    dr="10.250", account_currency="KWD")],
                    total={DR: "10.250", CR: "0"}, **_close("10.372", "0"))
        self.assertIn('<bdi dir="ltr">10.372</bdi>', _doc(self, data))
        for figure in ("10.371", "10.373"):
            with self.subTest(figure=figure):
                data["ledger_balance_on_to_date"] = figure
                self.assertEqual(_code(self, data), "statement_closing_balance_disagrees")


class TestOtherCompaniesOrCustomers(unittest.TestCase):
    def test_an_entry_of_another_company_customer_or_party_kind_is_refused(self):
        for key, value in (("company", "Other Co"), ("party", "CUST-0008"),
                           ("party_type", "Supplier"), ("company", None),
                           ("account", "1311 - Debtors USD - ANT"), ("account", None)):
            with self.subTest(key=key, value=value):
                data = _statement()
                data["entries"][1][key] = value
                self.assertEqual(_code(self, data), "statement_foreign_entry")

    def test_a_statement_for_a_non_customer_is_refused(self):
        data = _statement()
        data["party_type"] = "Supplier"
        self.assertEqual(_code(self, data), "statement_party_not_customer")


class TestCancelledEntries(unittest.TestCase):
    def test_only_entries_marked_not_cancelled_print(self):
        for flag in (1, True, False, "0", None, "missing"):
            with self.subTest(flag=flag):
                data = _statement()
                if flag == "missing":
                    data["entries"][0].pop("is_cancelled")
                else:
                    data["entries"][0]["is_cancelled"] = flag
                self.assertEqual(_code(self, data), "statement_cancelled_entry")


class TestEmptyPeriod(unittest.TestCase):
    def _empty(self, closing_dr="1000.00") -> dict:
        data = _statement()
        data.update(entries=[], total={DR: "0", CR: "0"}, **_close(closing_dr, "0"))
        return data

    def test_no_entries_prints_one_muted_row_and_the_balances(self):
        doc = _doc(self, self._empty())
        rows = _rows(doc)
        self.assertEqual(len(rows), 5)  # opening, no entries, total, closing, closing balance
        self.assertIn("No entries in this period", rows[1])
        self.assertIn("muted", rows[1])

    def test_no_entries_with_a_moved_balance_is_refused(self):
        self.assertEqual(_code(self, self._empty("1000.01")), "statement_balance_disagrees")


class TestOneCurrency(unittest.TestCase):
    def test_an_entry_in_another_currency_is_refused(self):
        data = _statement()
        data["entries"][2]["account_currency"] = "USD"
        self.assertEqual(_code(self, data), "statement_mixed_currency")

    def test_an_unknown_currency_and_off_grid_amounts_are_refused(self):
        data = _statement()
        data["account_currency"] = "XYZ"
        for row in data["entries"]:
            row["account_currency"] = "XYZ"
        self.assertEqual(_code(self, data), "statement_currency_unsupported")
        data = _statement()
        data["entries"][0][DR] = "5750.005"
        self.assertEqual(_code(self, data), "statement_amount_invalid")
        data = _statement()
        data["closing"][CR] = "4575.501"
        self.assertEqual(_code(self, data), "statement_amount_invalid")


class TestLongStatements(unittest.TestCase):
    def _long(self, count: int) -> dict:
        data = _statement()
        entries = [_entry(f"2026-11-{1 + i * 29 // max(count - 1, 1):02d}", "Sales Invoice",
                          "Sales Invoice", f"INV-L-{i:05d}", dr="1.00") for i in range(count)]
        total = Decimal(count).quantize(Decimal("0.01"))
        data.update(entries=entries, total={DR: str(total), CR: "0"},
                    **_close(str(total + 1000), "0"))
        return data

    def test_every_line_prints_once_in_order_under_one_repeatable_header(self):
        doc = _doc(self, self._long(500))
        self.assertEqual(doc.count("<thead>"), 1)
        self.assertEqual(doc.count("<tfoot"), 0)  # closing must not repeat on every page
        numbers = re.findall(r"INV-L-\d{5}", doc)
        self.assertEqual(numbers, [f"INV-L-{i:05d}" for i in range(500)])
        self.assertEqual(len(_rows(doc)), 504)

    def test_more_than_the_ceiling_is_refused(self):
        self.assertEqual(_code(self, self._long(MAX_ENTRIES + 1)), "statement_too_long")


class TestDatesAndPeriod(unittest.TestCase):
    def test_an_entry_outside_the_period_is_refused(self):
        for date in ("2026-10-31", "2026-12-01"):
            with self.subTest(date=date):
                data = _statement()
                data["entries"][0]["posting_date"] = date
                self.assertEqual(_code(self, data), "statement_entry_outside_period")

    def test_entries_going_back_in_time_are_refused_not_sorted(self):
        data = _statement()
        data["entries"][0], data["entries"][1] = data["entries"][1], data["entries"][0]
        self.assertEqual(_code(self, data), "statement_entries_out_of_order")

    def test_a_period_that_ends_before_it_starts_or_bad_dates_are_refused(self):
        for changes in ({"from_date": "2026-12-01"}, {"to_date": "30-11-2026"},
                        {"from_date": "2026-02-30"}):
            with self.subTest(changes=changes):
                self.assertEqual(_code(self, {**_statement(), **changes}), "statement_invalid")


class TestCreditBalances(unittest.TestCase):
    def test_a_credit_opening_and_closing_print_in_the_credit_column(self):
        data = _statement()
        data.update(opening={DR: "0.00", CR: "300.00"},
                    entries=[_entry("2026-11-10", "Payment Entry", "Receive", "PAY-9",
                                    cr="200.00")],
                    total={DR: "0.00", CR: "200.00"}, **_close("0.00", "500.00"))
        rows = _rows(_doc(self, data))
        self.assertIn('<bdi dir="ltr">300.00</bdi>', rows[0])
        self.assertIn('<bdi dir="ltr">500.00</bdi>', rows[-2])
        self.assertNotIn("-", "".join(re.findall(r'num-col"><bdi dir="ltr">([^<]*)<', rows[-2])))
        self.assertIn('<bdi dir="ltr">500.00</bdi>', rows[-1])  # unsigned: the label says whose
        self.assertIn("Credit in your favour", rows[-1])


class TestReconciliation(unittest.TestCase):
    def test_a_total_that_disagrees_with_its_entries_is_refused(self):
        for side in (DR, CR):
            with self.subTest(side=side):
                data = _statement()
                data["total"][side] = str(Decimal(data["total"][side]) + Decimal("0.01"))
                self.assertEqual(_code(self, data), "statement_total_disagrees")

    def test_a_closing_that_is_not_opening_plus_total_is_refused(self):
        for side in (DR, CR):
            with self.subTest(side=side):
                data = _statement()
                data["closing"][side] = str(Decimal(data["closing"][side]) - Decimal("0.01"))
                self.assertEqual(_code(self, data), "statement_balance_disagrees")
        # Same net, other columns: the report's closing is opening plus total on each side.
        data = _statement()
        data.update(_close("6751.00", "4576.50"))
        self.assertEqual(_code(self, data), "statement_balance_disagrees")

    def test_negative_empty_float_or_missing_amounts_are_refused(self):
        for row in ({DR: "-1.00", CR: "0"}, {DR: "-0", CR: "0"}, {DR: 1.0, CR: "0"},
                    {DR: "abc", CR: "0"}, {CR: "1.00"}):
            with self.subTest(row=row):
                data = _statement()
                data["entries"][0].update({DR: None, CR: None})
                data["entries"][0].update(row)
                self.assertEqual(_code(self, data), "statement_amount_invalid")
        data = _statement()
        data["opening"] = {DR: "-5", CR: "0"}
        self.assertEqual(_code(self, data), "statement_amount_invalid")

    def test_both_sides_on_one_entry_are_refused(self):
        # Coordinator's call (fix round 1): the engine can merge two rows into one with both
        # sides (general_ledger.py L311-324); such a statement is refused, not printed.
        data = _statement()
        data["entries"][0][CR] = "100.00"
        data["total"][CR] = "4675.50"
        data.update(_close("6750.00", "4675.50"))
        self.assertEqual(_code(self, data), "statement_amount_invalid")


class TestDocumentTypesAndEngineInvisibility(unittest.TestCase):
    def test_an_unknown_document_type_is_refused_never_printed_raw(self):
        for vtype, subtype in (("Stock Entry", "Material Issue"), ("Payment Entry",
                                                                   "Internal Transfer"),
                               ("Sales Invoice", None), ("Purchase Invoice", "Debit Note")):
            with self.subTest(vtype=vtype, subtype=subtype):
                data = _statement()
                data["entries"][0].update(voucher_type=vtype, voucher_subtype=subtype)
                self.assertEqual(_code(self, data), "statement_document_type_unsupported")

    def test_no_engine_doctype_name_or_brand_on_the_page(self):
        body = _doc(self).split("</style>", 1)[1].lower()
        for word in ("frappe", "erpnext", "seshna", "payment entry", "journal entry",
                     "sales invoice", "write off entry", "receive"):
            self.assertNotIn(word, body)
        self.assertNotRegex(body, r"#[0-9a-f]{3,8}\b")


class TestPersonalData(unittest.TestCase):
    def test_only_allow_listed_fields_print(self):
        data = _statement()
        for row in data["entries"]:
            row.update(remarks="Against INV by sara.staff@example.com", owner="ahmad@example.com",
                       modified_by="ops@example.com", against="Debtors - ANT",
                       party_name="Private Name", contact_email="c@example.com",
                       contact_mobile="+966500000000", against_voucher="INV-SECRET-1",
                       balance="99999.99", project="Secret Project")
        data.update(balance="88888.88", customer_notes="credit hold")
        data["customer"].update(email="buyer@example.com", mobile_no="+966511111111")
        doc = _doc(self, data)
        self.assertEqual(doc, _doc(self))
        for text in ("example.com", "+9665", "Private Name", "Debtors", "SECRET", "99,999",
                     "88,888", "credit hold"):
            self.assertNotIn(text, doc)


class TestHostileText(unittest.TestCase):
    def test_bidi_control_non_text_and_over_long_values_are_refused(self):
        for bad in ("INV\u202e1", "INV\u200b1", "INV\n1", {"a": 1}, 12345, True, "X" * 141,
                    "\u0bcc" * 60, "x" + "\u0301" * 5, "INV" + "\u1161" * 5):
            for where in ("voucher_no", "party", "account", "company"):
                with self.subTest(where=where, bad=bad):
                    data = _statement()
                    if where == "voucher_no":
                        data["entries"][0][where] = bad
                    else:
                        data[where] = bad
                        for row in data["entries"]:
                            row[where] = bad
                    self.assertEqual(_code(self, data), "statement_invalid")

    def test_korean_thai_lao_and_a_skin_tone_print(self):
        data = _statement()
        data["customer"]["name"] = "서울 무역 회사 น้ำ กำลัง ນ້ຳ ຄຳ \U0001f44d\U0001f3fd"
        data["entries"][0]["voucher_no"] = "INV-\u1100\u1161\u11a8\u1100"
        self.assertIn("서울 무역 회사", _doc(self, data))

    def test_markup_in_a_document_number_is_escaped(self):
        data = _statement()
        data["entries"][0]["voucher_no"] = '"><img src=//x>'
        doc = _doc(self, data)
        self.assertNotIn("<img", doc)
        self.assertIn("&quot;&gt;&lt;img src=//x&gt;", doc)


PARTY_FIELDS = tuple(
    (party, *key) for party in ("seller", "customer")
    for key in (("name",), ("name_ar",), ("vat_number",), ("cr_number",), ("buyer_id_type",),
                ("buyer_id_value",),
                *(("address", k) for k in ("building_no", "street", "district", "city",
                                           "postal_code", "country_code", "street_ar",
                                           "district_ar", "city_ar"))))
# Header text the entries must repeat ("party" also prints in the title and footer).
HEADER_FIELDS = (("company",), ("party",), ("account",))
ENTRY_TEXT = (("entries", 0, "voucher_no"),)
DATE_FIELDS = (("from_date",), ("to_date",), ("entries", 0, "posting_date"))
PRINTABLE_HOSTILE = ("<script>alert(1)</script>", '"><img src=//x>')
REFUSED = ("TRX\u202e321", "Cash\u200b", "a\nb", {"a": 1}, ["a"], True, 12345, 1.5, "x" * 5000,
           "   ")


def _full() -> dict:
    data = _statement()
    address = {"building_no": "12", "street": "King Road", "district": "Olaya", "city": "Riyadh",
               "postal_code": "12211", "country_code": "SA", "street_ar": "طريق الملك",
               "district_ar": "العليا", "city_ar": "الرياض"}
    for party in ("seller", "customer"):
        data[party].update(vat_number="300000000000003", cr_number="1010000000",
                           buyer_id_type="CRN", buyer_id_value="1010000001",
                           address=dict(address))
    return data


def _set(data: dict, path: tuple, value) -> dict:
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    if path in HEADER_FIELDS:  # every entry repeats the header's company, party and account
        for row in data["entries"]:
            row[path[0]] = value
    return data


def _refusal(test: unittest.TestCase, data) -> StatementRefused:
    with test.assertRaises(StatementRefused) as caught:
        render_customer_statement_html(data)
    return caught.exception


class TestPlainTextEverywhere(unittest.TestCase):
    """The receipt's text rule on every party field and text field the statement prints."""

    def test_the_full_record_prints_every_party_field(self):
        doc = _doc(self, _full())
        for text in ("1010000001", "King Road", "الرياض"):
            self.assertIn(text, doc)

    def test_bidi_invisible_non_text_and_long_values_are_refused_in_every_field(self):
        for path in PARTY_FIELDS + HEADER_FIELDS + ENTRY_TEXT + DATE_FIELDS:
            for value in REFUSED:
                with self.subTest(path=path, value=repr(value)[:20]):
                    exc = _refusal(self, _set(_full(), path, value))
                    self.assertEqual(exc.code, "statement_invalid")
                    self.assertLess(len(str(exc)), 200)
                    if isinstance(value, str) and value.strip():
                        self.assertNotIn(value, str(exc))

    def test_markup_in_any_printed_text_field_prints_escaped_and_the_layout_holds(self):
        for path in PARTY_FIELDS + HEADER_FIELDS + ENTRY_TEXT:
            for value in PRINTABLE_HOSTILE:
                with self.subTest(path=path, value=value):
                    doc = _doc(self, _set(_full(), path, value))
                    self.assertNotIn("<script", doc)
                    self.assertNotIn("<img", doc)

    def test_markup_or_another_date_form_is_refused_without_echoing_it(self):
        for path in DATE_FIELDS:
            for value in ("<b>2026-11-05</b>", "20261105", "2026-11-05T00:00"):
                with self.subTest(path=path, value=value):
                    exc = _refusal(self, _set(_full(), path, value))
                    self.assertEqual(exc.code, "statement_invalid")
                    self.assertNotIn(value, str(exc))

    def test_absent_optional_party_text_is_allowed_but_falsy_non_text_is_refused(self):
        for value in (None, ""):
            with self.subTest(value=value):
                _doc(self, _set(_full(), ("customer", "cr_number"), value))
        for value in (0, False, [], {}):
            for path in (("customer", "cr_number"), ("seller", "address", "city")):
                with self.subTest(path=path, value=value):
                    self.assertEqual(_code(self, _set(_full(), path, value)),
                                     "statement_invalid")

    def test_a_party_that_is_not_a_mapping_or_has_a_bad_address_is_refused(self):
        for party in ("seller", "customer"):
            for value in ("Gulf", ["Gulf"], {"name_ar": "الخليج"}, None):
                with self.subTest(party=party, value=value):
                    self.assertEqual(_code(self, _set(_full(), (party,), value)),
                                     "statement_invalid")
            with self.subTest(party=party, address="text"):
                self.assertEqual(_code(self, _set(_full(), (party, "address"), "Riyadh")),
                                 "statement_invalid")

    def test_refusal_reasons_carry_no_caller_text(self):
        hostile = "<script>" + "y" * 300
        cases = []
        data = _statement()
        data["account_currency"] = hostile
        for row in data["entries"]:
            row["account_currency"] = hostile
        cases.append(("currency", data))
        for side in (DR, CR):
            for where in ("opening", "total", "closing", "entry"):
                data = _statement()
                (data["entries"][0] if where == "entry" else data[where])[side] = hostile
                cases.append((f"{where} {side}", data))
        for key in ("voucher_type", "voucher_subtype"):
            data = _statement()
            data["entries"][0][key] = hostile
            cases.append((key, data))
        data = _statement()
        data["entries"][3]["voucher_subtype"] = 5  # a journal subtype that is not text
        cases.append(("journal subtype", data))
        cases.append(("party_type", {**_statement(), "party_type": hostile}))
        for path in DATE_FIELDS + PARTY_FIELDS[:1] + ENTRY_TEXT:
            cases.append((path, _set(_statement(), path, hostile)))
        for name, data in cases:
            with self.subTest(case=name):
                exc = _refusal(self, data)
                self.assertNotIn("<script>", str(exc))
                self.assertNotIn("yyyy", str(exc))
                self.assertLess(len(str(exc)), 200)


class TestRefusalShape(unittest.TestCase):
    def test_refusals_are_value_errors_with_the_code_first_and_input_must_be_a_mapping(self):
        with self.assertRaises(ValueError) as caught:
            render_customer_statement_html({**_statement(), "party_type": "Employee"})
        self.assertTrue(str(caught.exception).startswith("statement_party_not_customer: "))
        self.assertEqual(_code(self, ["not", "a", "mapping"]), "statement_invalid")
        for key in ("seller", "customer", "opening", "total", "closing", "entries", "account"):
            with self.subTest(key=key):
                data = _statement()
                data.pop(key)
                self.assertEqual(_code(self, data), "statement_invalid")

    def test_a_tampered_layout_is_refused(self):
        from change_engine.print_formats import customer_statement

        with mock.patch.object(customer_statement, "_balance_row", lambda *a: ""), \
                self.assertRaises(LockedLayoutViolation):
            render_customer_statement_html(_statement())


class TestLabels(unittest.TestCase):
    def test_new_labels_are_unreviewed_and_refused_outside_dev_and_test(self):
        self.assertLessEqual(set(NEW_LABELS), UNREVIEWED_ARABIC_LABELS)
        for value in ("", "production"):
            with self.subTest(env=value), \
                    mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": value}), \
                    self.assertRaises(UnreviewedArabicLabelError):
                render_customer_statement_html(_statement())

    def test_each_new_label_alone_is_refused_until_reviewed(self):
        env = {k: v for k, v in os.environ.items() if k != "CHANGE_ENGINE_ENV"}
        empty = _statement()
        empty.update(entries=[], total={DR: "0", CR: "0"}, **_close("1000.00", "0"))
        sample = _statement()
        sample["entries"] += [
            _entry("2026-11-30", "Sales Invoice", "Debit Note", "DN-1", dr="1.00"),
            _entry("2026-11-30", "Payment Entry", "Pay", "REF-1", dr="1.00")]
        sample["total"][DR] = "5752.00"
        sample.update(_close("6752.00", "4575.50"))
        credit = _statement()
        credit.update(opening={DR: "0", CR: "0"}, total={DR: "5750.00", CR: "5750.50"},
                      **_close("5750.00", "5750.50"))
        credit["entries"][1][CR] = "5175.00"
        for label in NEW_LABELS:
            settled = _statement()
            settled.update(opening={DR: "0", CR: "0"}, entries=[], total={DR: "0", CR: "0"},
                           **_close("0", "0"))
            data = {"no_entries": empty, "credit_in_your_favour": credit,
                    "nothing_owed": settled}.get(label, sample)
            with self.subTest(label), \
                    mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(document_labels, "UNREVIEWED_ARABIC_LABELS",
                                      frozenset({label})), \
                    self.assertRaises(UnreviewedArabicLabelError) as caught:
                render_customer_statement_html(data)
            self.assertEqual(caught.exception.key, label)


def _one_entry(amount: str, *, side: str = DR, balance: str | None = None) -> dict:
    data = _statement()
    entry = _entry("2026-11-03", "Sales Invoice", "Sales Invoice", "INV-1",
                   **{side: amount, (CR if side == DR else DR): "0"})
    data.update(entries=[entry], opening={DR: "0", CR: "0"},
                total={DR: entry[DR], CR: entry[CR]},
                **_close(entry[DR], entry[CR], balance))
    return data


class TestClosingRowAndLastLine(unittest.TestCase):
    """Item 15 (Eldon) and M1: the engine wording on the closing row, then one last line from the
    engine's get_balance_on for the end date, checked against the printed closing row."""

    def test_two_sided_row_is_the_engines_closing_and_the_last_line_is_separate(self):
        rows = _rows(_doc(self))
        self.assertIn("Closing (Opening + Total)", rows[-2])
        self.assertIn("الإقفال (الافتتاحي + إجمالي الفترة)", rows[-2])
        self.assertNotIn("Amount you owe", rows[-2])
        self.assertIn('<td class="desc-col" colspan="3"><span class="bi-ar">المبلغ المستحق عليكم'
                      '</span> <span class="bi-en">Amount you owe</span></td>', rows[-1])
        self.assertIn('<td class="num-col" colspan="2"><bdi dir="ltr">2,174.50</bdi></td>',
                      rows[-1])

    def test_one_last_line_always_prints_its_label_from_the_sign_alone(self):
        settled = _statement()
        settled.update(opening={DR: "0", CR: "0"}, entries=[], total={DR: "0", CR: "0"},
                       **_close("0", "0"))
        for data, label, other, figure in (
                (_statement(), ("المبلغ المستحق عليكم", "Amount you owe"), "favour", "2,174.50"),
                (_one_entry("40.00", side=CR), ("رصيد دائن لصالحكم", "Credit in your favour"),
                 "owe", "40.00"),
                (settled, ("لا يوجد مبلغ مستحق", "Nothing owed"), "favour", "0.00")):
            with self.subTest(label=label[1]):
                doc = _doc(self, data)
                last = _rows(doc)[-1]
                for word in label:
                    self.assertIn(word, last)
                    self.assertEqual(doc.count(word), 1)
                self.assertNotIn(other, last.replace(label[1], ""))
                self.assertIn(f'colspan="2"><bdi dir="ltr">{figure}</bdi>', last)
                self.assertNotIn("-", re.findall(r'<bdi dir="ltr">([^<]*)</bdi>', last)[0])
        self.assertNotIn("Nothing owed", _doc(self))

    def test_the_figure_is_the_named_engine_field_never_the_report_closing_row(self):
        data = _statement()
        data["closing"]["balance"] = "2174.50"  # the report's closing-row balance: not read
        del data["ledger_balance_on_to_date"]
        self.assertEqual(_code(self, data), "statement_amount_invalid")
        data = _statement()
        data["closing"]["balance"] = "999.00"
        self.assertEqual(_doc(self, data), _doc(self))

    def test_the_figure_must_be_present_and_agree_with_the_closing_row(self):
        for balance, code in ((None, "statement_amount_invalid"),
                              (2174.5, "statement_amount_invalid"),
                              ("-0", "statement_amount_invalid"),
                              ("abc", "statement_amount_invalid"),
                              ("1E+3", "statement_closing_balance_disagrees"),
                              ("2174.49", "statement_closing_balance_disagrees"),
                              ("-2174.50", "statement_closing_balance_disagrees"),
                              ("8152.35", "statement_closing_balance_disagrees")):  # other currency
            with self.subTest(balance=balance):
                data = _statement()
                data["ledger_balance_on_to_date"] = balance
                self.assertEqual(_code(self, data), code)
        data = _statement()
        del data["ledger_balance_on_to_date"]
        self.assertEqual(_code(self, data), "statement_amount_invalid")

    def test_eldons_foreign_currency_opening_on_the_wrong_side_is_refused(self):
        # 100 USD invoiced at 3.70, 99 paid at 3.80 and not yet matched, 50 invoiced at 3.75:
        # the true balance is 51.00 USD; a report whose opening nets to 49.00 agrees with itself
        # (opening + total = closing) but not with the engine's balance on the end date.
        for opening in ({DR: "49.00", CR: "0"}, {DR: "0", CR: "51.00"}):
            with self.subTest(opening=opening):
                data = _statement()
                net = Decimal(opening[DR]) - Decimal(opening[CR])
                data.update(account="1311 - Debtors USD - ANT", account_currency="USD",
                            opening=opening, entries=[], total={DR: "0", CR: "0"},
                            closing={DR: opening[DR], CR: opening[CR]},
                            ledger_balance_on_to_date="51.00")
                self.assertNotEqual(net, Decimal("51.00"))
                self.assertEqual(_code(self, data), "statement_closing_balance_disagrees")
        data["opening"] = data["closing"] = {DR: "51.00", CR: "0"}
        self.assertIn("51.00", _rows(_doc(self, data))[-1])


class TestZeroAndSignedAmountsFixRound1(unittest.TestCase):
    """M2, L1, L2: zero on both sides prints; a signed zero or both sides filled is refused."""

    def test_an_entry_with_zero_on_both_sides_prints_and_the_sums_still_hold(self):
        data = _statement()
        data["entries"].append(_entry("2026-11-30", "Journal Entry", "Exchange Gain Or Loss",
                                      "EXG-1"))
        rows = _rows(_doc(self, data))
        self.assertEqual(len(rows), 9)
        self.assertIn("EXG-1", rows[5])
        self.assertEqual(re.findall(r'num-col"><bdi dir="ltr">([^<]*)<', rows[5])[-2:],
                         ["0.00", "0.00"])
        data["total"] = {DR: "5750.01", CR: "4575.50"}
        self.assertEqual(_code(self, data), "statement_total_disagrees")

    def test_a_signed_zero_is_refused_everywhere(self):
        for where in ("entry", "opening", "total", "closing"):
            for value in ("-0", "-0.00"):
                with self.subTest(where=where, value=value):
                    data = _statement()
                    row = data["entries"][0] if where == "entry" else data[where]
                    row[CR] = value
                    self.assertEqual(_code(self, data), "statement_amount_invalid")

    def test_an_entry_with_both_sides_filled_is_refused(self):
        data = _statement()
        data["entries"][1][DR] = "1.00"
        self.assertEqual(_code(self, data), "statement_amount_invalid")


class TestAmountsThatFitTheirColumn(unittest.TestCase):
    """H1: an amount wider than its column is refused, never printed cut or wrapped."""

    def test_twelve_integer_digits_print_thirteen_are_refused(self):
        widest = "999999999999.99"
        doc = _doc(self, _one_entry(widest))
        self.assertIn("999,999,999,999.99", doc)
        credit = _rows(_doc(self, _one_entry(widest, side=CR)))[-1]
        self.assertIn('<bdi dir="ltr">999,999,999,999.99</bdi>', credit)
        self.assertIn("Credit in your favour", credit)
        self.assertEqual(_code(self, _one_entry("1000000000000.00")), "statement_amount_invalid")

    def test_the_ceiling_holds_for_every_row(self):
        big = "1000000000000.00"
        for where in ("opening", "total", "closing"):
            with self.subTest(where=where):
                data = _statement()
                data[where][DR] = big
                self.assertEqual(_code(self, data), "statement_amount_invalid")
        data = _statement()
        data["ledger_balance_on_to_date"] = "-" + big
        self.assertEqual(_code(self, data), "statement_amount_invalid")

    def test_exactly_the_entry_ceiling_prints(self):
        data = TestLongStatements()._long(MAX_ENTRIES)
        self.assertEqual(len(_rows(_doc(self, data))), MAX_ENTRIES + 4)


def _css_rules() -> dict[str, str]:
    from change_engine.print_formats.document_layout import locked_document_css

    css = re.sub(r"\s+", " ", locked_document_css())
    return {sel.strip(): body.strip() for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)}


class TestLinesTableCssFixRound1(unittest.TestCase):
    """H1: CI checks the rules are in the locked stylesheet; only a Chrome print shows the page.

    The statement's hostile print (140 characters without a space in every text field, the
    widest allowed amount) was checked in Chrome to A4 PDF; this test only pins the rules.
    """

    def test_fixed_columns_and_wrapping_cells(self):
        rules = _css_rules()
        kind = '[data-document-kind="customer_statement"] .lines-table'
        self.assertEqual(rules[kind], "table-layout: fixed;")
        self.assertNotIn("table-layout", rules[".lines-table"])  # the others keep auto widths
        for col, width in ((1, "20mm"), (2, "44mm"), (4, "40mm"), (5, "40mm")):
            self.assertEqual(rules[f"{kind} col:nth-child({col})"], f"width: {width};")
            self.assertNotIn(f"{kind} th:nth-child({col})", rules)
        # Eldon's #939 item 2: the name row spans all five, so the widths sit on five columns.
        doc = _doc(self)
        self.assertEqual(doc.count("<colgroup><col/><col/><col/><col/><col/></colgroup><thead>"), 1)
        self.assertIn("overflow-wrap: anywhere", rules[".lines-table td"])
        self.assertNotIn("nowrap", rules[".code-col"])  # a long document number wraps
        self.assertIn("white-space: nowrap", rules[".num-col"])  # amounts never wrap
        self.assertEqual(rules[f"{kind} td.desc-col"], "overflow-wrap: normal;")  # labels only
        self.assertEqual(rules[".notes-box, .terms-box, .delivery-box"],
                         "overflow-wrap: anywhere;")

    def test_the_last_line_never_starts_a_page_alone(self):
        # Our Low (fix round 2): Chrome to A4 with 15 entries put the last line alone on page 2;
        # with this rule the closing row moves with it. Only the last line carries the class.
        rules = _css_rules()
        self.assertEqual(rules['[data-document-kind="customer_statement"] tr.last-line'],
                         "break-before: avoid;")
        self.assertEqual(_doc(self).count('<tr class="grand-row last-line">'), 1)



def _hostile_long(number_length: int, currency: str = "SAR") -> dict:
    """Eldon's change 1: a long document number with the widest amounts on both sides.

    Closing debit and closing credit are both 999,999,999,999.99 (SAR) or .999 (KWD), so the
    widest amount prints in each column of the closing row; opening plus total stay under 10^12.
    """
    big = "999999999999.999" if currency == "KWD" else "999999999999.99"
    half = "499999999999.500" if currency == "KWD" else "499999999999.50"
    rest = str(Decimal(big) - Decimal(half))
    number = "N" * number_length
    data = _statement()
    data.update(account_currency=currency, opening={DR: rest, CR: "0"},
                entries=[_entry("2026-11-03", "Sales Invoice", "Sales Invoice", number,
                                dr=half, cr="0", account_currency=currency),
                         _entry("2026-11-04", "Payment Entry", "Receive", number[:-1] + "P",
                                dr="0", cr=big, account_currency=currency)],
                total={DR: half, CR: big}, **_close(big, big))
    return data


class TestLongDocumentNumbersChange1(unittest.TestCase):
    """Eldon's change 1: 35, 52, 60 and 140 characters with 12-digit amounts on both sides print
    every amount whole (checked in Chrome to A4; here the page builds and keeps each digit)."""

    def test_long_numbers_with_the_widest_amounts_build_and_keep_every_digit(self):
        for currency, widest in (("SAR", "999,999,999,999.99"), ("KWD", "999,999,999,999.999")):
            for length in (35, 52, 60, 140):
                with self.subTest(currency=currency, length=length):
                    doc = _doc(self, _hostile_long(length, currency))
                    rows = _rows(doc)
                    closing = re.findall(r'num-col"><bdi dir="ltr">([^<]*)<', rows[-2])
                    self.assertEqual(closing, [widest, widest])
                    self.assertIn("N" * (length - 1), doc.replace("<wbr/>", ""))
                    self.assertIn("Nothing owed", rows[-1])

    def test_more_than_twelve_digits_before_the_point_is_an_invalid_amount(self):
        for value in ("1000000000000.00", "1234567890123.45"):
            with self.subTest(value=value):
                self.assertEqual(_code(self, _one_entry(value)), "statement_amount_invalid")
        data = _hostile_long(35, "KWD")
        data["entries"][0][DR] = "1000000000000.000"
        self.assertEqual(_code(self, data), "statement_amount_invalid")


class TestDocumentNumberBreakPointsE3(unittest.TestCase):
    """Eldon's E3: a statement row's document number prints with the receipt's break points.

    The three kinds he named (chained Indic letters, half-width katakana sound marks, U+0D4E)
    plus plain letters (this file's long numbers) and the longest marked text allowed (4 marks on
    every letter), 140 characters each.
    """

    KINDS = {
        "chained Indic letters": "\u0915\u094d" * 70,
        "half-width katakana marks": "\uff76" + "\uff9e" * 139,
        "U+0D4E": "\u0d4e" * 140,
        "plain letters": "N" * 140,
        "4 marks on every letter": ("\u0b95" + "\u0bcc" * 4) * 28,
    }

    def test_each_kind_gets_break_points_in_its_own_cell(self):
        for kind, number in self.KINDS.items():
            with self.subTest(kind=kind):
                self.assertEqual(len(number), 140)
                data = _statement()
                data["entries"][0]["voucher_no"] = number
                doc = _doc(self, data)
                cell = re.search(r'<td class="code-col"><bdi dir="ltr">(.*?)</bdi></td>',
                                 _rows(doc)[1]).group(1)
                self.assertIn("<wbr/>", cell)
                self.assertEqual(cell.replace("<wbr/>", ""), number)
                for piece in cell.split("<wbr/>")[1:]:
                    self.assertFalse(joins_previous(piece[0]), piece[:3])


def _replace_once(doc: str, old: str, new: str) -> str:
    assert doc.count(old) >= 1, old
    return doc.replace(old, new, 1)


class TestLockedHeadingsTitleAndLabelsChange3(unittest.TestCase):
    """Eldon's change 3: swapping Debit and Credit or retitling the page turns a test red, and a
    finished page with a replaced locked label is refused."""

    HEADINGS = (("التاريخ", "Date"), ("نوع المستند", "Document Type"),
                ("رقم المستند", "Document Number"), ("مدين", "Debit"), ("دائن", "Credit"))

    def test_the_five_headings_in_order_in_both_languages(self):
        doc = _doc(self)
        head = doc[doc.index("<thead>"):doc.index("</thead>")]
        self.assertEqual(re.findall(r'<div class="th-ar">([^<]*)</div>', head),
                         [ar for ar, _ in self.HEADINGS])
        self.assertEqual(re.findall(r'<div class="th-en">([^<]*)</div>', head),
                         [en for _, en in self.HEADINGS])

    def test_the_visible_title_in_both_languages(self):
        doc = _doc(self)
        self.assertIn('<span class="doc-title-ar">كشف حساب</span>'
                      '<span class="doc-title-en">Statement of Account</span>', doc)
        self.assertNotIn("Tax Invoice", doc)
        self.assertNotIn("فاتورة ضريبية", doc)

    def test_a_finished_page_with_a_replaced_locked_label_is_refused(self):
        doc = _doc(self)
        swapped = doc.replace('<div class="th-en">Debit</div>', "@@").replace(
            '<div class="th-en">Credit</div>', '<div class="th-en">Debit</div>').replace(
            "@@", '<div class="th-en">Credit</div>')
        swapped_ar = doc.replace('<div class="th-ar">مدين</div>', "@@").replace(
            '<div class="th-ar">دائن</div>', '<div class="th-ar">مدين</div>').replace(
            "@@", '<div class="th-ar">دائن</div>')
        cases = {
            "debit and credit swapped (en)": swapped,
            "debit and credit swapped (ar)": swapped_ar,
            "title en": _replace_once(doc, '<span class="doc-title-en">Statement of Account',
                                      '<span class="doc-title-en">Tax Invoice'),
            "title ar": _replace_once(doc, '<span class="doc-title-ar">كشف حساب',
                                      '<span class="doc-title-ar">فاتورة ضريبية'),
            "credit heading": _replace_once(doc, '<div class="th-ar">دائن</div>',
                                            '<div class="th-ar">مبلغ</div>'),
            "opening label": _replace_once(doc, "الرصيد الافتتاحي", "الرصيد"),
            "last line label": _replace_once(doc, "Amount you owe", "Credit in your favour"),
            "last line removed": re.sub(r'<tr class="grand-row last-line">.*?</tr>', "", doc,
                                        flags=re.S),
            "second last line": doc.replace("</tbody>", _rows_raw(doc)[-1] + "</tbody>"),
            "last line not last": doc.replace(_rows_raw(doc)[-2] + _rows_raw(doc)[-1],
                                              _rows_raw(doc)[-1] + _rows_raw(doc)[-2]),
        }
        for name, page in cases.items():
            with self.subTest(name):
                self.assertNotEqual(page, doc)
                self.assertNotEqual(verify_customer_statement_layout(page), [])


LAST_LINE_PAIRS = {"amount_you_owe": ("المبلغ المستحق عليكم", "Amount you owe"),
                   "credit_in_your_favour": ("رصيد دائن لصالحكم", "Credit in your favour"),
                   "nothing_owed": ("لا يوجد مبلغ مستحق", "Nothing owed")}


def _settled() -> dict:
    data = _statement()
    data.update(opening={DR: "0", CR: "0"}, entries=[], total={DR: "0", CR: "0"},
                **_close("0", "0"))
    return data


def _by_last_line() -> dict:
    return {"amount_you_owe": _statement(), "credit_in_your_favour": _one_entry("40.00", side=CR),
            "nothing_owed": _settled()}


class TestExpectedLastLineMedium2(unittest.TestCase):
    """Review c228, Medium 2: render passes the label it chose to the page check, so a last line
    replaced whole by another of the three pairs is refused."""

    def test_a_last_line_replaced_whole_by_another_pair_is_refused(self):
        for key, data in _by_last_line().items():
            doc = _doc(self, data)
            self.assertEqual(verify_customer_statement_layout(doc, last_line=key), [])
            ar, en = LAST_LINE_PAIRS[key]
            for other, (other_ar, other_en) in LAST_LINE_PAIRS.items():
                if other == key:
                    continue
                with self.subTest(expected=key, printed=other):
                    page = _replace_once(doc, f'<span class="bi-ar">{ar}</span>',
                                         f'<span class="bi-ar">{other_ar}</span>')
                    page = _replace_once(page, f'<span class="bi-en">{en}</span>',
                                         f'<span class="bi-en">{other_en}</span>')
                    self.assertEqual(verify_customer_statement_layout(page), [])  # any of three
                    self.assertEqual(verify_customer_statement_layout(page, last_line=key),
                                     ["the statement must end with exactly one locked last line"])
        self.assertNotEqual(verify_customer_statement_layout(_doc(self), last_line="other"), [])

    def test_render_passes_the_label_it_chose_to_the_page_check(self):
        from change_engine.print_formats import customer_statement

        for key, data in _by_last_line().items():
            with self.subTest(key=key), mock.patch.object(
                    customer_statement, "verify_customer_statement_layout",
                    wraps=verify_customer_statement_layout) as check:
                render_customer_statement_html(data)
                check.assert_called_once_with(mock.ANY, last_line=key)


def _rows_raw(doc: str) -> list[str]:
    body = doc[doc.index("<tbody>"):doc.index("</tbody>")]
    return re.findall(r"<tr[^>]*>.*?</tr>", body, flags=re.S)


class TestTitleLockedInTheHeaderChange4(unittest.TestCase):
    def test_statement_title_is_a_locked_header_label(self):
        from change_engine.print_formats.customer_statement import CUSTOMER_STATEMENT_SPEC
        from change_engine.print_formats.document_labels import ALL_LABELS

        self.assertEqual(CUSTOMER_STATEMENT_SPEC.labels["header"][0],
                         ALL_LABELS["statement_title"][0])
        doc = _doc(self)
        problems = verify_customer_statement_layout(doc.replace("كشف حساب", "كشف"))
        self.assertIn("region 'header' lacks the mandatory Arabic label 'كشف حساب'", problems)


class TestDocumentTypeMustBeTextChange5(unittest.TestCase):
    def test_a_non_text_voucher_type_or_subtype_is_refused(self):
        for key in ("voucher_type", "voucher_subtype"):
            for value in (["Sales Invoice"], {"a": 1}, 5, 1.5, None, True):
                for row in (0, 3):  # an invoice and a journal
                    with self.subTest(key=key, value=value, row=row):
                        data = _statement()
                        data["entries"][row][key] = value
                        self.assertEqual(_code(self, data), "statement_document_type_unsupported")


class TestCallerDutiesWrittenChange2(unittest.TestCase):
    """Eldon's change 2: the wiring's duties stay written where the next builder reads them."""

    def test_the_module_docstring_names_every_duty_and_the_decision(self):
        from change_engine.print_formats import customer_statement

        doc = " ".join(customer_statement.__doc__.split())
        for duty in ("exact decimal", "YYYY-MM-DD", "rounding noise", "``account_currency``",
                     "overwrites it", "``ignore_err``", "exchange gain and loss",
                     "cards of the rows' own ``company`` and ``party``", "``get_balance_on``",
                     "never None", "ledger, not group, account", "reader's own rights",
                     "accepted by Eldon's line-by-line review",
                     "the last figure is the sum of the ledger entries compared with the engine's "
                     "closing row", "``document_reader._ledger_balance``"):
            with self.subTest(duty=duty):
                self.assertIn(duty, doc)
        self.assertNotIn("confirms or changes it in the morning", doc)
        # Eldon's #939 item 4: the last figure is our sum of the ledger entries, so the old
        # "never ours" and "Call get_balance_on" duty are gone.
        self.assertNotIn("never ours", doc)
        self.assertNotIn("Call ``get_balance_on``", doc)


if __name__ == "__main__":
    unittest.main()
