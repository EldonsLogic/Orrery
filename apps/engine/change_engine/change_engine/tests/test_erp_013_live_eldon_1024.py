"""ERP-013 #1024: Eldon's side's line-by-line (M1, L1 to L5) and our own Medium (item 10) and Lows, offline.

Uses the stand-in engine of test_erp_013_live_adapter.py; nothing here proves engine behaviour (the bench file
does). Synthetic data only.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from change_engine.importer import ImportFailure, live_check, live_post, live_schema
from change_engine.importer import live as live_module
from change_engine.importer.engine import OpeningImporter as Engine
from change_engine.importer.errors import MESSAGES, ImportFailure as Failure
from change_engine.importer.live import CREATION, FrappeImportBackend, _stamp
from change_engine.importer.validation import MAX_BATCH_ID, QTY_PLACES, at, business_key, prepare_parts
from change_engine.importer import OpeningImporter
from change_engine.tests.test_erp_013_live_adapter import (CREATION_READ, KEPT, OPENING, SESSION, STAMP, fake_frappe,
                                                          pending, posting_backend, posting_engine)
from change_engine.tests.test_erp_013_live_ledgers import (KEY, OURS, ROW, EngineDoc, RecordingDB, code_of,  # noqa: F401
                                                           store, updating)
from change_engine.tests.test_erp_013_opening_importer import batch
from change_engine.tests.test_erp_013_opening_parts import part
from change_engine.tests.test_erp_013_live_switch_on import InsertedDoc, inserted, kept_json, site  # noqa: F401

OTHER = "2026-03-05 11:00:00.000002"  # the `creation` of another document that now holds our name


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    f = fake_frappe()
    f.db = RecordingDB()
    made = FrappeImportBackend(lambda: dict(SESSION), bench_evidence=True, frappe_module=f)
    f.db.log.clear()
    return made


def record(engine_json=KEPT, docname="CUST-0001"):
    return [{"docname": docname, "row_json": json.dumps(OURS), "engine_json": engine_json}]


# -- M1: our record names the document we made ------------------------------------------------------------------
def test_m1_creation_is_one_exact_text_whatever_way_it_was_read():
    assert _stamp("2026-01-01 09:00:00") == _stamp(datetime(2026, 1, 1, 9)) == "2026-01-01 09:00:00.000000"
    assert _stamp("2026-01-01 09:00:00.000001") == STAMP
    for unreadable in (None, "", "yesterday", 5, datetime(2026, 1, 1, tzinfo=timezone.utc)):
        assert _stamp(unreadable) is None


@pytest.mark.parametrize("case", ["renamed", "deleted", "a new document with our name", "kept without creation",
                                  "kept before layout 2"])
def test_m1_an_update_of_a_record_that_is_no_longer_ours_is_refused_with_list_row_and_field(live, case):
    doc = EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="7", updates=[])
    updating(live, doc)
    live.frappe.DoesNotExistError = type("DoesNotExistError", (Exception,), {})
    if case in ("renamed", "deleted"):  # the engine has no document under our stored name any more
        def gone(*a):
            raise live.frappe.DoesNotExistError("engine text")
        live.frappe.get_doc = gone
    elif case == "a new document with our name":
        live.frappe.db.answers["SELECT creation, name FROM `tab"] = [(OTHER,)]
    else:
        live.frappe.db.answers["FROM `ce_import_records`"] = record(
            json.dumps({"tax_id": "7"}) if case == "kept without creation" else None)
    error = code_of(live._write_master, "t_erp013a", "Co", "Customer", KEY, {**OURS, "tax_id": "8"}, ROW)
    assert (error.code, error.where) == ("IMP-RECORD-CHANGED", {**ROW, "field": "customer_code"})
    assert doc.updates == [] and not getattr(doc, "saves", 0)
    assert not [q for q, _ in live.frappe.db.calls if q.startswith("UPDATE `ce_import_records`")]
    assert "renamed" in error.to_dict()["messages"]["en"] and error.to_dict()["messages"]["ar"]


FIVE = [("Customer", {"customer_code": "C1", "customer_name": "Alpha"}, "customer_code", "C1"),
        ("Supplier", {"supplier_code": "S1", "supplier_name": "Vendor"}, "supplier_code", "S1"),
        ("Item", {"item_code": "SKU"}, "item_code", "SKU"),
        ("Warehouse", {"warehouse_name": "Main"}, "warehouse_name", "Main"),
        ("Account", {"account_number": "1100", "account_name": "Debtors", "account_type": "Other"}, "account_number",
         "1100")]


@pytest.mark.parametrize("entity,ours,field,value", FIVE)
def test_m1_every_kind_of_record_is_checked_on_update_and_in_an_opening_line(live, entity, ours, field, value):
    doc = EngineDoc(name="DOC-1", updates=[])
    updating(live, doc, ours=ours)
    live.frappe.db.answers["SELECT creation, name FROM `tab"] = [(OTHER,)]
    error = code_of(live._write_master, "t_erp013a", "Co", entity, business_key(entity, ours), dict(ours), ROW)
    assert (error.code, error.where) == ("IMP-RECORD-CHANGED", {**ROW, "field": field}) and doc.updates == []
    live._reset()
    assert code_of(live._docname, "t", "Co", entity, value).code == "IMP-RECORD-CHANGED"
    reads = {v for q, v in live.frappe.db.calls if q == f"SELECT creation, name FROM `tab{entity}` WHERE name=%s"}
    assert reads == {("DOC-1",)}


def test_m1_a_file_that_changes_nothing_is_still_refused_on_a_replaced_record(live):
    doc = EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="7", updates=[])
    updating(live, doc)
    live.frappe.db.answers["SELECT creation, name FROM `tab"] = [(OTHER,)]
    assert code_of(live._write_master, "t_erp013a", "Co", "Customer", KEY, dict(OURS), ROW).code == "IMP-RECORD-CHANGED"


def test_m1_the_creation_is_compared_after_the_callers_rights_are_checked(live):
    doc = EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="7", updates=[], refuse=True)
    updating(live, doc)
    assert code_of(live._write_master, "t_erp013a", "Co", "Customer", KEY, dict(OURS), ROW).code == "IMP-AUTH"
    assert not [q for q, _ in live.frappe.db.calls if q.startswith("SELECT creation")]


@pytest.mark.parametrize("now,kept,refused", [(STAMP, KEPT, False), (OTHER, KEPT, True), (None, KEPT, True),
                                              (STAMP, None, True), (STAMP, json.dumps({}), True),
                                              (None, None, True)])  # nothing read and nothing kept never match
def test_m1_an_opening_line_names_our_record_only_while_it_is_the_same_document(live, now, kept, refused):
    live.frappe.db.answers["FROM `ce_import_records`"] = record(kept, docname="CUST-1")
    live.frappe.db.answers["SELECT creation, name FROM `tab"] = [] if now is None else [(now,)]
    if not refused:
        assert live._docname("t", "Co", "Customer", "C1") == "CUST-1"
        return
    error = code_of(live._docname, "t", "Co", "Customer", "C1")
    assert (error.code, error.where) == ("IMP-RECORD-CHANGED", None)  # live_post's docname() adds list, row, field
    placed = at(error, {"list": "AR", "rows": [3], "field": "customer"})
    assert (placed.code, placed.where) == ("IMP-RECORD-CHANGED", {"list": "AR", "rows": [3], "field": "customer"})


def test_m1_inside_the_transaction_the_creation_read_locks_the_document(live):
    live.frappe.db.answers["FROM `ce_import_records`"] = record(docname="CUST-1")
    with live.transaction():
        live._docname("t", "Co", "Customer", "C1")
        live._docname("t", "Co", "Customer", "C1")
    reads = [(q, v) for q, v in live.frappe.db.calls if q.startswith("SELECT creation")]
    assert reads == [("SELECT creation, name FROM `tabCustomer` WHERE name=%s FOR UPDATE", ("CUST-1",))]  # once per document


def test_m1_the_insert_keeps_the_creation_read_back_and_the_audit_never_holds_it(live):
    doc = InsertedDoc(name="SKU", item_code="SKU", item_name="SKU", item_group="Default", stock_uom="Default",
                      updates=[], creation="2026-01-01 09:00:00.000001")
    inserted(live, doc)
    live.frappe.db.answers["SELECT creation, name FROM `tab"] = [(datetime(2026, 1, 1, 9, 0, 0, 1),)]
    live._write_master("t_erp013a", "Co", "Item", business_key("Item", {"item_code": "SKU"}), {"item_code": "SKU"},
                       {"list": "Item", "rows": [1]})
    assert kept_json(live)[CREATION] == STAMP
    assert all(CREATION not in values for values in (*live._priors.values(), *live._posts.values()))


def test_m1_an_insert_whose_creation_cannot_be_read_back_is_refused(live):
    inserted(live, InsertedDoc(name="SKU", item_code="SKU", updates=[]))
    live.frappe.db.answers["SELECT creation, name FROM `tab"] = []
    error = code_of(live._write_master, "t_erp013a", "Co", "Item", "k", {"item_code": "SKU"}, ROW)
    assert error.code == "IMP-WRITE"
    assert not [q for q, _ in live.frappe.db.calls if q.startswith("INSERT INTO `ce_import_records`")]


def test_m1_an_update_keeps_the_creation_with_the_fields_it_renews(live):
    doc = EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="7", updates=[])
    updating(live, doc)
    live._write_master("t_erp013a", "Co", "Customer", KEY, {**OURS, "tax_id": "8"}, ROW)
    assert kept_json(live) == {CREATION: STAMP, "tax_id": "8"}


@pytest.mark.parametrize("holder,kept,refused", [(STAMP, KEPT, False), (OTHER, KEPT, True), (STAMP, None, True),
                                                 (None, None, True)])
def test_m1_a_new_customer_of_our_name_is_never_counted_as_our_own_record(live, holder, kept, refused):
    first, second = (business_key("Customer", {"customer_code": c, "customer_name": "Alpha"}) for c in ("C1", "C2"))
    live.begin_batch("b1", {"Alpha": {first, second}})
    live.frappe.db.answers["SELECT name, creation FROM `tabCustomer`"] = [("Alpha", holder)]
    live.frappe.db.answers["FROM `ce_import_records`"] = [{"docname": "Alpha", "engine_json": kept}]
    if not refused:
        live._equal_names("t", "Co", "Customer", second, {"customer_name": "Alpha"}, ROW)
        return
    error = code_of(live._equal_names, "t", "Co", "Customer", second, {"customer_name": "Alpha"}, ROW)
    assert (error.code, error.where) == ("IMP-DUPLICATE", {**ROW, "field": "customer_name"})


# -- item 10: one step from layout 1 to layout 2 ------------------------------------------------------------------
class SchemaDB:
    """A store with a stamp, rows and the records' columns; DDL commits first, as the engine's (database.py:451-457)."""

    def __init__(self, meta=None, rows=False, column=False, fail=None, on_alter=None):
        self.meta, self.pending = dict(meta or {}), dict(meta or {})
        self.rows, self.column, self.fail, self.log, self.on_alter = rows, column, fail, [], on_alter

    def sql_ddl(self, query):
        self.commit()
        if query.startswith("ALTER"):
            if self.fail == "alter":
                raise RuntimeError("engine text: lost connection")
            self.log.append("ALTER")
            self.column, self.alter = self.on_alter != "adds nothing", query
            if isinstance(self.on_alter, dict):  # another run stamped the store meanwhile
                self.meta = self.pending = dict(self.on_alter)

    def sql(self, query, values=()):
        if "FOR UPDATE" in query:
            self.log.append("LOCK")
        if query.startswith("SELECT name, value FROM `ce_import_meta`"):
            return list(self.pending.items())
        if query.startswith("SELECT 1 FROM"):  # rows=True: records hold rows; a table name: only that table does
            table = query.split("`")[1]
            return [(1,)] if (self.rows is True and table == "ce_import_records") or self.rows == table else []
        if query.startswith("SHOW COLUMNS"):
            return [("engine_json",)] if self.column else []
        if query.startswith(("INSERT INTO `ce_import_meta`", "UPDATE `ce_import_meta`")):
            if self.fail == "stamp":
                raise RuntimeError("engine text: lost connection")
            if query.startswith("INSERT"):
                self.pending[values[0]] = values[1]
            elif self.pending.get("schema") == values[1]:
                self.pending["schema"] = values[0]
            self.log.append("STAMP")
        return []

    def commit(self):
        self.meta = dict(self.pending)

    def rollback(self):
        self.pending = dict(self.meta)
        self.log.append("ROLLBACK")


def migrate(monkeypatch, db):
    monkeypatch.setitem(sys.modules, "frappe", SimpleNamespace(db=db))
    try:
        live_schema.ensure_tables()
    except RuntimeError:
        db.rollback()  # the engine's migrate rolls back what the hook left
        raise


CURRENT = {"schema": "2", "key_rules": "1"}


@pytest.mark.parametrize("meta,rows,column", [({}, False, False), ({"schema": "1", "key_rules": "1"}, False, False),
                                              ({"schema": "1", "key_rules": "1"}, True, False)])
def test_item_10_an_empty_or_filled_store_of_layout_1_is_brought_to_layout_2_once(monkeypatch, meta, rows, column):
    db = SchemaDB(meta, rows, column)
    migrate(monkeypatch, db)
    assert db.meta == CURRENT == live_schema.STORE_VERSIONS and db.column
    assert db.log.count("ALTER") == 1 and db.log[0] == "LOCK" and db.log.index("ALTER") < db.log.index("STAMP")
    assert db.log[db.log.index("STAMP") - 1] == "LOCK"  # stamped behind the lock row, after the column is there
    db.log.clear()
    migrate(monkeypatch, db)  # a second run changes nothing
    assert db.meta == CURRENT and "ALTER" not in db.log and "STAMP" not in db.log


@pytest.mark.parametrize("fail", ["alter", "stamp"])
def test_item_10_a_step_that_fails_half_way_stays_refused_and_the_next_run_finishes_it(monkeypatch, fail):
    db = SchemaDB({"schema": "1", "key_rules": "1"}, rows=True, fail=fail)
    with pytest.raises(RuntimeError):
        migrate(monkeypatch, db)
    assert db.meta == {"schema": "1", "key_rules": "1"}  # still layout 1: every import is refused (IMP-RECOVERY)
    assert db.column == (fail == "stamp")
    db.fail = None
    migrate(monkeypatch, db)
    assert db.meta == CURRENT and db.column


@pytest.mark.parametrize("meta,rows", [({}, True), ({"schema": "0", "key_rules": "1"}, False),
                                       ({"schema": "1", "key_rules": "0"}, False), (CURRENT, True)])
def test_item_10_any_other_store_is_left_as_it_is(monkeypatch, meta, rows):
    db = SchemaDB(meta, rows, column=meta == CURRENT)
    migrate(monkeypatch, db)
    assert db.meta == meta and "ALTER" not in db.log and "STAMP" not in db.log


def test_item_10_and_l3_engine_json_is_the_last_column_the_positional_insert_fills():
    columns = [c.split()[0] for c in live_schema.TABLES["records"].split("PRIMARY KEY")[0].split(",") if c.strip()]
    assert columns == ["tenant_id", "company", "entity", "key_sha", "business_key", "docname", "row_json",
                       "engine_json"]
    assert "engine_json LONGTEXT NULL" in live_schema.TABLES["records"]


# -- our Low and Eldon's addition: both waits for the lock give IMP-BUSY ------------------------------------------
@pytest.mark.parametrize("where", ["lock row", "a locking read inside"])
def test_a_wait_for_the_lock_row_or_a_locking_read_is_imp_busy_after_the_rollback(live, where):
    live.frappe.QueryTimeoutError = type("QueryTimeoutError", (Exception,), {})

    def wait():
        raise live.frappe.QueryTimeoutError("Lock wait timeout exceeded")

    if where == "lock row":
        live.frappe.db.answers["FROM `ce_import_lock`"] = wait
    error = code_of(_inside, live, (lambda: None) if where == "lock row" else wait)
    assert error.code == "IMP-BUSY" and live.frappe.db.log[-1] == "ROLLBACK"


def _inside(live, wait):
    with live.transaction():
        wait()


def test_any_other_raw_error_inside_is_not_called_busy(live):
    with pytest.raises(RuntimeError):
        _inside(live, lambda: (_ for _ in ()).throw(RuntimeError("engine text")))


def test_the_failure_row_that_waits_too_keeps_the_first_answer_and_tells_the_operator(live, site):  # noqa: F811
    live.frappe.QueryTimeoutError = type("QueryTimeoutError", (Exception,), {})

    def wait():
        raise live.frappe.QueryTimeoutError("Lock wait timeout exceeded")

    live.frappe.db.answers["FROM `ce_import_lock`"] = wait
    error = code_of(lambda: live.record_failure("t_erp013a", "b7", "", "IMP-RECONCILE", user_id="u"))
    assert error.code == "IMP-BUSY"
    line = json.loads(site.read_text().split(" ", 2)[2])
    assert (line["batch"], line["text"], line["user"]) == ("b7", "failure row not written (IMP-RECONCILE)", "u")
    engine = Engine.__new__(Engine)
    engine.backend = live
    for first in ("IMP-RECONCILE", "IMP-RECOVERY", "IMP-WRITE"):
        assert engine._record_failure("t_erp013a", "b7", None, first, "u") is None  # the caller's code stands


def test_any_other_failure_of_the_failure_row_stays_recovery():
    engine = Engine.__new__(Engine)
    for raised in (Failure("IMP-WRITE"), RuntimeError("engine text")):
        engine.backend = SimpleNamespace(record_failure=lambda *a, raised=raised, **k: (_ for _ in ()).throw(raised))
        assert code_of(engine._record_failure, "t", "b", None, "IMP-BUSY", "u").code == "IMP-RECOVERY"


# -- Eldon L1: sentences that show a way out ----------------------------------------------------------------------
def test_l1_a_quantity_and_a_batch_number_say_their_rule():
    qty = Failure("IMP-NUMBER", where={"list": "Stock", "rows": [1], "field": "qty"}).to_dict()["messages"]
    assert f"at most {QTY_PLACES} decimal places" in qty["en"] and QTY_PLACES == 2 and qty["ar"]
    assert Failure("IMP-NUMBER", where={"field": "debit"}).to_dict()["messages"]["en"] == MESSAGES["IMP-NUMBER"][0]
    batch_id = Failure("IMP-LIMIT", where={"field": "batch_id"}).to_dict()["messages"]
    assert f"at most {MAX_BATCH_ID} characters" in batch_id["en"] and MAX_BATCH_ID == 140 and "140" in batch_id["ar"]
    assert Failure("IMP-LIMIT", where={"list": "AR"}).to_dict()["messages"]["en"] == MESSAGES["IMP-LIMIT"][0]


def test_l1_stock_and_income_refusals_name_a_next_step_that_works():
    later, held, pnl = (MESSAGES[c] for c in ("IMP-STOCK-LATER", "IMP-STOCK-HELD", "IMP-OPENING-PNL"))
    assert "opening date after" not in later[0] and "Cancel those movements" in later[0]
    assert "let the revaluation finish" in later[0]
    assert "leave this line out" not in held[0] and "take this line out and correct the stock in the trial balance" in held[0]
    assert "Ask us before going on" in pnl[0] and "الميزانية العمومية" in pnl[1]


def test_l1_l2_m1_new_texts_never_name_the_engine():
    for code in ("IMP-RECORD-CHANGED", "IMP-TEMPORARY-LINE", "IMP-STOCK-LATER", "IMP-STOCK-HELD", "IMP-OPENING-PNL"):
        assert not any(word in text.lower() for text in MESSAGES[code] for word in ("frappe", "erpnext"))


# -- Eldon L2: a trial balance line on the temporary opening account ------------------------------------------------
def test_l2_a_trial_balance_line_on_the_temporary_account_is_refused_before_anything_is_submitted(monkeypatch):
    f = posting_engine()
    f.get_all = lambda *a, **k: ["3000 - Equity"]  # the only temporary account is itself in the trial balance
    backend = posting_backend(monkeypatch, f)
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            live_post.post_opening(backend, OPENING, pending())
    assert (exc.value.code, exc.value.where) == ("IMP-TEMPORARY-LINE",
                                                 {"list": "TrialBalance", "rows": [4], "field": "account"})
    assert f.submitted == [] and "COMMIT" not in f.db.log


# -- Eldon L3: five rules where no test turned red ------------------------------------------------------------------
def test_l3_row_numbers_start_at_1_per_list(live):
    for _ in range(2):
        live.write("t", "Co", "AR", "k", {"customer": "C1"})
    live.write("t", "Co", "AP", "k", {"supplier": "S1"})
    assert [i for i, _ in live._pending["AR"]] == [1, 2] and [i for i, _ in live._pending["AP"]] == [1]


def test_l3_one_batch_per_id_and_one_opening_per_company():
    assert "PRIMARY KEY (tenant_id, batch_id)" in live_schema.TABLES["batches"]
    assert live_schema.TABLES["openings"].endswith("PRIMARY KEY (tenant_id, company)")


def test_l3_the_update_names_the_record_by_tenant_company_entity_and_the_sha256_of_its_key(live):
    updating(live, EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="7", updates=[]))
    live._write_master("t_erp013a", "Co", "Customer", KEY, {**OURS, "tax_id": "8"}, ROW)
    update = [v for q, v in live.frappe.db.calls if q.startswith("UPDATE `ce_import_records`")][-1]
    assert update[2:] == ("t_erp013a", "Co", "Customer", hashlib.sha256(KEY.encode("utf-8")).hexdigest())


@pytest.mark.parametrize("entity,field", [("Customer", "customer_name"), ("Supplier", "supplier_name"),
                                          ("Customer", "tax_id"), ("Item", "item_code"), ("Item", "item_name"),
                                          ("Warehouse", "warehouse_name"), ("Account", "account_number"),
                                          ("Account", "account_name")])
def test_l3_every_name_and_code_the_books_store_otherwise_is_refused(entity, field):
    engine_field = live_module.FIELDS[entity][field][0]
    doc = EngineDoc(**{engine_field: "Alpha"})
    error = code_of(FrappeImportBackend._kept_as_sent, entity, doc, {engine_field: " Alpha"}, ROW)
    assert (error.code, error.where) == ("IMP-STORED-DIFFERENT", {**ROW, "field": field})


# -- #1024 second read (Eldon's N1 to N4, our fix-check Lows) and #967 Eldon Low 3 ----------------------------------
CAPITALS = [(entity, ours, field, value, name) for (entity, ours, field, value), name in
            zip(FIVE, ("Alpha", "Vendor", "Sku", "Main - Co", "1100 - Debtors"))]


@pytest.mark.parametrize("entity,ours,field,value,name", CAPITALS)
def test_n1_a_rename_that_changes_only_capitals_is_refused_as_a_changed_record(live, entity, ours, field, value, name):
    doc = EngineDoc(name=name, updates=[])
    updating(live, doc, ours=ours)
    live.frappe.db.answers[CREATION_READ] = [(STAMP, name.upper())]  # the books find it regardless of capitals
    error = code_of(live._write_master, "t_erp013a", "Co", entity, business_key(entity, ours), dict(ours), ROW)
    assert (error.code, error.where) == ("IMP-RECORD-CHANGED", {**ROW, "field": field}) and doc.updates == []
    live._reset()
    assert code_of(live._docname, "t", "Co", entity, value).code == "IMP-RECORD-CHANGED"
    live._reset()
    live.frappe.db.answers[CREATION_READ] = [(STAMP, name)]  # written as before: the same record
    assert live._docname("t", "Co", entity, value) == name


def test_n1_in_an_opening_the_reason_is_the_changed_record_not_income_or_expense(monkeypatch):
    f = posting_engine()
    backend = posting_backend(monkeypatch, f)
    del backend._docname  # the real lookup of our records
    f.db.answers["FROM `ce_import_records`"] = [{"docname": "1100 - Debtors", "engine_json": KEPT,
                                                 "row_json": json.dumps({"account_number": "1100"})}]
    f.db.answers[CREATION_READ] = [(STAMP, "1100 - DEBTORS")]
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            live_post.post_opening(backend, OPENING, pending())
    assert (exc.value.code, exc.value.where) == ("IMP-RECORD-CHANGED",
                                                 {"list": "TrialBalance", "rows": [1], "field": "account"})
    assert f.submitted == []


def test_n2_the_sentence_names_the_way_out_for_a_deleted_record_and_fits_a_row_kept_without_creation():
    en, ar = MESSAGES["IMP-RECORD-CHANGED"]
    assert "capitals included" in en and "give it a new code in the file (a warehouse: a new name)" in en
    assert "kept by an older version of the import" in en and "Otherwise ask us" in en
    assert "رمزًا جديدًا" in ar and "نسخة أقدم" in ar and "الأحرف الكبيرة" in ar


def test_n3_after_imp_busy_no_failure_row_is_tried_and_the_operator_log_has_the_line(live, site):  # noqa: F811
    live.frappe.db.calls.clear()  # the store version read of the construction
    assert live.record_failure("t_erp013a", "b7", "", "IMP-BUSY", user_id="u") is None
    assert live.frappe.db.calls == []  # no lock row, no failure row: no second wait
    line = json.loads(site.read_text().split(" ", 2)[2])
    assert (line["batch"], line["text"], line["error"]) == ("b7", "busy: failure row not tried", "ImportFailure")
    engine = Engine.__new__(Engine)
    engine.backend = live
    assert engine._record_failure("t_erp013a", "b8", None, "IMP-BUSY", "u") is None and live.frappe.db.calls == []


def test_n4_the_creations_read_in_one_transaction_are_forgotten_before_the_next(live):
    live.frappe.db.answers["FROM `ce_import_records`"] = record(docname="CUST-1")
    with live.transaction():
        assert live._docname("t", "Co", "Customer", "C1") == "CUST-1"
    live.frappe.db.answers[CREATION_READ] = [(OTHER,)]  # replaced between the two imports
    with pytest.raises(ImportFailure) as exc:
        with live.transaction():
            live._docname("t", "Co", "Customer", "C1")
    assert exc.value.code == "IMP-RECORD-CHANGED"


def test_fix_check_lows_nothing_to_do_lets_go_of_the_lock_row_and_the_column_is_the_tables_own(monkeypatch):
    db = SchemaDB(CURRENT, rows=True, column=True)
    migrate(monkeypatch, db)
    assert db.log == ["LOCK", "ROLLBACK"]  # the lock row is not left to the caller's commit
    db = SchemaDB({"schema": "1", "key_rules": "1"}, rows=True)
    migrate(monkeypatch, db)
    assert db.alter == f"ALTER TABLE `ce_import_records` ADD COLUMN IF NOT EXISTS {live_schema.ENGINE_JSON}"
    assert live_schema.ENGINE_JSON == "engine_json LONGTEXT NULL" and live_schema.ENGINE_JSON in live_schema.TABLES[
        "records"]


def test_fix_check_gaps_rows_in_any_state_table_count_and_the_stamp_and_column_are_read_again(monkeypatch):
    db = SchemaDB({}, rows="ce_import_batches")
    migrate(monkeypatch, db)
    assert db.meta == {} and "ALTER" not in db.log and "STAMP" not in db.log  # an unstamped store with rows
    for change in ({"schema": "9", "key_rules": "1"}, "adds nothing"):
        db = SchemaDB({"schema": "1", "key_rules": "1"}, rows=True, on_alter=change)
        migrate(monkeypatch, db)
        assert "STAMP" not in db.log and db.log[-1] == "ROLLBACK"


DEBTORS = {"Account": [{"account_name": "Debtors", "account_type": "Receivable"},
                       {"account_number": "9000", "account_name": "Debtors", "account_type": "Other"},
                       {"account_number": "3000", "account_type": "Other"}],
           "Customer": [{"customer_code": "C1", "customer_name": "Buyer"}],
           "TrialBalance": [{"account": "3000", "account_type": "Other", "debit": "0", "credit": "2.00"},
                            {"account": "Debtors", "account_type": "Receivable", "debit": "2.00", "credit": "0"}],
           "AR": [{"customer": "C1", "amount": "2.00", "due_date": "2026-03-31"}]}  # no account: the one receivable account is filled in


def test_967_low_3_the_preview_note_is_only_for_an_account_the_file_gave(store):
    shown = OpeningImporter(store).preview(batch(DEBTORS))
    assert [n["where"] for n in shown.get("notes", [])] == [{"list": "TrialBalance", "rows": [2], "field": "account"}]
    parts = [part({k: DEBTORS[k] for k in ("Account", "Customer", "TrialBalance")}, 1, 2), part({"AR": DEBTORS["AR"]}, 2, 2)]
    plan, result = prepare_parts(parts, 10_000, lambda e, k: None, lambda t, c: "SAR")
    assert [n["where"] for n in result["notes"]] == [{"list": "TrialBalance", "rows": [2], "field": "account",
                                                      "parts": [1]}]
    assert "notes" not in plan and plan["datasets"]["AR"][0]["account"] == "Debtors"  # the hashed plan as before


def test_967_low_1_an_open_amount_on_a_party_without_an_approved_line_is_refused(monkeypatch):
    f = posting_engine()  # our own lines are right; one more open amount on our invoice names a stranger
    f.db.ple.append({"company": "Co", "voucher_type": "Sales Invoice", "voucher_no": "SA-001", "party_type": "Customer",
                     "party": "Stranger", "account": "1100 - Debtors", "delinked": 0, "amount": Decimal("0.01")})
    with pytest.raises(ImportFailure) as exc:
        live_post.post_opening(posting_backend(monkeypatch, f), OPENING, pending())
    assert (exc.value.code, exc.value.where) == ("IMP-RECONCILE", {"list": "AR", "rows": [1], "field": "amount"})


def test_967_low_1_an_open_amount_no_approved_line_names_says_it_names_no_row_or_field():
    f = SimpleNamespace(db=SimpleNamespace(sql=lambda *a, **k: [
        {"voucher_type": "Sales Invoice", "voucher_no": "SA-001", "party_type": "Customer", "party": "Buyer One",
         "account": "1100 - Debtors", "net": "60.00"},
        {"voucher_type": "Sales Invoice", "voucher_no": "SA-009", "party_type": "Customer", "party": "Stranger",
         "account": "1100 - Debtors", "net": "0.01"}]))
    invoices = [("AR", 1, "Sales Invoice", "SA-001", "Customer", "Buyer One", "1100 - Debtors", "60.00")]
    error = code_of(live_check.check_payment_ledger, f, "Co", invoices)
    assert (error.code, error.where) == ("IMP-RECONCILE", {"list": "AR", "not_named": ["rows", "field"]})


# -- #1045 round 1 Lows ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ours,read_back,same", [
    ("Cafe", "Caf\u00e9", False),  # the books match accents too: a rename that only adds one is refused
    ("Caf\u00e9", "Cafe\u0301", False),  # composed in ours, decomposed in the books: not the same text
    ("Cafe\u0301", "Caf\u00e9", False),
    ("\u0645\u0624\u0633\u0633\u0629 \u0627\u0644\u0646\u0648\u0631", "\u0645\u0624\u0633\u0633\u0629 "
     "\u0627\u0644\u0646\u0648\u0631", True)])  # an honest Arabic name, read back as written, is ours
def test_1045_l1_the_name_read_back_must_equal_ours_in_accents_and_letter_form(live, ours, read_back, same):
    live.frappe.db.answers["FROM `ce_import_records`"] = record(docname=ours)
    live.frappe.db.answers[CREATION_READ] = [(STAMP, read_back)]
    if same:
        assert live._docname("t", "Co", "Customer", "C1") == ours
    else:
        assert code_of(live._docname, "t", "Co", "Customer", "C1").code == "IMP-RECORD-CHANGED"


def test_1045_l2_our_customer_renamed_in_capitals_whose_name_is_held_gives_the_changed_record(live):
    first, second = (business_key("Customer", {"customer_code": c, "customer_name": "Alpha"}) for c in ("C1", "C2"))
    live.begin_batch("b1", {"Alpha": {first, second}})
    live.frappe.db.answers["SELECT name, creation FROM `tabCustomer`"] = [("ALPHA", STAMP)]
    live.frappe.db.answers["FROM `ce_import_records`"] = [{"docname": "Alpha", "engine_json": KEPT}]
    error = code_of(live._equal_names, "t", "Co", "Customer", second, {"customer_name": "Alpha"}, ROW)
    assert (error.code, error.where) == ("IMP-RECORD-CHANGED", {**ROW, "field": "customer_name"})


def test_1045_l3_the_busy_line_names_the_user_and_imp_recovery_still_gets_its_failure_row(live, site):  # noqa: F811
    assert live.record_failure("t_erp013a", "b7", "", "IMP-BUSY", user_id="u1") is None
    line = json.loads(site.read_text().split(" ", 2)[2])
    assert (line["batch"], line["user"]) == ("b7", "u1") and set(line) == {"batch", "error", "list", "rows", "text",
                                                                          "user"}
    live.frappe.db.calls.clear()
    live.record_failure("t_erp013a", "b8", "", "IMP-RECOVERY", user_id="u1")
    rows = [v for q, v in live.frappe.db.calls if q.lstrip().startswith("INSERT INTO `ce_import_failures`")]
    assert rows == [("t_erp013a", "b8", "", "IMP-RECOVERY", "u1")]
