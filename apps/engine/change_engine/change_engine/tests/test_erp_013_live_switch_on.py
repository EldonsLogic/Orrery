"""ERP-013 offline: Eldon's points on #952 and #967 that must be closed before the live import is switched on.

#952 M1 to M4 and Lows 1 to 9; #967 (Eldon) M2 (values nobody touched) and M4 (a rename by file). Uses the
stand-in engines of test_erp_013_live_adapter.py and test_erp_013_live_ledgers.py; the bench file proves what
the engine does. Synthetic data only.
"""
from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from change_engine.importer import ImportFailure, OpeningImporter, live_check, live_post, live_schema
from change_engine.importer import live as live_module
from change_engine.importer.engine import OpeningImporter as Engine
from change_engine.importer import entry, validation
from change_engine.importer.errors import MESSAGES
from change_engine.importer.live_check import check_balance_sheet_accounts
from change_engine.importer.validation import MAX_BATCH_ID, business_key, verify_upstream
from change_engine.tests.test_erp_013_live_adapter import (KEPT, OPENING, STAMP, pending, posting_backend,
                                                          posting_engine)
from change_engine.tests.test_erp_013_live_ledgers import (KEY, OURS, ROW, EngineDoc, SQLiteEngine, code_of, live,
                                                           store, updating)
from change_engine.tests.test_erp_013_offline_answers import session_body
from change_engine.tests.test_erp_013_opening_importer import backend, batch  # noqa: F401 (backend is a fixture)
from change_engine.tests.test_erp_013_opening_parts import part

__all__ = ["backend", "live", "store"]  # fixtures of test_erp_013_opening_importer.py and test_erp_013_live_ledgers.py


def stock_batch(qty, **changes):
    return batch({"TrialBalance": [{"account": "1300", "account_type": "Stock", "debit": "10.00", "credit": "0"},
                                   {"account": "3000", "account_type": "Other", "debit": "0", "credit": "10.00"}],
                  "Stock": [{"item_code": "SKU", "warehouse": "W1", "qty": qty, "amount": "10.00"}],
                  "Account": [{"account_number": "1300", "account_type": "Stock"},
                              {"account_number": "3000", "account_type": "Other"}],
                  "Item": [{"item_code": "SKU"}], "Warehouse": [{"warehouse_name": "W1"}]}, **changes)


# -- #952 M1: quantities with more than 2 decimals ------------------------------------------------------------
@pytest.mark.parametrize("qty,refused", [("12.345", True), ("0.001", True), ("12.34", False), ("12.340", False),
                                         ("12", False)])
def test_a_quantity_with_more_than_two_decimals_is_refused_in_the_preview_with_row_and_field(store, qty, refused):
    result = OpeningImporter(store).preview(stock_batch(qty))
    if not refused:
        assert result["ok"], result
        return
    error = result["errors"][0]
    assert (error["code"], error["where"]) == ("IMP-NUMBER", {"list": "Stock", "rows": [1], "field": "qty"})
    assert "price per piece" not in error["messages"]["en"]


def test_a_part_with_a_quantity_of_three_decimals_is_refused_too(store):
    error = code_of(OpeningImporter(store).stage, part({"Stock": [
        {"item_code": "SKU", "warehouse": "W1", "qty": "12.345", "amount": "10.00"}]}, 1, 2))
    assert (error.code, error.where["field"]) == ("IMP-NUMBER", "qty")


# -- #952 M2: income and expense accounts in the trial balance, read in the books before anything is submitted ---
def test_an_income_or_expense_account_in_the_trial_balance_is_refused_before_anything_is_submitted(monkeypatch):
    f = posting_engine()
    f.db.report_types["3000 - Equity"] = "Profit and Loss"
    backend = posting_backend(monkeypatch, f)
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            live_post.post_opening(backend, OPENING, pending())
    shown = exc.value.to_dict()
    assert (exc.value.code, exc.value.where) == ("IMP-OPENING-PNL", {"list": "TrialBalance", "rows": [4],
                                                                     "field": "account"})
    assert f.submitted == [] and "COMMIT" not in f.db.log and "income or expense" in shown["messages"]["en"]
    assert "Profit and Loss" not in json.dumps(shown) and "3000" not in json.dumps(shown)


def test_a_zero_line_on_an_income_account_posts_nothing_and_is_not_refused(monkeypatch):
    f = posting_engine()
    f.db.report_types["9000 - Sales"] = "Profit and Loss"
    rows = pending()
    rows["TrialBalance"].append((5, {"account": "9000", "account_type": "Other", "debit": "0", "credit": "0.00"}))
    backend = posting_backend(monkeypatch, f)
    names = backend._docname
    backend._docname = lambda t, c, target, value: "9000 - Sales" if value == "9000" else names(t, c, target, value)
    assert len(live_post.post_opening(backend, OPENING, rows)) == 4


def test_the_account_read_keeps_only_balance_sheet_accounts_of_this_company():
    engine = SQLiteEngine()
    engine.conn.execute('CREATE TABLE "tabAccount" (name, company, report_type)')
    for name, company, kind in (("A - Co", "Co", "Balance Sheet"), ("P - Co", "Co", "Profit and Loss"),
                                ("B - Other", "Other Co", "Balance Sheet"), ("N - Co", "Co", None)):
        engine.add("tabAccount", name=name, company=company, report_type=kind)
    check_balance_sheet_accounts(engine, "Co", [(1, "A - Co")])
    for account in ("P - Co", "B - Other", "N - Co", "Missing - Co"):  # income, another company, unread, absent
        with pytest.raises(ImportFailure) as exc:
            check_balance_sheet_accounts(engine, "Co", [(1, "A - Co"), (2, account), (3, account)])
        assert exc.value.where == {"list": "TrialBalance", "rows": [2, 3], "field": "account"}


# -- #952 M3: the engine's reason, for the operator only, in a file the rollback cannot take back --------------
@pytest.fixture
def site(tmp_path, live):
    live.frappe.get_site_path = lambda *parts: str(tmp_path.joinpath("site", *parts))
    live.frappe.log_error = lambda *a, **k: pytest.fail("frappe.log_error writes to the database: never used")
    live_module._OPERATOR_LOGS.clear()
    yield tmp_path / "site" / "logs" / live_module.OPERATOR_LOG
    for log in live_module._OPERATOR_LOGS.values():
        for handler in list(log.handlers):
            handler.close()
            log.removeHandler(handler)
    live_module._OPERATOR_LOGS.clear()


def test_an_engine_refusal_is_kept_for_the_operator_in_one_line_and_the_answer_stays_as_it_was(live, site):
    live.begin_batch("b-967", {})

    def refuse():
        raise ValueError("Row 3: Customer Alpha refused\n2026-12-24 00:00:00 FORGED line\r\u2028end")

    with pytest.raises(ImportFailure) as exc:
        with live.transaction():
            live._engine_call({"list": "Customer", "rows": [3]}, refuse)
    assert "ROLLBACK" in live.frappe.db.log
    lines = site.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and "FORGED" in lines[0] and "\\n" in lines[0] and "\\u2028" in lines[0]
    record = json.loads(lines[0].split(" ", 2)[2])
    assert record == {"batch": "b-967", "list": "Customer", "rows": [3], "error": "ValueError",
                      "text": "Row 3: Customer Alpha refused\n2026-12-24 00:00:00 FORGED line\r\u2028end"}
    shown = json.dumps(exc.value.to_dict())
    assert exc.value.code == "IMP-WRITE" and "Alpha" not in shown and "FORGED" not in shown


