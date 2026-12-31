"""ERP-013 #922 fix rounds 1 and 2: Q-556 marks, key-rule marker, digits, entry and rate guards, twins (synthetic)."""
import json
import os
import sqlite3
import unicodedata
from decimal import Decimal

import pytest

from change_engine.importer import ImportFailure, OpeningImporter, SQLiteImportBackend
from change_engine.importer import backend as backend_module
from change_engine.importer.backend import KEY_RULES_VERSION
from change_engine.importer import entry
from change_engine.importer.entry import MAX_BODY_BYTES, call, load_batch
from change_engine.importer.validation import business_key, derived_rate, number
from change_engine.tests.test_erp_013_offline_answers import stock_batch
from change_engine.tests.test_erp_013_opening_importer import apply, backend, batch, refuses  # noqa: F401

MARKS = ["\u200c", "\u200d", "\u200e", "\u200f", "\u061c"]  # ZWNJ, ZWJ, LRM, RLM, ALM
COMPANY = ("tenant-a", "Synthetic Trading")


def _code(exc_info):
    return exc_info.value.code


# H1: Q-556 refuses a default-ignorable mark in any name, as in any code.

@pytest.mark.parametrize("mark", MARKS)
@pytest.mark.parametrize("entity,row,field", [
    ("Customer", {"customer_code": "C1"}, "customer_name"),
    ("Supplier", {"supplier_code": "S1"}, "supplier_name"),
    ("Item", {"item_code": "I1"}, "item_name"),
    ("Account", {"account_number": "1100", "account_type": "Other"}, "account_name"),
])
@pytest.mark.parametrize("where", ["start", "middle", "end"])
def test_a_name_with_a_hidden_mark_is_refused_and_nothing_is_stored(backend, mark, entity, row, field, where):
    base = "شركة النور"
    value = {"start": mark + base, "middle": base.replace(" ", mark + " ", 1), "end": base + mark}[where]
    refuses(OpeningImporter(backend), batch({entity: [dict(row, **{field: value})]}), "IMP-SCHEMA")
    assert backend.records(*COMPANY) == []


def test_vocalised_arabic_without_marks_still_passes_verbatim(backend):
    name = "\u0645\u064f\u062d\u064e\u0645\u0651\u064e\u062f \u0627\u0644\u062a\u0651\u064e\u062c\u0627\u0631\u064a\u0629"
    assert unicodedata.normalize("NFC", name) != name  # shadda typed before fatha: not NFC, still accepted
    assert apply(OpeningImporter(backend), batch({"Customer": [{"customer_name": name}]}))["status"] == "applied"
    stored, = backend.records(*COMPANY)
    assert stored["row"]["customer_name"] == name


def test_a_link_in_nfc_finds_a_name_master_stored_in_nfd(backend):
    importer = OpeningImporter(backend)
    nfd, nfc = "Cafe\u0301 Ltd", "Caf\u00e9 Ltd"
    apply(importer, batch({"Customer": [{"customer_name": nfd}]}, batch_id="m1"))
    source = batch({
        "Account": [{"account_number": "1100", "account_type": "Receivable"},
                    {"account_number": "3000", "account_type": "Other"}],
        "TrialBalance": [{"account": "1100", "account_type": "Receivable", "debit": "5.00", "credit": "0"},
                         {"account": "3000", "account_type": "Other", "debit": "0", "credit": "5.00"}],
        "AR": [{"customer": nfc, "amount": "5.00", "due_date": "2026-03-31"}],
    }, batch_id="o1")
    assert apply(importer, source)["status"] == "applied"


# M1: a key-rule marker; a store keyed by other rules fails closed before any write.

