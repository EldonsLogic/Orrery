"""ERP-013 #922 fix round 1: Q-556 marks in names, key-rule marker, decimal digits, entry and rate guards (synthetic)."""
import sqlite3
import unicodedata
from decimal import Decimal

import pytest

from change_engine.importer import ImportFailure, OpeningImporter, SQLiteImportBackend
from change_engine.importer.backend import KEY_RULES_VERSION
from change_engine.importer.entry import MAX_BODY_BYTES, load_batch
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
        "AR": [{"customer": nfc, "amount": "5.00"}],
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
    assert derived_rate(Decimal("4"), Decimal("0.01"), 3) == Decimal("0.003")  # half even would give 0.002
    assert derived_rate(Decimal("2"), Decimal("1.00"), 0) == Decimal("1")      # half even would give 0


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
        derived_rate(qty, amount, 2)
    assert _code(exc) == "IMP-NUMBER"