@pytest.mark.parametrize("error,code", [("PermissionError", "IMP-AUTH"), ("DuplicateEntryError", "IMP-DUPLICATE")])
def test_permission_and_duplicate_refusals_are_kept_for_the_operator_too(live, site, error, code):
    def refuse():
        raise getattr(live.frappe, error)("")

    live.frappe.local.message_log = ['{"message": "Duplicate name Alpha"}']
    assert code_of(live._engine_call, {"list": "Customer", "rows": [2]}, refuse).code == code
    record = json.loads(site.read_text(encoding="utf-8").split(" ", 2)[2])
    assert record["rows"] == [2] and "Duplicate name Alpha" in record["text"]  # empty text: the engine's messages


def test_a_log_that_cannot_be_written_never_changes_the_answer(live):
    live.frappe.get_site_path = lambda *parts: (_ for _ in ()).throw(OSError("disk full"))
    error = code_of(live._engine_call, {"list": "Item", "rows": [1]}, lambda: 1 / 0)
    assert (error.code, error.where) == ("IMP-WRITE", {"list": "Item", "rows": [1], "not_named": ["field"]})


def test_the_batch_id_of_the_log_never_outlives_its_transaction(live):
    live.begin_batch("b1", {"Alpha": {KEY}})
    with live.transaction():
        assert live._batch_id == "b1"
    assert live._batch_id is None and live._same_names == {}


# -- #952 M4 (Q-556): the second of two confirmed customers with one name; #967 Eldon M4: a rename by file --------
def same_name_customers(*names):
    return [{"customer_code": f"C{i}", "customer_name": name} for i, name in enumerate(names, 1)]


def gid(name):
    groups = verify_upstream({"Customer": same_name_customers(name, name)},
                             {"currency": "SAR", "posting_date": "2026-01-01"})
    return next(g["id"] for g in groups if g["rule"] == "same_name")


def test_only_customer_names_the_owner_confirmed_in_one_file_count():
    rows = same_name_customers("Alpha", "Alpha", "Beta", "Beta")
    keys = [business_key("Customer", r) for r in rows]
    plan = {"datasets": {"Customer": rows}, "owner_confirmed_distinct": [gid("Alpha")]}
    assert Engine.__new__(Engine)._confirmed_same_names(plan) == {"Alpha": {keys[0], keys[1]}}
    assert Engine.__new__(Engine)._confirmed_same_names({"datasets": {"Customer": rows}}) == {}


def test_in_parts_only_a_pair_confirmed_inside_one_part_counts():
    rows = same_name_customers("Alpha", "Alpha", "Beta", "Beta")
    engine = Engine.__new__(Engine)
    engine._offsets = {"Customer": [(1, 0), (2, 3)]}  # part 1: rows 1-3, part 2: row 4
    plan = {"parts": ["d1", "d2"], "datasets": {"Customer": rows},
            "part_name_confirmations": [{"part": 1, "groups": [gid("Alpha"), gid("Beta")]},
                                        {"part": 2, "groups": [gid("Beta")]}]}
    assert set(engine._confirmed_same_names(plan)) == {"Alpha"}  # Beta spans two parts: never side by side


def holders(live, entity, field, names, records=None):
    live.frappe.db.answers[f"SELECT name, creation FROM `tab{entity}` WHERE `{field}`=%s"] = [(n, STAMP) for n in names]
    if records is not None:
        records = [[{"engine_json": KEPT, **r} for r in batch_] for batch_ in records]
        live.frappe.db.answers["FROM `ce_import_records`"] = lambda: records.pop(0) if records else []


def test_a_confirmed_customer_whose_twin_is_our_own_record_of_the_group_is_let_in(live):
    first, second = (business_key("Customer", r) for r in same_name_customers("Alpha", "Alpha"))
    live.begin_batch("b1", {"Alpha": {first, second}})
    holders(live, "Customer", "customer_name", ["Alpha"], records=[[{"docname": "Alpha"}]])
    live._equal_names("t", "Co", "Customer", second, {"customer_name": "Alpha"}, ROW)  # no refusal


@pytest.mark.parametrize("case", ["not confirmed", "a holder made by hand", "this row not in the group",
                                  "a third holder", "a supplier", "an item"])
def test_every_other_record_holding_the_name_is_refused(live, case):
    first, second = (business_key("Customer", r) for r in same_name_customers("Alpha", "Alpha"))
    entity, field, names, group, records = "Customer", "customer_name", ["Alpha"], {first, second}, [{"docname": "Alpha"}]
    if case == "not confirmed":
        group = set()
    elif case == "a holder made by hand":
        records = [{"docname": "Alpha (made by hand)"}]
    elif case == "this row not in the group":
        group = {first}
    elif case == "a third holder":
        names = ["Alpha", "Alpha - 1"]
    elif case in ("a supplier", "an item"):
        entity, field = ("Supplier", "supplier_name") if case == "a supplier" else ("Item", "item_code")
    live.begin_batch("b1", {"Alpha": group} if group else {})
    holders(live, entity, field, names, records=[records] * 3)
    error = code_of(live._equal_names, "t", "Co", entity, second, {field: "Alpha"}, ROW)
    assert (error.code, error.where) == ("IMP-DUPLICATE", {**ROW, "field": field})


@pytest.mark.parametrize("entity,field", [("Customer", "customer_name"), ("Supplier", "supplier_name")])
def test_a_file_that_renames_a_party_to_a_name_another_record_holds_is_refused(live, entity, field):
    doc = EngineDoc(name="P-2", updates=[], **{field: "Beta"})
    ours = {f"{entity.lower()}_code": "P2", field: "Beta"}
    key = business_key(entity, ours)
    updating(live, doc, ours=ours)
    holders(live, entity, field, ["P-1"])
    error = code_of(live._write_master, "t_erp013a", "Co", entity, key, {**ours, field: "Alpha"}, ROW)
    assert (error.code, error.where) == ("IMP-DUPLICATE", {**ROW, "field": field}) and doc.updates == []
    assert doc.checked == ["write"]  # refused on the update path, the document read with the caller's rights


def test_a_rename_onto_a_name_only_the_document_itself_holds_is_written(live):
    doc = EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="7", updates=[])
    updating(live, doc)
    holders(live, "Customer", "customer_name", ["CUST-0001"])
    live._write_master("t_erp013a", "Co", "Customer", KEY, {**OURS, "customer_name": "Alpha Trading"}, ROW)
    assert doc.updates == [{"customer_name": "Alpha Trading"}]


def test_a_new_customer_carries_our_code_on_its_card(live):
    live.frappe.db.exists = lambda *a: True
    live.frappe.db.get_single_value = lambda *a: "Default"
    assert live._master_values("Co", "Customer", OURS, ROW)["customer_details"] == "C1"
    assert "customer_details" not in live._master_values("Co", "Customer", {"customer_name": "Cash"}, ROW)


# -- #967 Eldon M2 (and N1): values the engine filled in or spelled its own way are never "by hand" --------------
class InsertedDoc(EngineDoc):
    def insert(self):
        return self


def inserted(live, doc):
    live.frappe.get_doc = lambda values=None, name=None: doc
    live.frappe.db.exists = lambda *a: True
    live.frappe.db.get_single_value = lambda *a: "Default"


def kept_json(live):
    inserts = [v for q, v in live.frappe.db.calls if q.startswith("INSERT INTO `ce_import_records`")]
    updates = [v for q, v in live.frappe.db.calls if q.startswith("UPDATE `ce_import_records`")]
    return json.loads((inserts or updates)[-1][7] if inserts else updates[-1][1])