def _tables(path):
    with sqlite3.connect(path) as conn:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_an_old_store_with_records_and_no_marker_is_refused_before_any_write(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE import_records (
                tenant_id TEXT NOT NULL, company TEXT NOT NULL, entity TEXT NOT NULL,
                business_key TEXT NOT NULL, row_json TEXT NOT NULL,
                PRIMARY KEY (tenant_id, company, entity, business_key));
            INSERT INTO import_records VALUES ('tenant-a', 'Synthetic Trading', 'Customer',
                '["customer_code","C1"]', '{"customer_code":"C1"}');
        """)
    conn.close()
    before = _tables(path)
    with pytest.raises(ImportFailure) as exc:
        SQLiteImportBackend(path)
    assert _code(exc) == "IMP-RECOVERY"
    assert _tables(path) == before  # no marker, no new table, no migration
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT business_key FROM import_records").fetchall() == [('["customer_code","C1"]',)]
    conn.close()


@pytest.mark.parametrize("with_records", [False, True])
def test_a_store_marked_by_another_version_is_refused_before_any_write(tmp_path, with_records):
    path = tmp_path / "newer.db"
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE import_meta (name TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO import_meta VALUES ('key_rules', '2');
            CREATE TABLE import_records (
                tenant_id TEXT NOT NULL, company TEXT NOT NULL, entity TEXT NOT NULL,
                business_key TEXT NOT NULL, row_json TEXT NOT NULL,
                PRIMARY KEY (tenant_id, company, entity, business_key));
        """)
        if with_records:
            conn.execute("""INSERT INTO import_records VALUES ('tenant-a', 'Synthetic Trading', 'Customer',
                '["customer_code","c1"]', '{"customer_code":"C1"}')""")
    conn.close()
    before = _tables(path)
    with pytest.raises(ImportFailure) as exc:
        SQLiteImportBackend(path)
    assert _code(exc) == "IMP-RECOVERY"
    assert _tables(path) == before  # never downgraded, no table created
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT value FROM import_meta").fetchall() == [("2",)]
    conn.close()


