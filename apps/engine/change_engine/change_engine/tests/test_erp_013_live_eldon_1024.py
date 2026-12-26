"""ERP-013 #1024: Eldon's side's line-by-line (M1, L1 to L5) and our own Medium (item 10) and Lows, offline.

Uses the stand-in engine of test_erp_013_live_adapter.py; nothing here proves engine behaviour (the bench file
does). Synthetic data only.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from change_engine.importer import ImportFailure, live_post, live_schema
from change_engine.importer import live as live_module
from change_engine.importer.engine import OpeningImporter as Engine
from change_engine.importer.errors import MESSAGES, ImportFailure as Failure
from change_engine.importer.live import CREATION, FrappeImportBackend, _stamp
from change_engine.importer.validation import MAX_BATCH_ID, QTY_PLACES, at, business_key
from change_engine.tests.test_erp_013_live_adapter import (KEPT, OPENING, SESSION, STAMP, fake_frappe, pending,
                                                          posting_backend, posting_engine)
from change_engine.tests.test_erp_013_live_ledgers import KEY, OURS, ROW, EngineDoc, RecordingDB, code_of, updating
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
        live.frappe.db.answers["SELECT creation FROM `tab"] = [(OTHER,)]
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
    live.frappe.db.answers["SELECT creation FROM `tab"] = [(OTHER,)]
    error = code_of(live._write_master, "t_erp013a", "Co", entity, business_key(entity, ours), dict(ours), ROW)
    assert (error.code, error.where) == ("IMP-RECORD-CHANGED", {**ROW, "field": field}) and doc.updates == []
    live._reset()
    assert code_of(live._docname, "t", "Co", entity, value).code == "IMP-RECORD-CHANGED"
    reads = {v for q, v in live.frappe.db.calls if q == f"SELECT creation FROM `tab{entity}` WHERE name=%s"}
    assert reads == {("DOC-1",)}


def test_m1_a_file_that_changes_nothing_is_still_refused_on_a_replaced_record(live):
    doc = EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="7", updates=[])
    updating(live, doc)
    live.frappe.db.answers["SELECT creation FROM `tab"] = [(OTHER,)]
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
    live.frappe.db.answers["SELECT creation FROM `tab"] = [] if now is None else [(now,)]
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
    assert reads == [("SELECT creation FROM `tabCustomer` WHERE name=%s FOR UPDATE", ("CUST-1",))]  # once per document


def test_m1_the_insert_keeps_the_creation_read_back_and_the_audit_never_holds_it(live):
    doc = InsertedDoc(name="SKU", item_code="SKU", item_name="SKU", item_group="Default", stock_uom="Default",
                      updates=[], creation="2026-01-01 09:00:00.000001")
    inserted(live, doc)
    live.frappe.db.answers["SELECT creation FROM `tab"] = [(datetime(2026, 1, 1, 9, 0, 0, 1),)]
    live._write_master("t_erp013a", "Co", "Item", business_key("Item", {"item_code": "SKU"}), {"item_code": "SKU"},
                       {"list": "Item", "rows": [1]})
    assert kept_json(live)[CREATION] == STAMP
    assert all(CREATION not in values for values in (*live._priors.values(), *live._posts.values()))


def test_m1_an_insert_whose_creation_cannot_be_read_back_is_refused(live):
    inserted(live, InsertedDoc(name="SKU", item_code="SKU", updates=[]))
    live.frappe.db.answers["SELECT creation FROM `tab"] = []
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

    def __init__(self, meta=None, rows=False, column=False, fail=None):
        self.meta, self.pending = dict(meta or {}), dict(meta or {})
        self.rows, self.column, self.fail, self.log = rows, column, fail, []

    def sql_ddl(self, query):
        self.commit()
        if query.startswith("ALTER"):
            if self.fail == "alter":
                raise RuntimeError("engine text: lost connection")
            self.log.append("ALTER")
            self.column = True

    def sql(self, query, values=()):
        if "FOR UPDATE" in query:
            self.log.append("LOCK")
        if query.startswith("SELECT name, value FROM `ce_import_meta`"):
            return list(self.pending.items())
        if query.startswith("SELECT 1 FROM `ce_import_records`"):
            return [(1,)] if self.rows else []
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
    error = code_of(lambda: live.record_failure("t_erp013a", "b7", "", "IMP-BUSY", user_id="u"))
    assert error.code == "IMP-BUSY"
    line = json.loads(site.read_text().split(" ", 2)[2])
    assert (line["batch"], line["text"]) == ("b7", "failure row not written (IMP-BUSY)")
    engine = Engine.__new__(Engine)
    engine.backend = live
    for first in ("IMP-BUSY", "IMP-RECOVERY", "IMP-WRITE"):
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