def test_the_record_keeps_what_the_books_hold_after_the_insert(live):
    doc = InsertedDoc(name="SKU", item_code="SKU", item_name="SKU", item_group="All Item Groups", stock_uom="Nos",
                      updates=[])  # the engine gives the item its code as name (item.py:206-207)
    inserted(live, doc)
    live._write_master("t_erp013a", "Co", "Item", business_key("Item", {"item_code": "SKU"}), {"item_code": "SKU"},
                       {"list": "Item", "rows": [1]})
    assert kept_json(live)["item_name"] == "SKU" and kept_json(live)["item_group"] == "All Item Groups"


@pytest.mark.parametrize("field,ours,kept,now,new", [
    ("item_name", {"item_code": "SKU"}, {"item_name": "SKU"}, "SKU", "Bolt M8"),  # N1: no name, the engine's code
    ("item_group", {"item_code": "SKU", "item_group": "commercial"}, {"item_group": "Commercial"}, "Commercial",
     "Retail"),  # the engine's own spelling of a link (document.py:2567, :2600)
])
def test_a_value_nobody_touched_is_written_when_the_file_changes_it(live, field, ours, kept, now, new):
    doc = EngineDoc(name="SKU", item_code="SKU", updates=[], **{field: now})
    updating(live, doc, ours=ours)
    live.frappe.db.answers["FROM `ce_import_records`"] = [
        {"docname": "SKU", "row_json": json.dumps(ours), "engine_json": json.dumps({**kept, "_creation": STAMP})}]
    live._write_master("t_erp013a", "Co", "Item", business_key("Item", ours), {**ours, field: new},
                       {"list": "Item", "rows": [1]})
    assert doc.updates == [{field: new}]


def test_a_value_set_by_hand_after_our_write_stays_protected_and_only_written_fields_are_renewed(live):
    ours = {**OURS, "customer_group": "Retail"}
    doc = EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="7", customer_group="Hand Group", updates=[])
    updating(live, doc, ours=ours)
    kept = {"customer_name": "Alpha", "tax_id": "7", "customer_group": "Retail", "_creation": STAMP}
    live.frappe.db.answers["FROM `ce_import_records`"] = [
        {"docname": "CUST-0001", "row_json": json.dumps(ours), "engine_json": json.dumps(kept)}]
    error = code_of(live._write_master, "t_erp013a", "Co", "Customer", KEY, {**ours, "customer_group": "Wholesale"},
                    ROW)
    assert (error.code, error.where["field"]) == ("IMP-HAND-CHANGED", "customer_group")
    live._write_master("t_erp013a", "Co", "Customer", KEY, {**ours, "tax_id": "8"}, ROW)
    assert kept_json(live) == {**kept, "tax_id": "8"}  # the hand group is not taken as ours


# -- #952 Lows ---------------------------------------------------------------------------------------------------
def test_low_1_without_the_lock_row_there_is_no_import(live):
    live.frappe.db.answers["FROM `ce_import_lock`"] = []
    with pytest.raises(ImportFailure) as exc:
        with live.transaction():
            pytest.fail("ran without the lock")
    assert exc.value.code == "IMP-RECOVERY" and live.frappe.db.log[-1] == "ROLLBACK"


def test_low_2_opening_invoices_never_get_taxes_added_and_low_5_the_stock_document_has_its_time(monkeypatch):
    f = posting_engine()
    live_post.post_opening(posting_backend(monkeypatch, f), OPENING, pending())
    by_type = {doc.doctype: doc for doc in f.made}
    assert by_type["Sales Invoice"].flags.dont_auto_add_taxes is True
    assert by_type["Purchase Invoice"].flags.dont_auto_add_taxes is True
    assert not vars(by_type["Journal Entry"].flags) and not vars(by_type["Stock Reconciliation"].flags)
    stock = by_type["Stock Reconciliation"]
    assert (stock.posting_date, stock.posting_time, stock.set_posting_time) == ("2026-01-01", "00:00:00", 1)
    journal = by_type["Journal Entry"]  # Low 9: the opening mark of the journal entry
    assert (journal.is_opening, journal.voucher_type, journal.posting_date) == ("Yes", "Opening Entry", "2026-01-01")


@pytest.mark.parametrize("length,refused", [(MAX_BATCH_ID, False), (MAX_BATCH_ID + 1, True)])
def test_low_3_a_batch_id_the_live_store_cannot_keep_is_refused_with_its_field(store, length, refused):
    importer = OpeningImporter(store)
    result = importer.preview(batch(batch_id="b" * length))
    if not refused:
        assert result["ok"], result
        return
    assert (result["errors"][0]["code"], result["errors"][0]["where"]) == ("IMP-LIMIT", {"field": "batch_id"})
    error = code_of(lambda: importer.apply(batch(batch_id="b" * length), confirmed_by="reviewer",
                                           plan_hash="0" * 64))
    assert (error.code, error.where) == ("IMP-LIMIT", {"field": "batch_id"})
    error = code_of(importer.stage, part(stock_batch("1")["datasets"], 1, 2, batch_id="b" * length))
    assert (error.code, error.where) == ("IMP-LIMIT", {"field": "batch_id"})
    assert [r["batch_id"] for r in store.failures("tenant-a")] == [""]  # kept without the id, never a recovery


@pytest.mark.parametrize("entity,field,sent,stored", [("Item", "item_name", "Bolt <script>x</script>", "Bolt "),
                                                      ("Customer", "customer_name", " Alpha", "Alpha")])
def test_low_4_free_text_the_books_store_otherwise_is_refused_with_its_field(live, entity, field, sent, stored):
    row = {"item_code": "SKU", field: sent} if entity == "Item" else {"customer_code": "C1", field: sent}
    doc = InsertedDoc(name="X", updates=[], item_code="SKU", **{field: stored})
    inserted(live, doc)
    error = code_of(live._write_master, "t_erp013a", "Co", entity, business_key(entity, row), row, ROW)
    assert (error.code, error.where) == ("IMP-STORED-DIFFERENT", {**ROW, "field": field})
    assert not [q for q, _ in live.frappe.db.calls if q.startswith("INSERT INTO `ce_import_records`")]


def test_low_4_a_choice_the_books_spell_their_own_way_is_not_refused(live):
    doc = InsertedDoc(name="C", customer_name="Alpha", customer_type="Company", updates=[])
    inserted(live, doc)
    row = {"customer_code": "C1", "customer_name": "Alpha", "customer_type": "company"}
    assert live._write_master("t_erp013a", "Co", "Customer", business_key("Customer", row), row, ROW) == "C"


def test_low_4_an_update_the_books_store_otherwise_is_refused_too(live):
    class Trimming(EngineDoc):
        def update(self, values):
            super().update({k: v.strip() for k, v in values.items()})

    doc = Trimming(name="CUST-0001", customer_name="Alpha", tax_id="7", updates=[])
    updating(live, doc)
    error = code_of(live._write_master, "t_erp013a", "Co", "Customer", KEY, {**OURS, "tax_id": " 8 "}, ROW)
    assert (error.code, error.where["field"]) == ("IMP-STORED-DIFFERENT", "tax_id")


def test_low_6_our_sums_never_round_at_28_digits():
    big = "1234567890123456789012345678.91"  # 30 digits
    rows = [(1, {"account": "1100", "account_type": "Receivable", "debit": big, "credit": "0"}),
            (2, {"account": "1100", "account_type": "Receivable", "debit": "0.01", "credit": "0"}),
            (3, {"account": "3000", "account_type": "Other", "debit": "0", "credit": "1234567890123456789012345678.92"})]
    lines = live_post.journal_lines(rows, lambda a: a, "TEMP")
    assert Decimal(lines[-1]["debit_in_account_currency"]) == Decimal("1234567890123456789012345678.92")
    assert live_post.expected_ledger(rows, lambda a: a, "TEMP")["1100"] == Decimal("1234567890123456789012345678.92")