def test_records_that_appear_after_the_first_check_are_still_refused(tmp_path, monkeypatch):
    # Another writer may add unmarked records between the read-only check and the stamp.
    path = tmp_path / "race.db"
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE import_records (
                tenant_id TEXT NOT NULL, company TEXT NOT NULL, entity TEXT NOT NULL,
                business_key TEXT NOT NULL, row_json TEXT NOT NULL,
                PRIMARY KEY (tenant_id, company, entity, business_key));
            INSERT INTO import_records VALUES ('tenant-a', 'Synthetic Trading', 'Customer',
                '["customer_code","C1"]', '{"customer_code":"C1"}');
        """)
    conn.close()
    monkeypatch.setattr(SQLiteImportBackend, "_check_key_rules", lambda self: None)
    with pytest.raises(ImportFailure) as exc:
        SQLiteImportBackend(path)
    assert _code(exc) == "IMP-RECOVERY"
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT count(*) FROM import_meta").fetchone() == (0,)
    conn.close()


def test_an_empty_store_gets_the_marker_and_reopens_with_records(tmp_path, monkeypatch):
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    path = tmp_path / "fresh.db"
    session = lambda: {"user_id": "reviewer", "human": True, "tenant_id": "tenant-a",  # noqa: E731
                       "companies": ["Synthetic Trading"], "roles": ["Accounts Manager"]}
    currencies = {COMPANY: "SAR"}
    with SQLiteImportBackend(path, session=session, company_currencies=currencies) as store:
        assert store.conn.execute("SELECT value FROM import_meta WHERE name='key_rules'").fetchone()[0] == KEY_RULES_VERSION
        apply(OpeningImporter(store), batch({"Customer": [{"customer_code": "C1"}]}))
    with SQLiteImportBackend(path, session=session, company_currencies=currencies) as store:
        assert len(store.records(*COMPANY)) == 1


# M2: every Unicode decimal digit (category Nd) in a code folds to ASCII.

@pytest.mark.parametrize("first,twin", [
    ("C12", "C\u06f1\u06f2"),          # Extended Arabic-Indic (Persian, Urdu)
    ("C\u0661\u0662", "C\u06f1\u06f2"),  # Arabic-Indic against Extended Arabic-Indic
    ("C12", "C\u0967\u0968"),          # Devanagari
    ("C12", "C\u0e51\u0e52"),          # Thai
])
def test_decimal_digits_of_any_script_are_code_twins(backend, first, twin):
    assert business_key("Customer", {"customer_code": first}) == business_key("Customer", {"customer_code": twin})
    refuses(OpeningImporter(backend), batch({"Customer": [{"customer_code": first}, {"customer_code": twin}]}),
            "IMP-DUPLICATE")
    assert backend.records(*COMPANY) == []


@pytest.mark.parametrize("code", ["C\u00b9\u00b2", "C\u2460"])  # superscript, circled: not decimal digits
def test_non_decimal_digits_keep_todays_refusal(backend, code):
    refuses(OpeningImporter(backend), batch({"Customer": [{"customer_code": code}]}), "IMP-SCHEMA")


# M3: tests the review found missing.

def test_derived_rate_rounds_a_tie_half_up():
    assert derived_rate(Decimal("4"), Decimal("0.01"), 3, currency_precision=2) == Decimal("0.003")  # half even: 0.002
    assert derived_rate(Decimal("8"), Decimal("0.01"), 4, currency_precision=2) == Decimal("0.0013")  # half even: 0.0012


@pytest.mark.parametrize("value,precision,ok", [
    ("1", 0, True), ("1.0", 0, False), ("1.234", 3, True), ("1.000", 3, True), ("1.2345", 3, False),
])
def test_number_at_currency_precision_zero_and_three(value, precision, ok):
    if ok:
        assert number(value, currency_precision=precision) == Decimal(value)
    else:
        with pytest.raises(ImportFailure) as exc:
            number(value, currency_precision=precision)
        assert _code(exc) == "IMP-PRECISION"


def test_a_36_digit_stock_line_value_reconciles_exactly(backend):
    amount = "1" * 34 + ".00"
    source = stock_batch(amount=amount)
    source["datasets"]["TrialBalance"][0]["debit"] = amount
    source["datasets"]["TrialBalance"][1]["credit"] = amount
    source = batch(source["datasets"])
    preview = OpeningImporter(backend).preview(source)
    assert preview["ok"], preview
    assert preview["totals"]["stock"] == amount


@pytest.mark.parametrize("body", [" " * (MAX_BODY_BYTES + 1), "\u00e9" * (MAX_BODY_BYTES // 2 + 1)])
def test_entry_caps_a_str_body_by_its_utf8_size(body):
    with pytest.raises(ImportFailure) as exc:
        load_batch(body)
    assert _code(exc) == "IMP-LIMIT"


# L1: the entry refuses huge or non-finite numbers and lone surrogates itself.

@pytest.mark.parametrize("body,code", [
    (b'{"a": 1e400}', "IMP-NUMBER"), (b'{"a": -1e400}', "IMP-NUMBER"),
    (b'{"a": ' + b"1" * 61 + b"}", "IMP-NUMBER"), (b'{"a": 0.' + b"1" * 60 + b"}", "IMP-NUMBER"),
    (b'{"a": "\\ud800"}', "IMP-SCHEMA"), (b'{"a": ["x", "\\udfff"]}', "IMP-SCHEMA"),
    ('{"a": "\ud800"}', "IMP-SCHEMA"),
])
def test_entry_refuses_bad_numbers_and_lone_surrogates(body, code):
    with pytest.raises(ImportFailure) as exc:
        load_batch(body)
    assert _code(exc) == code


def test_entry_keeps_ordinary_numbers_and_surrogate_pairs():
    source = load_batch(b'{"i": ' + b"1" * 60 + b', "f": 0.1, "s": "\\ud83d\\ude00"}')
    assert source["i"] == int("1" * 60)
    assert type(source["f"]) is float  # the importer still refuses JSON floats later
    assert source["s"] == "\U0001f600"


# L2: derived_rate refuses bad inputs with a stable code.

@pytest.mark.parametrize("qty,amount", [
    (Decimal("0"), Decimal("1.00")), (Decimal("-1"), Decimal("1.00")), (Decimal("1"), Decimal("-1.00")),
    (3.0, Decimal("1.00")), (Decimal("3"), 1.0), (3, Decimal("1.00")),
    (Decimal("NaN"), Decimal("1.00")), (Decimal("3"), Decimal("Infinity")),
])
def test_derived_rate_refuses_bad_inputs_with_a_stable_code(qty, amount):
    with pytest.raises(ImportFailure) as exc:
        derived_rate(qty, amount, 2, currency_precision=2)
    assert _code(exc) == "IMP-NUMBER"


# Eldon change 1: the booked value qty x rate at currency precision must give the stated value back.

@pytest.mark.parametrize("qty,amount,rate_precision", [
    ("500000", "7500.00", 2),            # rate 0.02 books 10,000.00
    ("1000000000", "123456789.01", 9),   # rate 0.123456789 books 123,456,789.00
    ("3", "200.00", 2),                  # rate 66.67 books 200.01
    ("2", "1.00", 0),                    # rate 1 books 2.00
    ("1000", "0.01", 2),                 # rate 0.00 books 0.00
])
def test_derived_rate_refuses_a_rate_that_does_not_book_the_stated_value(qty, amount, rate_precision):
    with pytest.raises(ImportFailure) as exc:
        derived_rate(Decimal(qty), Decimal(amount), rate_precision, currency_precision=2)
    assert _code(exc) == "IMP-PRECISION"


def test_derived_rate_rounds_a_tie_on_the_booked_line_half_up():
    # 2.5 x rate 0.01 = 0.025 books 0.03 half up (ADR-0033); half even would book 0.02 and refuse.
    assert derived_rate(Decimal("2.5"), Decimal("0.03"), 2, currency_precision=2) == Decimal("0.01")


def test_derived_rate_books_a_36_digit_value_exactly():
    amount = Decimal("1" * 34 + ".00")
    assert derived_rate(Decimal("1"), amount, 2, currency_precision=2) == amount


@pytest.mark.parametrize("precision", [-1, 19, True, "2", None])
def test_derived_rate_refuses_a_bad_currency_precision(precision):
    with pytest.raises(ValueError):
        derived_rate(Decimal("1"), Decimal("1.00"), 2, currency_precision=precision)


# Eldon change 2: a twin is refused before links are matched, naming the list and rows, never a value.

def _refusal(backend, source):
    result = OpeningImporter(backend).preview(source)
    assert not result["ok"]
    error, = result["errors"]
    assert error["code"] == "IMP-DUPLICATE"
    if error["duplicate"]["list"] in {"TrialBalance", "AR", "AP", "Stock"}:  # Eldon D19: two lines, add them up
        assert error["messages"]["en"] == ("Two lines are for the same account, customer, supplier or item. "
                                           "Add them together into one line.")
    else:
        assert error["messages"]["en"] == ("Two records use the same code or name, or differ only in capitals, "
                                           "spaces or digits. Change one of them.")
    return error


def test_a_twin_in_the_batch_names_the_list_and_both_rows_even_with_balances(backend):
    source = batch({
        "Customer": [{"customer_code": "C1"}, {"customer_code": "C7"}, {"customer_code": "c1"}],
        "Account": [{"account_number": "1100", "account_type": "Receivable"},
                    {"account_number": "3000", "account_type": "Other"}],
        "TrialBalance": [{"account": "1100", "account_type": "Receivable", "debit": "5.00", "credit": "0"},
                         {"account": "3000", "account_type": "Other", "debit": "0", "credit": "5.00"}],
        "AR": [{"customer": "C1", "amount": "5.00", "due_date": "2026-03-31"}],
    })
    error = _refusal(backend, source)
    assert error["duplicate"] == {"list": "Customer", "rows": [1, 3]}
    assert "C1" not in json.dumps(error) and "c1" not in json.dumps(error)
    with pytest.raises(ImportFailure) as exc:
        OpeningImporter(backend).apply(source, confirmed_by="reviewer", plan_hash="0" * 64)
    assert _code(exc) == "IMP-DUPLICATE" and exc.value.duplicate == {"list": "Customer", "rows": [1, 3]}
    with pytest.raises(ImportFailure) as exc:
        OpeningImporter(backend).confirm(source, confirmed_by="reviewer", owner_confirmed_distinct=["x"],
                                         plan_hash="0" * 64)
    assert _code(exc) == "IMP-DUPLICATE" and exc.value.duplicate == {"list": "Customer", "rows": [1, 3]}
    assert backend.records(*COMPANY) == []


def test_a_twin_of_a_stored_record_names_its_row_and_says_the_other_is_stored(backend):
    importer = OpeningImporter(backend)
    apply(importer, batch({"Customer": [{"customer_code": "AB-1"}]}, batch_id="m1"))
    error = _refusal(backend, batch({"Customer": [{"customer_code": "C2"}, {"customer_code": "ab-1"}]},
                                    batch_id="m2"))
    assert error["duplicate"] == {"list": "Customer", "rows": [2], "existing": True}


def test_balance_rows_twice_for_one_account_or_party_name_both_rows(backend):
    accounts = [{"account_number": "1100", "account_type": "Receivable"},
                {"account_number": "3000", "account_type": "Other"}]
    tb = [{"account": "3000", "account_type": "Other", "debit": "0", "credit": "5.00"},
          {"account": "1100", "account_type": "Receivable", "debit": "5.00", "credit": "0"}]
    twice = batch({"Account": accounts, "TrialBalance": tb + [dict(tb[0], credit="0")]}, batch_id="tb")
    assert _refusal(backend, twice)["duplicate"] == {"list": "TrialBalance", "rows": [1, 3]}
    ar = [{"customer": "C1", "amount": "2.00", "due_date": "2026-03-31"}, {"customer": "C1", "amount": "3.00", "due_date": "2026-03-31"}]
    lines = batch({"Customer": [{"customer_code": "C1"}], "Account": accounts, "TrialBalance": tb, "AR": ar},
                  batch_id="ar")
    assert _refusal(backend, lines)["duplicate"] == {"list": "AR", "rows": [1, 2]}


def test_a_name_with_a_compatibility_sign_needs_a_code_before_a_balance_can_point_to_it(backend):
    source = batch({
        "Customer": [{"customer_name": "Acme\u2122"}],
        "Account": [{"account_number": "1100", "account_type": "Receivable"},
                    {"account_number": "3000", "account_type": "Other"}],
        "TrialBalance": [{"account": "1100", "account_type": "Receivable", "debit": "5.00", "credit": "0"},
                         {"account": "3000", "account_type": "Other", "debit": "0", "credit": "5.00"}],
        "AR": [{"customer": "Acme\u2122", "amount": "5.00", "due_date": "2026-03-31"}],
    })
    refuses(OpeningImporter(backend), source, "IMP-SCHEMA")


# Eldon change 4: the entry asks who is signed in before it reads the body.

class _Raising:
    def identity(self):
        raise RuntimeError("session store down")


_HUMAN = {"user_id": "reviewer", "human": True, "tenant_id": "tenant-a", "companies": ["Synthetic Trading"],
          "capabilities": ["opening_import"]}


@pytest.mark.parametrize("identity", [
    None, {}, dict(_HUMAN, human=False), dict(_HUMAN, human="yes"), dict(_HUMAN, user_id=""),
    dict(_HUMAN, capabilities=[]), dict(_HUMAN, capabilities="opening_import"), "raise",
])
@pytest.mark.parametrize("stage", ["validate", "preview", "confirm", "apply"])
def test_entry_refuses_without_a_signed_in_human_before_reading_the_body(monkeypatch, identity, stage):
    def never(_body):
        raise AssertionError("body read before the identity check")
    monkeypatch.setattr(entry, "load_batch", never)
    store = _Raising() if identity == "raise" else type("Store", (), {"identity": lambda self: identity})()
    importer = OpeningImporter(store)
    if stage in {"validate", "preview"}:
        assert call(importer, stage, b"{")["errors"][0]["code"] == "IMP-AUTH"
    else:
        with pytest.raises(ImportFailure) as exc:
            call(importer, stage, b"{")
        assert _code(exc) == "IMP-AUTH"


def test_entry_reads_the_body_after_a_signed_in_human(backend):
    assert call(OpeningImporter(backend), "preview", b"{")["errors"][0]["code"] == "IMP-SCHEMA"


# Eldon change 5: two blank hieroglyph signs refused; the new Saudi riyal sign passes.

@pytest.mark.parametrize("sign", ["\U00013441", "\U00013442"])
def test_blank_hieroglyph_signs_are_refused(backend, sign):
    refuses(OpeningImporter(backend), batch({"Item": [{"item_code": "I1", "item_name": "Gift" + sign}]}),
            "IMP-SCHEMA")


def test_the_saudi_riyal_sign_passes_verbatim(backend):
    name = "Gift card 100 \u20c1"
    assert apply(OpeningImporter(backend), batch({"Item": [{"item_code": "I1", "item_name": name}]}))["status"] == "applied"
    stored, = backend.records(*COMPANY)
    assert stored["row"]["item_name"] == name


# Round 2 Low: a read-only store fails closed with a stable code, or opens when already marked.

@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores file modes")
@pytest.mark.parametrize("marked", [False, True])
def test_a_read_only_empty_store_refuses_with_a_code_or_opens_when_marked(tmp_path, marked):
    path = tmp_path / "ro.db"
    SQLiteImportBackend(path).close()
    if not marked:
        with sqlite3.connect(path) as conn:
            conn.execute("DELETE FROM import_meta")
        conn.close()
    os.chmod(path, 0o444)
    if marked:
        SQLiteImportBackend(path).close()
    else:
        with pytest.raises(ImportFailure) as exc:
            SQLiteImportBackend(path)
        assert _code(exc) == "IMP-RECOVERY"


# Fix round 3: only our own refusal hands on where a twin sits; a backend error never does.

class _BackendError(Exception):
    duplicate = {"x": "secret-value"}


@pytest.mark.parametrize("stage", ["confirm", "apply"])
def test_a_backend_error_with_a_duplicate_attribute_never_reaches_the_client(backend, monkeypatch, stage):
    original = backend.transaction

    def explode():
        monkeypatch.setattr(backend, "transaction", original)  # the failure record still writes
        raise _BackendError("secret-value")

    importer = OpeningImporter(backend)
    source = batch({"Customer": [{"customer_code": "C1"}]})
    monkeypatch.setattr(backend, "transaction", explode)
    with pytest.raises(ImportFailure) as exc:
        if stage == "confirm":
            importer.confirm(source, confirmed_by="reviewer", owner_confirmed_distinct=[], plan_hash="0" * 64)
        else:
            importer.apply(source, confirmed_by="reviewer", plan_hash="0" * 64)
    assert _code(exc) == "IMP-WRITE" and exc.value.duplicate is None
    assert "secret-value" not in json.dumps(exc.value.to_dict()) and "secret-value" not in str(exc.value)
    assert backend.transaction == original and backend.records(*COMPANY) == []


# PR #932 fix round 1: Eldon notes D20, D19, D8 from the #922 line-by-line.

# Eldon D20: a price that does not give the stated stock value back is refused at preview, naming the row.

def test_stock_row_whose_price_does_not_give_the_value_back_is_named(backend):
    source = stock_batch(qty="3000000000", amount="100.00")  # 0.000000033 x 3e9 books 99.00
    error = OpeningImporter(backend).preview(source)["errors"][0]
    assert (error["code"], error["where"]) == ("IMP-PRECISION", {"list": "Stock", "rows": [1], "field": "qty"})
    with pytest.raises(ImportFailure) as exc:
        apply_unchecked(backend, source)
    assert exc.value.where == {"list": "Stock", "rows": [1], "field": "qty"}
    assert OpeningImporter(backend).preview(stock_batch(qty="3000000", amount="100.00"))["ok"]


def apply_unchecked(backend, source):
    return OpeningImporter(backend).apply(source, confirmed_by="reviewer", plan_hash="0" * 64)


def test_confirm_and_the_recheck_in_apply_keep_the_named_row(backend, monkeypatch):
    where = {"list": "Stock", "rows": [1], "field": "qty"}
    with pytest.raises(ImportFailure) as exc:
        OpeningImporter(backend).confirm(stock_batch(qty="3000000000"), confirmed_by="reviewer",
                                         owner_confirmed_distinct=[], plan_hash="0" * 64)
    assert (exc.value.code, exc.value.where) == ("IMP-PRECISION", where)
    importer, real, calls = OpeningImporter(backend), OpeningImporter._prepare, []

    def second_check_refuses(self, *args, **kwargs):  # the recheck inside the transaction refuses a row
        calls.append(1)
        if len(calls) == 3:  # preview, the first check of apply, then the recheck
            raise ImportFailure("IMP-PRECISION", where=where)
        return real(self, *args, **kwargs)
    monkeypatch.setattr(OpeningImporter, "_prepare", second_check_refuses)
    with pytest.raises(ImportFailure) as exc:
        apply(importer, stock_batch())
    assert (exc.value.code, exc.value.where) == ("IMP-PRECISION", where)


# Eldon D19: two lines of an opening list are added together, not changed.

@pytest.mark.parametrize("listed,line", [("TrialBalance", True), ("AR", True), ("AP", True), ("Stock", True),
                                         ("Customer", False), ("Account", False)])
def test_twin_lines_of_an_opening_list_get_their_own_text(listed, line):
    messages = ImportFailure("IMP-DUPLICATE", duplicate={"list": listed, "rows": [1, 2]}).to_dict()["messages"]
    assert (messages["en"] == "Two lines are for the same account, customer, supplier or item. "
            "Add them together into one line.") is line
    assert (messages["ar"] == "سطران للحساب أو العميل أو المورد أو الصنف نفسه. اجمعهما في سطر واحد.") is line


# Eldon D8: a store that cannot be written fails closed with IMP-RECOVERY and its connection closed.

@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root ignores file modes")
def test_write_protected_store_without_meta_fails_closed(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE import_records (tenant_id TEXT, company TEXT, entity TEXT, business_key TEXT,"
                " row_json TEXT)")
    old.commit()
    old.close()
    path.chmod(0o444)
    opened = []
    real_connect = sqlite3.connect
    monkeypatch.setattr(backend_module.sqlite3, "connect",
                        lambda *a, **k: opened.append(real_connect(*a, **k)) or opened[-1])
    with pytest.raises(ImportFailure) as exc:
        SQLiteImportBackend(str(path))
    assert exc.value.code == "IMP-RECOVERY"
    with pytest.raises(sqlite3.ProgrammingError):
        opened[0].execute("SELECT 1")  # closed


# PR #932 fix round 2: Eldon 33 and our N2.

PRICE_EN = ("For this stock line the price per piece, worked out from value and quantity, does not give the value back. "
            "Check the quantity, or use a bigger unit.")


def test_stock_price_refusal_has_its_own_sentence(backend):
    error = OpeningImporter(backend).preview(stock_batch(qty="3000000000"))["errors"][0]
    assert (error["code"], error["messages"]["en"]) == ("IMP-PRECISION", PRICE_EN)
    assert error["messages"]["ar"] and error["ar_review"] == "unreviewed_arabic"
    plain = OpeningImporter(backend).preview(stock_batch(amount="100.001"))["errors"][0]
    assert plain["code"] == "IMP-PRECISION" and plain["messages"]["en"] == "An amount exceeds the currency precision."


def test_exact_retry_of_a_stock_batch_posted_before_the_price_check_is_already_applied(backend, monkeypatch):
    from change_engine.importer import validation
    source = stock_batch(qty="3000000000")  # refused at 9 price decimals, passes at 18
    with monkeypatch.context() as before_d20:  # a store written before Eldon D20
        before_d20.setattr(validation, "RATE_PRECISION", 18)
        first = apply(OpeningImporter(backend), source)
    stored = backend.records(*COMPANY)
    importer = OpeningImporter(backend)
    again = importer.apply(stock_batch(qty="3000000000"), confirmed_by="reviewer", plan_hash=first["plan_hash"])
    assert again == {"status": "already_applied", "plan_hash": first["plan_hash"]}
    for who, plan_hash in (("someone", first["plan_hash"]), ("reviewer", "0" * 64)):  # not an exact retry
        with pytest.raises(ImportFailure) as exc:
            importer.apply(stock_batch(qty="3000000000"), confirmed_by=who, plan_hash=plan_hash)
        assert _code(exc) == "IMP-PRECISION"
    for changed, code in ((stock_batch(qty="3000000001"), "IMP-PRECISION"), (stock_batch(), "IMP-CONFLICT")):
        with pytest.raises(ImportFailure) as exc:  # other content under the same batch id: refused as before
            importer.apply(changed, confirmed_by="reviewer", plan_hash=first["plan_hash"])
        assert _code(exc) == code
    assert backend.records(*COMPANY) == stored
