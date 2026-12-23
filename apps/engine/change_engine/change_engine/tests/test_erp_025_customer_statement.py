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

_ENV_PATCH = mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"})
DR, CR = "debit_in_account_currency", "credit_in_account_currency"
NEW_LABELS = (
    "statement_title", "statement_from", "statement_to", "opening_balance", "period_total",
    "closing_balance", "entry_date", "document_type", "document_number", "debit", "credit",
    "no_entries", "stmt_invoice", "stmt_credit_note", "stmt_debit_note", "stmt_payment",
    "stmt_refund", "stmt_adjustment",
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
        "closing": {DR: "6750.00", CR: "4575.50"},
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
        for text in ("كشف حساب", "Statement of Account", "الرصيد الافتتاحي", "Closing Balance",
                     "Invoice", "Credit Note", "Payment", "Adjustment", "الخليج للوازم المكتبية"):
            self.assertIn(text, doc)
        rows = _rows(doc)
        self.assertEqual(len(rows), 7)  # opening, 4 entries, total, closing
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
        # Running balances would be 2,750.00, 2,175.00 and 2,174.50 (the net still owed).
        for computed in ("2,750.00", "2,175.00", "2,174.50", "2174.50"):
            self.assertNotIn(computed, doc)
        head = doc[doc.index("<thead>"):doc.index("</thead>")]
        self.assertEqual(head.count("<th>"), 5)  # date, type, number, debit, credit

    def test_three_decimal_currency(self):
        data = _statement()
        data.update(account_currency="KWD", opening={DR: "0.125", CR: "0"},
                    entries=[_entry("2026-11-05", "Sales Invoice", "Sales Invoice", "INV-1",
                                    dr="10.250", account_currency="KWD")],
                    total={DR: "10.250", CR: "0"}, closing={DR: "10.375", CR: "0"})
        self.assertIn('<bdi dir="ltr">10.375</bdi>', _doc(self, data))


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
        data.update(entries=[], total={DR: "0", CR: "0"}, closing={DR: closing_dr, CR: "0"})
        return data

    def test_no_entries_prints_one_muted_row_and_the_balances(self):
        doc = _doc(self, self._empty())
        rows = _rows(doc)
        self.assertEqual(len(rows), 4)  # opening, no entries, total, closing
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
                    closing={DR: str(total + 1000), CR: "0"})
        return data

    def test_every_line_prints_once_in_order_under_one_repeatable_header(self):
        doc = _doc(self, self._long(500))
        self.assertEqual(doc.count("<thead>"), 1)
        self.assertEqual(doc.count("<tfoot"), 0)  # closing must not repeat on every page
        numbers = re.findall(r"INV-L-\d{5}", doc)
        self.assertEqual(numbers, [f"INV-L-{i:05d}" for i in range(500)])
        self.assertEqual(len(_rows(doc)), 503)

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
                    total={DR: "0.00", CR: "200.00"}, closing={DR: "0.00", CR: "500.00"})
        rows = _rows(_doc(self, data))
        self.assertIn('<bdi dir="ltr">300.00</bdi>', rows[0])
        self.assertIn('<bdi dir="ltr">500.00</bdi>', rows[-1])
        self.assertNotIn("-", "".join(re.findall(r'num-col"><bdi dir="ltr">([^<]*)<', rows[-1])))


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
        data["closing"] = {DR: "6751.00", CR: "4576.50"}
        self.assertEqual(_code(self, data), "statement_balance_disagrees")

    def test_negative_empty_float_or_missing_amounts_are_refused(self):
        for row in ({DR: "-1.00", CR: "0"}, {DR: "0", CR: "0"}, {DR: 1.0, CR: "0"},
                    {DR: "abc", CR: "0"}, {CR: "1.00"}):
            with self.subTest(row=row):
                data = _statement()
                data["entries"][0].update({DR: None, CR: None})
                data["entries"][0].update(row)
                self.assertEqual(_code(self, data), "statement_amount_invalid")
        data = _statement()
        data["opening"] = {DR: "-5", CR: "0"}
        self.assertEqual(_code(self, data), "statement_amount_invalid")

    def test_both_sides_on_one_entry_print_as_given(self):
        data = _statement()
        data["entries"][0][CR] = "100.00"
        data["total"][CR] = "4675.50"
        data["closing"][CR] = "4675.50"
        rows = _rows(_doc(self, data))
        self.assertIn('<bdi dir="ltr">5,750.00</bdi></td><td class="num-col"><bdi dir="ltr">'
                      "100.00</bdi>", rows[1])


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
        for bad in ("INV\u202e1", "INV\u200b1", "INV\n1", {"a": 1}, 12345, True, "X" * 141):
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
        empty.update(entries=[], total={DR: "0", CR: "0"}, closing={DR: "1000.00", CR: "0"})
        sample = _statement()
        sample["entries"] += [
            _entry("2026-11-30", "Sales Invoice", "Debit Note", "DN-1", dr="1.00"),
            _entry("2026-11-30", "Payment Entry", "Pay", "REF-1", dr="1.00")]
        sample["total"][DR] = "5752.00"
        sample["closing"][DR] = "6752.00"
        for label in NEW_LABELS:
            data = empty if label == "no_entries" else sample
            with self.subTest(label), \
                    mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(document_labels, "UNREVIEWED_ARABIC_LABELS",
                                      frozenset({label})), \
                    self.assertRaises(UnreviewedArabicLabelError) as caught:
                render_customer_statement_html(data)
            self.assertEqual(caught.exception.key, label)


if __name__ == "__main__":
    unittest.main()