def test_low_6_a_payment_ledger_a_cent_short_is_refused_at_30_digits():
    from change_engine.importer import live_check

    big = "1234567890123456789012345678.91"  # 30 digits: at 28 the missing cent would round away
    invoices = [("AR", 1, "Sales Invoice", "SI-1", "Customer", "C1", "1100", big),
                ("AR", 2, "Sales Invoice", "SI-2", "Customer", "C1", "1100", "0.01")]
    ledger = [{"voucher_type": "Sales Invoice", "voucher_no": "SI-1", "party_type": "Customer", "party": "C1",
               "account": "1100", "net": big},
              {"voucher_type": "Sales Invoice", "voucher_no": "SI-2", "party_type": "Customer", "party": "C1",
               "account": "1100", "net": "0.00"}]
    f = SimpleNamespace(db=SimpleNamespace(sql=lambda *a, **k: ledger))
    with pytest.raises(ImportFailure) as caught:
        live_check.check_payment_ledger(f, "Co", invoices)
    assert caught.value.code == "IMP-RECONCILE"


# -- #952 Low 9: rules no offline test caught -------------------------------------------------------------------
def test_low_9_cancelled_ledger_rows_of_our_vouchers_never_count(monkeypatch):
    f = posting_engine()
    f.db.gl.append({"company": "Co", "voucher_type": "Sales Invoice", "voucher_no": "SA-001", "is_cancelled": 1,
                    "account": "1100 - Debtors", "debit": Decimal("5.00"), "credit": Decimal(0)})
    assert len(live_post.post_opening(posting_backend(monkeypatch, f), OPENING, pending())) == 4


def test_low_9_every_state_table_has_a_primary_key_and_binary_keys():
    for name, columns in live_schema.TABLES.items():
        assert "PRIMARY KEY" in columns, name
    for column in ("tenant_id", "company", "batch_id", "business_key", "docname", "entity"):
        for name, columns in live_schema.TABLES.items():
            for part in columns.split(","):
                if part.strip().startswith(f"{column} "):
                    assert "utf8mb4_bin" in part or part.strip().startswith(f"{column} {{"), (name, part)
    assert "utf8mb4_bin" in live_schema._ID


def test_low_9_a_new_item_is_a_stock_item(live):
    live.frappe.db.exists = lambda *a: True
    live.frappe.db.get_single_value = lambda *a: "Default"
    assert live._master_values("Co", "Item", {"item_code": "SKU"}, ROW)["is_stock_item"] == 1


def test_low_9_a_master_update_that_never_saves_keeps_nothing_for_search(live):
    doc = EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="7", updates=[])
    updating(live, doc)
    live._write_master("t_erp013a", "Co", "Customer", KEY, dict(OURS), ROW)
    assert live._saved == [] and getattr(doc, "saves", 0) == 0


def test_low_9_then_the_same_part_twice_is_refused(live):
    live.frappe.db.answers["FROM `ce_import_claim_parts`"] = [{"x": 1}]
    error = code_of(lambda: live.stage_part("t", "Co", "b1", {}, 1, 2, "d" * 64, {}, user_id="u"))
    assert error.code == "IMP-CONFLICT"


def test_low_9_then_a_line_names_a_master_in_its_exact_spelling(live):
    live.frappe.db.answers["FROM `ce_import_records`"] = [
        {"docname": "CUST-1", "row_json": json.dumps({"customer_code": "C1", "customer_name": "Alpha"}),
         "engine_json": KEPT}]
    assert live._docname("t", "Co", "Customer", "C1") == "CUST-1"
    assert code_of(live._docname, "t", "Co", "Customer", "c1").code == "IMP-REFERENCE"


def test_low_9_then_two_parent_accounts_of_one_name_are_refused(live):
    live.frappe.db.answers["FROM `tabAccount`"] = [("Equity - CO",), ("Equity - CO2",)]
    error = code_of(live._group_account, "Co", {"parent_account": "Equity"}, ROW)
    assert (error.code, error.where) == ("IMP-REFERENCE", {**ROW, "field": "parent_account"})


def test_low_9_then_opening_invoices_keep_the_exact_total_and_the_journal_keeps_the_source_digest(monkeypatch, live):
    f = posting_engine()
    live_post.post_opening(posting_backend(monkeypatch, f), OPENING, pending())
    assert all(doc.disable_rounded_total == 1 for doc in f.made if doc.doctype.endswith("Invoice"))
    plan = {"tenant_id": "t", "batch_id": "b1", "company": "Co", "source_digest": "d" * 64,
            "pending_plan_hash": None, "master_changes": []}
    live._journal_rows(plan, "h" * 64, "u", {})
    assert any("ce_import_batches" in q and "d" * 64 in v for q, v in live.frappe.db.calls)


def test_low_9_nothing_of_a_refused_transaction_is_kept_for_the_next_one(live):
    live._saved.append(("Customer", "CUST-9"))
    live._posts[("Customer", KEY)] = {"tax_id": "8"}
    with pytest.raises(ImportFailure):
        with live.transaction():
            raise ImportFailure("IMP-RECONCILE")
    assert live._saved == [] and live._posts == {} and live._priors == {}


def test_a_trial_balance_account_missing_at_posting_names_list_row_and_field(monkeypatch):
    f = posting_engine()
    backend = posting_backend(monkeypatch, f)
    names = backend._docname

    def missing(t, c, target, value):
        if value == "3000":
            raise ImportFailure("IMP-REFERENCE")
        return names(t, c, target, value)

    backend._docname = missing
    with pytest.raises(ImportFailure) as exc:
        live_post.post_opening(backend, OPENING, pending())
    assert (exc.value.code, exc.value.where) == ("IMP-REFERENCE", {"list": "TrialBalance", "rows": [4],
                                                                   "field": "account"})
    assert f.submitted == []


def test_the_operator_log_is_a_site_file_never_the_database(live, tmp_path):
    live.frappe.get_site_path = lambda *parts: str(tmp_path.joinpath("s", *parts))
    log = live_module.operator_log(live.frappe)
    assert log.handlers[0].baseFilename == str(tmp_path / "s" / "logs" / "change_engine_import.log")
    assert (log.handlers[0].maxBytes, log.handlers[0].backupCount, log.propagate) == (1_000_000, 10, False)
    for handler in list(log.handlers):
        handler.close()
        log.removeHandler(handler)
    live_module._OPERATOR_LOGS.clear()


def test_the_confirmed_names_reach_the_live_store_before_any_write():
    seen = []

    class Store(SimpleNamespace):
        def begin_batch(self, batch_id, names):
            seen.append(("begin", batch_id, names))

        def write(self, *args):
            seen.append(("write", args[2]))

        def commit_batch(self, *args):
            seen.append(("commit",))

    engine = Engine.__new__(Engine)
    engine.backend = Store()
    rows = same_name_customers("Alpha", "Alpha")
    plan = {"batch_id": "b1", "company": "Co", "datasets": {"Customer": rows}, "owner_confirmed_distinct": [gid("Alpha")],
            "master_changes": [{"entity": "Customer", "key": business_key("Customer", r), "after": r} for r in rows]}
    engine._write("t", plan, "h" * 64, "u")
    assert seen[0] == ("begin", "b1", {"Alpha": {business_key("Customer", r) for r in rows}})
    assert [s[0] for s in seen[1:]] == ["write", "write", "commit"]


# -- #967 (Eldon): M1, M3, M5 and his Lows ----------------------------------------------------------------------
@pytest.mark.parametrize("table,row,found", [
    ("tabStock Entry", {"company": "Co", "docstatus": 0, "is_opening": "Yes"}, True),  # a draft counts
    ("tabStock Entry", {"company": "Co", "docstatus": 1, "is_opening": "No"}, False),
    ("tabStock Entry", {"company": "Other Co", "docstatus": 1, "is_opening": "Yes"}, False),
    ("tabPayment Entry", {"company": "Co", "docstatus": 0, "is_opening": "Yes"}, True),
    ("tabPayment Entry", {"company": "Co", "docstatus": 2, "is_opening": "Yes"}, False),  # cancelled
])
def test_m1_draft_opening_stock_and_payment_entries_hold_the_company_too(table, row, found):
    from change_engine.importer.live_check import hand_opening

    engine = SQLiteEngine()
    engine.add(table, **row)
    assert hand_opening(engine, "Co", lock=True) is found


def test_m3_stock_the_warehouse_held_before_the_opening_has_its_own_reason(monkeypatch):
    from change_engine.tests.test_erp_013_live_ledgers import stock_refusal

    error = stock_refusal(monkeypatch, lambda rows: [{**r, "difference": Decimal("10.00")} if r["item_code"] == "SKU2"
                                                     else r for r in rows])
    assert (error.code, error.where) == ("IMP-STOCK-HELD", {"list": "Stock", "rows": [2], "field": "warehouse"})
    assert "already holds stock of this item" in error.to_dict()["messages"]["en"]


def test_m5_a_stock_line_with_a_quantity_and_the_value_zero_is_refused_in_the_preview(store):
    source = stock_batch("3")
    source["datasets"]["Stock"][0]["amount"] = "0.00"
    error = OpeningImporter(store).preview(source)["errors"][0]
    assert (error["code"], error["where"]) == ("IMP-STOCK-ZERO", {"list": "Stock", "rows": [1], "field": "amount"})


@pytest.mark.parametrize("names", [[], ["Temporary Opening - Co", "Temporary 2 - Co"]])
def test_low_2_a_company_without_exactly_one_temporary_account_is_told_what_is_missing(live, names):
    live.frappe.get_all = lambda *a, **k: names
    error = code_of(live._temporary_account, "Co")
    assert (error.code, error.where) == ("IMP-TEMPORARY-ACCOUNT", {"list": "TrialBalance"})
    assert "temporary opening account" in error.to_dict()["messages"]["en"]


@pytest.mark.parametrize("error", ["QueryDeadlockError", "QueryTimeoutError", "TimestampMismatchError"])
def test_low_5_somebody_saving_at_the_same_moment_is_told_to_try_again(live, error):
    setattr(live.frappe, error, type(error, (Exception,), {}))

    def busy():
        raise getattr(live.frappe, error)("Record has changed since you last opened it")

    shown = code_of(live._engine_call, {"list": "Customer", "rows": [2]}, busy)
    assert (shown.code, shown.where) == ("IMP-BUSY", {"list": "Customer", "rows": [2]})
    assert "Try again" in shown.to_dict()["messages"]["en"]


def test_low_1_the_search_switch_is_put_back_before_the_entries_are_sent(live):
    from change_engine.tests.test_erp_013_live_ledgers import searching

    searching(live)
    seen = []
    live._search_entry = lambda doc: seen.append(live.frappe.local.conf.get("disable_global_search"))
    with live.transaction():
        live._write_master("t_erp013a", "Co", "Customer", KEY, OURS, ROW)
    assert seen == [None]


def test_low_1_our_own_record_is_renewed_after_an_update(live):
    doc = EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="7", updates=[])
    updating(live, doc)
    live._write_master("t_erp013a", "Co", "Customer", KEY, {**OURS, "tax_id": "8"}, ROW)
    update = [v for q, v in live.frappe.db.calls if q.startswith("UPDATE `ce_import_records`")][-1]
    assert json.loads(update[0]) == {**OURS, "tax_id": "8"} and update[2:] == ("t_erp013a", "Co", "Customer",
                                                                                 update[5])


@pytest.mark.parametrize("kind,field", [("AR", "account"), ("Stock", "account")])
def test_low_1_a_missing_control_account_names_its_list_row_and_field(monkeypatch, kind, field):
    f = posting_engine()
    backend = posting_backend(monkeypatch, f)
    names = backend._docname
    rows = pending()
    rows[kind][0][1]["account"] = "GONE"

    def lookup(t, c, target, value):
        if value == "GONE":
            raise ImportFailure("IMP-REFERENCE")
        return names(t, c, target, value)

    backend._docname = lookup
    with pytest.raises(ImportFailure) as exc:
        live_post.post_opening(backend, OPENING, rows)
    assert (exc.value.code, exc.value.where) == ("IMP-REFERENCE", {"list": kind, "rows": [1], "field": field})


def test_low_1_a_ledger_that_differs_only_off_the_approved_accounts_names_no_row(monkeypatch):
    f = posting_engine()
    for account, debit, credit in (("Temporary Opening - Co", "1.00", "0"), ("9999 - Elsewhere", "0", "1.00")):
        f.db.gl.append({"company": "Co", "voucher_type": "Sales Invoice", "voucher_no": "SA-001", "account": account,
                        "debit": Decimal(debit), "credit": Decimal(credit)})
    with pytest.raises(ImportFailure) as exc:
        live_post.post_opening(posting_backend(monkeypatch, f), OPENING, pending())
    assert (exc.value.code, exc.value.where) == ("IMP-RECONCILE", {"list": "TrialBalance",
                                                                   "not_named": ["rows", "field"]})


# -- F1 and F2 of the bench job (README, switch list point 4) ------------------------------------------------------
# F1: stock the warehouse held before the opening was refused by the engine's own check of an opening stock document,
# so the owner got IMP-WRITE without a row. F2: a fraction on a whole-number unit the same way. Both are now read in
# the books before any opening document is made, and refused with a row and a field of their own. The stand-in engine
# refuses at insert as the pinned engine does (Doc.engine_checks), so a missing guard shows as IMP-WRITE.

STOCK_NAMES = {"Account": {"1100": "1100 - Debtors", "2100": "2100 - Creditors", "1300": "1300 - Stock",
                     "3000": "3000 - Equity"},
         "Customer": {"C1": "Buyer One"}, "Supplier": {"S1": "Vendor"},
         "Warehouse": {"Main": "Main - Co", "W1": "W1 - Co", "W2": "W2 - Co"},
         "Item": {"SKU": "SKU", "SKU2": "SKU2"}}


def stock_lines(*stock):
    """The adapter's pending opening with these Stock rows (item, warehouse, qty, amount); the trial balance's stock
    line and its equity offset follow their total."""
    total = sum(float(amount) for *_, amount in stock)
    rows = pending(stock=f"{total:.2f}")
    rows["TrialBalance"][3] = (4, {"account": "3000", "account_type": "Other", "debit": "0",
                                   "credit": f"{20 + total:.2f}"})
    rows["Stock"] = [(i, {"item_code": item, "warehouse": wh, "account": "1300", "qty": qty, "amount": amount})
                     for i, (item, wh, qty, amount) in enumerate(stock, 1)]
    return rows


def run_stock(monkeypatch, rows, *, history=(), whole=()):
    """Post `rows`; return the refusal (or None) and the stand-in engine."""
    f = posting_engine()
    f.db.history = [dict(zip(("item_code", "warehouse", "at", "is_cancelled"), h)) for h in history]
    f.db.whole_units = {item: "Nos" for item in whole}
    backend = posting_backend(monkeypatch, f)
    backend._docname = lambda tenant, company, target, value: STOCK_NAMES[target][value]
    try:
        with backend.transaction():
            live_post.post_opening(backend, OPENING, rows)
    except ImportFailure as exc:
        assert "COMMIT" not in f.db.log and f.db.log[-1] == "ROLLBACK"
        return exc, f
    return None, f


# -- F1: stock the warehouse held before the opening ---------------------------------------------------------------
@pytest.mark.parametrize("history", [
    [("SKU2", "Main - Co", "2025-12-15 10:00:00", 0)],
    # a receipt and an issue back to zero: the engine still refuses on any earlier movement of the pair
    [("SKU2", "Main - Co", "2025-12-15 10:00:00", 0), ("SKU2", "Main - Co", "2025-12-20 10:00:00", 0)],
    [("SKU2", "Main - Co", "2026-01-01 00:00:00", 0)],  # exactly at the opening's time counts
], ids=["held", "back-to-zero", "at-the-opening-time"])
def test_f1_stock_held_before_the_opening_is_refused_with_its_row_before_any_document(monkeypatch, history):
    two = stock_lines(("SKU", "Main", "3", "60.00"), ("SKU2", "Main", "2", "40.00"))
    error, f = run_stock(monkeypatch, two, history=history)
    assert (error.code, error.where) == ("IMP-STOCK-HELD", {"list": "Stock", "rows": [2], "field": "warehouse"})
    assert f.submitted == [] and f.made == [], "refused before any opening document is made"
    assert f.db.log[-2:] == ["SLE BEFORE READ", "ROLLBACK"], "the read, then the rollback: nothing else in between"
    shown = error.to_dict()["messages"]
    assert "already holds stock of this item" in shown["en"] and "before the opening date" in shown["en"]
    assert shown["ar"] and "Main" not in str(error.to_dict())


def test_f1_every_held_row_is_named(monkeypatch):
    history = [("SKU", "Main - Co", "2025-12-15 10:00:00", 0), ("SKU2", "Main - Co", "2025-12-16 10:00:00", 0)]
    error, _ = run_stock(monkeypatch, stock_lines(("SKU", "Main", "3", "60.00"), ("SKU2", "Main", "2", "40.00")),
                         history=history)
    assert error.where == {"list": "Stock", "rows": [1, 2], "field": "warehouse"}


ONE_LINE = (("SKU", "Main", "3", "60.00"),)
CROSS = (("SKU", "W2", "3", "60.00"), ("SKU2", "W1", "2", "40.00"))


def test_f1_the_same_item_in_two_warehouses_holds_only_the_held_row(monkeypatch):
    """#1223 read L1: the query returns the batch's held pairs; only the exact pair filter maps them to rows."""
    rows = stock_lines(("SKU", "W1", "3", "60.00"), ("SKU", "W2", "2", "40.00"))
    error, _ = run_stock(monkeypatch, rows, history=[("SKU", "W1 - Co", "2025-12-15 10:00:00", 0)])
    assert error.where == {"list": "Stock", "rows": [1], "field": "warehouse"}


def test_f1_three_rows_cross_pairs_name_only_the_held_ones(monkeypatch):
    """#1223 read L1: neither "item held" nor "item among held items and warehouse among held warehouses" is a pair."""
    rows = stock_lines(("SKU", "W1", "3", "60.00"), ("SKU", "W2", "2", "40.00"), ("SKU2", "W1", "1", "10.00"))
    error, _ = run_stock(monkeypatch, rows, history=[("SKU", "W2 - Co", "2025-12-15 10:00:00", 0),
                                                     ("SKU2", "W1 - Co", "2025-12-15 10:00:00", 0)])
    assert error.where == {"list": "Stock", "rows": [2, 3], "field": "warehouse"}


@pytest.mark.parametrize("stock,history", [
    (ONE_LINE, [("SKU", "Main - Co", "2026-01-01 09:00:00", 0)]),  # later that day: IMP-STOCK-LATER's case, not this one
    (ONE_LINE, [("SKU", "Main - Co", "2025-12-15 10:00:00", 1)]),  # cancelled
    (CROSS, [("SKU", "W1 - Co", "2025-12-15 10:00:00", 0), ("SKU2", "W2 - Co", "2025-12-15 10:00:00", 0)]),
], ids=["later-that-day", "cancelled", "other-pairs-of-the-same-items-and-warehouses"])
def test_f1_a_later_cancelled_or_other_pair_movement_does_not_hold_the_row(monkeypatch, stock, history):
    error, f = run_stock(monkeypatch, stock_lines(*stock), history=history)
    assert error is None and "Stock Reconciliation" in f.submitted


def test_f1_without_the_guard_the_engine_still_refuses_and_the_answer_names_no_row(monkeypatch):
    """The backstop as it was (finding F1): the engine's own check refuses inside the submit."""
    monkeypatch.setattr(live_post, "stock_held_before", lambda f, cutoff, rows: [])
    error, f = run_stock(monkeypatch, stock_lines(("SKU", "Main", "3", "60.00")),
                   history=[("SKU", "Main - Co", "2025-12-15 10:00:00", 0)])
    assert (error.code, error.where) == ("IMP-WRITE", {"list": "Stock", "not_named": ["rows", "field"]})


# -- F2: a fraction on a whole-number unit -------------------------------------------------------------------------
def test_f2_a_fraction_on_a_whole_number_unit_is_refused_with_its_row_before_any_document(monkeypatch):
    error, f = run_stock(monkeypatch, stock_lines(("SKU", "Main", "3", "60.00"), ("SKU2", "Main", "2.5", "40.00")),
                   whole={"SKU", "SKU2"})
    assert (error.code, error.where) == ("IMP-WHOLE-UNIT", {"list": "Stock", "rows": [2], "field": "qty"})
    assert f.submitted == [] and f.made == [] and "WHOLE UNIT READ" in f.db.log
    shown = error.to_dict()["messages"]
    assert "only whole numbers" in shown["en"] and "unit that allows fractions" in shown["en"] and shown["ar"]


@pytest.mark.parametrize("qty,whole", [("2.5", ()), ("2.00", {"SKU"}), ("2", {"SKU"})],
                         ids=["fraction-on-a-unit-that-allows-it", "two-point-zero-zero", "whole"])
def test_f2_a_fraction_on_another_unit_or_a_whole_quantity_posts(monkeypatch, qty, whole):
    error, f = run_stock(monkeypatch, stock_lines(("SKU", "Main", qty, "60.00")), whole=whole)
    assert error is None and "Stock Reconciliation" in f.submitted


def test_eldon_1223_low_1_one_item_in_two_warehouses_held_in_one_and_a_fraction_on_the_first_line(monkeypatch):
    """#1223, review for Eldon's side (a model's read, review 6574066620), Low 1: the same item in two warehouses. Held in the second only: that row alone is named
    (a read keeping one warehouse per item, or a filter by item only, names the wrong rows). With nothing held, a
    fraction on the first of the two lines of a whole-number item: that row is named (a unit check keeping one line
    per item loses it, and the engine would refuse with no row)."""
    rows = stock_lines(("SKU", "W1", "2.5", "60.00"), ("SKU", "W2", "2", "40.00"))
    for held, row in (("W1 - Co", 1), ("W2 - Co", 2)):  # either warehouse, so neither "first" nor "last" passes
        error, f = run_stock(monkeypatch, rows, history=[("SKU", held, "2025-12-15 10:00:00", 0)], whole={"SKU"})
        assert (error.code, error.where) == ("IMP-STOCK-HELD", {"list": "Stock", "rows": [row], "field": "warehouse"})
    error, f = run_stock(monkeypatch, rows, whole={"SKU"})
    assert (error.code, error.where) == ("IMP-WHOLE-UNIT", {"list": "Stock", "rows": [1], "field": "qty"})
    assert f.made == []


def test_f2_without_the_guard_the_engine_still_refuses_and_the_answer_names_no_row(monkeypatch):
    monkeypatch.setattr(live_post, "whole_unit_fractions", lambda f, rows: [])
    error, _ = run_stock(monkeypatch, stock_lines(("SKU", "Main", "2.5", "60.00")), whole={"SKU"})
    assert (error.code, error.where) == ("IMP-WRITE", {"list": "Stock", "not_named": ["rows", "field"]})


def test_f1_and_f2_read_by_exact_pair_and_by_the_books_unit_only():
    """The reads themselves: exact (item, warehouse) pairs, uncancelled, up to the opening's date and time; the
    item's own stock unit and its whole-number flag."""
    seen = []

    class DB:
        def sql(self, query, values=(), as_dict=False):
            seen.append((" ".join(query.split()), list(values)))
            return []

    f = type("F", (), {"db": DB()})()
    assert live_check.stock_held_before(f, "2026-01-01 00:00:00", [(1, "SKU", "W1"), (2, "SKU2", "W2")]) == []
    query, values = seen[-1]
    assert "is_cancelled=0" in query and "posting_datetime <= %s" in query
    assert "(item_code=%s AND warehouse=%s) OR (item_code=%s AND warehouse=%s)" in query
    assert values == ["2026-01-01 00:00:00", "SKU", "W1", "SKU2", "W2"]
    assert live_check.whole_unit_fractions(f, [(1, "SKU", "2.5")]) == []
    query, values = seen[-1]
    assert "JOIN `tabUOM`" in query and "must_be_whole_number=1" in query and values == ["SKU"]
    assert live_check.stock_held_before(f, "x", []) == [] and live_check.whole_unit_fractions(f, []) == []


def test_the_new_texts_never_name_the_engine_and_have_both_languages():
    for code in ("IMP-WHOLE-UNIT", "IMP-STOCK-HELD"):
        en, ar = MESSAGES[code]
        assert en and ar and not any(w in t.lower() for t in (en, ar) for w in ("frappe", "erpnext"))


# -- switch-on point 6: a due date per opening invoice, never filled in (partner's A, #950 comment 8253059538) ----
def ap_batch(due):
    line = {"supplier": "S1", "account": "2100", "amount": "4.00"}
    if due is not None:
        line["due_date"] = due
    return batch({"Supplier": [{"supplier_code": "S1"}],
                  "Account": [{"account_number": "2100", "account_type": "Payable"},
                              {"account_number": "3000", "account_type": "Other"}],
                  "TrialBalance": [{"account": "2100", "account_type": "Payable", "debit": "0", "credit": "4.00"},
                                   {"account": "3000", "account_type": "Other", "debit": "4.00", "credit": "0"}],
                  "AP": [line]})


def with_ar_due(*dues):
    datasets = batch()["datasets"]  # a fresh copy each call; batch() then reports on the lines as changed
    for line, due in zip(datasets["AR"], dues):
        line.pop("due_date")
        if due is not None:
            line["due_date"] = due
    return batch(datasets)


@pytest.mark.parametrize("due,code", [(None, "IMP-DUE-DATE"), ("", "IMP-DUE-DATE"), ("  ", "IMP-DUE-DATE"),
                                      ("31/03/2026", "IMP-DUE-DATE"), ("2026-3-31", "IMP-DUE-DATE"),
                                      ("2026-02-30", "IMP-DUE-DATE"), ("٢٠٢٦-٠٣-٣١", "IMP-DUE-DATE"),
                                      ("2026-03-31T00:00", "IMP-DUE-DATE"), (20260331, "IMP-DUE-DATE"),
                                      ("20260331", "IMP-DUE-DATE"), ("2026-W14-2", "IMP-DUE-DATE"),
                                      ("2025-12-31", "IMP-DUE-DATE-EARLY")])
def test_point_6_a_customer_line_without_a_usable_due_date_is_refused_with_its_row(store, due, code):
    result = OpeningImporter(store).preview(with_ar_due("2026-03-31", due))
    error = result["errors"][0]
    assert not result["ok"] and (error["code"], error["where"]) == (code, {"list": "AR", "rows": [2],
                                                                           "field": "due_date"})


@pytest.mark.parametrize("due,code", [(None, "IMP-DUE-DATE"), ("2025-12-31", "IMP-DUE-DATE-EARLY")])
def test_point_6_a_supplier_line_is_refused_the_same_way(store, due, code):
    error = OpeningImporter(store).preview(ap_batch(due))["errors"][0]
    assert (error["code"], error["where"]) == (code, {"list": "AP", "rows": [1], "field": "due_date"})


@pytest.mark.parametrize("due", ["2026-01-01", "2026-03-31", "2027-12-31"])
def test_point_6_a_due_date_on_or_after_the_opening_date_is_kept_as_written(store, due):
    result = OpeningImporter(store).preview(with_ar_due(due, due))
    assert result["ok"], result
    assert OpeningImporter(store).preview(ap_batch(due))["ok"]


def test_point_6_a_part_with_a_line_without_a_due_date_is_refused_too(store):
    error = code_of(OpeningImporter(store).stage, part({"AR": [{"customer": "C1", "amount": "1.00"}]}, 1, 2))
    assert (error.code, error.where) == ("IMP-DUE-DATE", {"list": "AR", "rows": [1], "field": "due_date",
                                                           "parts": [1]})


def test_point_6_the_due_date_counts_in_the_fingerprint(store):
    first = OpeningImporter(store).preview(with_ar_due("2026-03-31", "2026-03-31"))["plan_hash"]
    second = OpeningImporter(store).preview(with_ar_due("2026-03-31", "2026-04-30"))["plan_hash"]
    assert first != second


def test_point_6_each_invoice_takes_its_own_line_date(monkeypatch):
    f = posting_engine()
    rows = pending()
    rows["AP"][0][1]["due_date"] = "2026-05-15"
    live_post.post_opening(posting_backend(monkeypatch, f), OPENING, rows)
    sales, purchase = f.made[0], f.made[1]
    assert (sales.due_date, purchase.due_date) == ("2026-03-31", "2026-05-15")
    assert f.db.invoices[("Purchase Invoice", purchase.name)]["due_date"] == "2026-05-15"


@pytest.mark.parametrize("where", ["invoice", "ledger"])
@pytest.mark.parametrize("doctype,kind", [("Sales Invoice", "AR"), ("Purchase Invoice", "AP")])
def test_point_6_a_due_date_the_books_keep_differently_is_refused_with_its_row(monkeypatch, where, doctype, kind):
    f = posting_engine()
    f.due_edit[(where, doctype)] = "2026-01-01"
    error = code_of(live_post.post_opening, posting_backend(monkeypatch, f), OPENING, pending())
    assert (error.code, error.where) == ("IMP-DUE-DATE-KEPT", {"list": kind, "rows": [1], "field": "due_date"})
    en, ar = error.to_dict()["messages"].values()
    assert "due date" in en and "Nothing was posted" in en and "تاريخ استحقاق" in ar and "لم يُرحَّل شيء" in ar


def test_point_6_the_read_back_is_by_this_company_and_live_ledger_rows_only(monkeypatch):
    f = posting_engine()
    f.ple_edit = lambda row: {**row, "delinked": 1}  # no live ledger row is left for the invoice
    error = code_of(live_post.post_opening, posting_backend(monkeypatch, f), OPENING, pending())
    assert error.code == "IMP-RECONCILE"
    seen = []
    f = SimpleNamespace(db=SimpleNamespace(sql=lambda q, v: seen.append((q, v)) or [("2026-03-31",)]))
    live_check.check_due_dates(f, "Co", [("AR", 1, "Sales Invoice", "SI-1", "2026-03-31")])
    (invoice_q, invoice_v), (ledger_q, ledger_v) = seen
    assert "`tabSales Invoice` WHERE name=%s AND company=%s" in invoice_q and invoice_v == ("SI-1", "Co")
    assert "delinked=0" in ledger_q and "company=%s" in ledger_q and ledger_v == ("Co", "Sales Invoice", "SI-1")


def test_point_6_without_the_preview_guard_the_engine_refuses_an_early_date_and_nothing_posts(monkeypatch):
    f = posting_engine()
    rows = pending()
    rows["AR"][0][1]["due_date"] = "2025-12-31"
    with pytest.raises(ImportFailure):
        live_post.post_opening(posting_backend(monkeypatch, f), OPENING, rows)
    assert f.submitted == []


def test_point_6_the_due_date_texts_never_name_the_engine_and_have_both_languages():
    for code in ("IMP-DUE-DATE", "IMP-DUE-DATE-EARLY", "IMP-DUE-DATE-KEPT"):
        en, ar = MESSAGES[code]
        assert en and ar and not any(w in t.lower() for t in (en, ar) for w in ("frappe", "erpnext"))
        assert not any(ch.isdigit() for ch in (en + ar).replace("2026-03-31", ""))  # no amount, no other number


@pytest.mark.parametrize("code", ["IMP-DUE-DATE", "IMP-DUE-DATE-EARLY"])
def test_point_6_both_date_texts_say_gregorian_year_month_day(code):
    en, ar = MESSAGES[code]
    assert "Gregorian" in en and "year-month-day" in en and "ميلادي" in ar and "سنة-شهر-يوم" in ar


def test_point_6_the_arabic_example_date_shows_in_the_order_the_import_takes():
    # In a right-to-left line a bare 2026-03-31 is shown as 31-03-2026, which the import refuses.
    assert "\u20662026-03-31\u2069" in MESSAGES["IMP-DUE-DATE"][1]
    assert "2026-03-31" not in MESSAGES["IMP-DUE-DATE"][1].replace("\u20662026-03-31\u2069", "")


@pytest.mark.parametrize("value", ["1447-09-15", "1446-01-01", "1499-12-30"])
def test_point_6_a_hijri_date_written_year_month_day_is_refused_as_a_date_and_not_as_overdue(value):
    error = code_of(validation.due_date, value, "2026-01-01")
    assert error.code == "IMP-DUE-DATE"


@pytest.mark.parametrize("value", ["2026-03-31 ", " 2026-03-31", "2026-03-31\t", "2026-03-31\n"])
def test_point_6_a_due_date_with_a_space_around_it_is_refused(value):
    assert code_of(validation.due_date, value, "2026-01-01").code == "IMP-DUE-DATE"
    assert validation.due_date("2026-03-31", "2026-01-01") == "2026-03-31"


# -- switch-on point 10: tenant, company and person from the trusted session only (Q-303) ----------------------
def test_point_10_the_entry_fills_tenant_and_company_from_the_session_and_the_person_is_the_signed_in_user(backend):
    importer = OpeningImporter(backend)
    preview = entry.call(importer, "preview", session_body(batch()))
    assert preview["ok"] and preview["plan_hash"] == importer.preview(batch())["plan_hash"]
    assert entry.call(importer, "apply", session_body(batch()), plan_hash=preview["plan_hash"])["status"] == "applied"
    row = backend.conn.execute("SELECT tenant_id, company, confirmed_by FROM import_batches").fetchone()
    assert tuple(row) == ("tenant-a", "Synthetic Trading", "reviewer")


@pytest.mark.parametrize("field,value", [("tenant_id", "tenant-a"), ("company", "Synthetic Trading"),
                                         ("confirmed_by", "reviewer"), ("user_id", "reviewer"),
                                         ("tenant_id", "tenant-b"), ("company", "Other Co")])
def test_point_10_a_body_that_names_a_session_field_is_refused_even_with_the_sessions_own_value(backend, field, value):
    importer = OpeningImporter(backend)
    body = json.dumps({**json.loads(session_body(batch())), field: value}).encode()
    result = entry.call(importer, "preview", body)
    assert (result["errors"][0]["code"], result["errors"][0]["where"]) == ("IMP-SESSION", {"field": field})
    error = code_of(lambda: entry.call(importer, "apply", body, plan_hash="0" * 64))
    assert (error.code, error.where) == ("IMP-SESSION", {"field": field})
    assert backend.conn.execute("SELECT COUNT(*) FROM import_batches").fetchone()[0] == 0


@pytest.mark.parametrize("stage", ["confirm", "apply", "confirm_part", "apply_parts"])
def test_point_10_the_person_who_confirms_is_never_an_argument_even_the_signed_in_one(backend, stage):
    error = code_of(lambda: entry.call(OpeningImporter(backend), stage, session_body(batch()), confirmed_by="reviewer"))
    assert (error.code, error.where) == ("IMP-SESSION", {"field": "confirmed_by"})


@pytest.mark.parametrize("stage,arguments", [("preview", {"plan_hash": "0" * 64}), ("stage", {"part_hash": "0"}),
                                             ("apply", {"owner_confirmed_distinct": []}),
                                             ("apply", {"tenant": "tenant-a"}), ("withdraw_parts", {"user": "x"})])
def test_point_10_an_argument_the_stage_does_not_take_is_refused(backend, stage, arguments):
    def run():
        result = entry.call(OpeningImporter(backend), stage, session_body(batch()), **arguments)
        raise ImportFailure(result["errors"][0]["code"], where=result["errors"][0].get("where"))
    error = code_of(run)
    assert (error.code, error.where) == ("IMP-SCHEMA", None)


@pytest.mark.parametrize("name", ["x" * 5000, "bad\nname", "line\r\nbreak"])
@pytest.mark.parametrize("stage", ["preview", "apply"])
def test_point_10_an_unknown_argument_name_never_comes_back(backend, stage, name):
    """A name the caller sent is never named back (validation.py), whatever its length or characters."""
    if stage == "preview":
        result = entry.call(OpeningImporter(backend), stage, session_body(batch()), **{name: 1})
        (error,) = result["errors"]
        assert error["code"] == "IMP-SCHEMA" and "where" not in error
        assert all(name not in str(v) for v in error["messages"].values())
    else:
        error = code_of(lambda: entry.call(OpeningImporter(backend), stage, session_body(batch()), **{name: 1}))
        assert (error.code, error.where) == ("IMP-SCHEMA", None)
        assert "where" not in error.to_dict()


@pytest.mark.parametrize("companies", [[], ["Synthetic Trading", "Other Co"], "Synthetic Trading", [""], None])
def test_point_10_a_session_without_exactly_one_company_gives_nothing_to_fill_in(backend, companies):
    backend._session = lambda: {"user_id": "reviewer", "human": True, "tenant_id": "tenant-a",
                                "companies": companies, "roles": ["Accounts Manager"]}
    result = entry.call(OpeningImporter(backend), "preview", session_body(batch()))
    assert result["errors"][0]["code"] == "IMP-AUTH"


def test_point_10_a_session_without_a_tenant_is_refused_before_the_body_is_read(backend):
    backend._session = lambda: {"user_id": "reviewer", "human": True, "companies": ["Synthetic Trading"],
                                "roles": ["Accounts Manager"]}
    assert entry.call(OpeningImporter(backend), "preview", b"{")["errors"][0]["code"] == "IMP-AUTH"


def test_point_10_the_session_text_never_names_the_engine_and_has_both_languages():
    en, ar = MESSAGES["IMP-SESSION"]
    assert en and ar and not any(w in t.lower() for t in (en, ar) for w in ("frappe", "erpnext"))
