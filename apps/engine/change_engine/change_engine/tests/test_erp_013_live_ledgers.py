"""ERP-013 slice B2 offline: the live import closes its open gaps before switch-on (items 1 to 8 of the brief).

Uses the stand-in engine of test_erp_013_live_adapter.py; nothing here proves engine behaviour (the bench file
does). Synthetic data only.
"""
from __future__ import annotations

import json
import sys
from decimal import Decimal
from types import SimpleNamespace

import pytest

from change_engine.importer import ImportFailure, OpeningImporter, SQLiteImportBackend, live_check, live_post
from change_engine.importer import backend as backend_module
from change_engine.importer import live_schema
from change_engine.importer.live import FrappeImportBackend
from change_engine.importer.validation import business_key, name_routes, prepare_parts, stage_part
from change_engine.tests.test_erp_013_live_adapter import (OPENING, SESSION, FakeDB, fake_frappe, pending,
                                                          posting_backend, posting_engine)
from change_engine.tests.test_erp_013_opening_importer import batch
from change_engine.tests.test_erp_013_opening_parts import part


class RecordingDB(FakeDB):
    """FakeDB that also keeps the values of every statement."""

    def __init__(self):
        super().__init__()
        self.calls = []

    def sql(self, query, values=(), as_dict=False):
        self.calls.append((" ".join(query.split()), tuple(values)))
        return super().sql(query, values, as_dict)


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    f = fake_frappe()
    f.db = RecordingDB()
    made = FrappeImportBackend(lambda: dict(SESSION), bench_evidence=True, frappe_module=f)
    f.db.log.clear()
    return made


def code_of(fn, *args):
    with pytest.raises(ImportFailure) as exc:
        fn(*args)
    return exc.value


# -- item 1: item-and-warehouse repost rows without a voucher number -------------------------------------
@pytest.mark.parametrize("status,refused", [("Queued", True), ("In Progress", True), ("Failed", True),
                                            ("Completed", False), ("Skipped", False)])
def test_a_repost_row_for_an_item_and_warehouse_of_this_opening_refuses_the_whole_opening(monkeypatch, status,
                                                                                         refused):
    f = posting_engine()
    f.db.item_reposts.append(("SKU", "Main - Co", status))
    backend = posting_backend(monkeypatch, f)
    if not refused:
        assert len(live_post.post_opening(backend, OPENING, pending())) == 4
        return
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            live_post.post_opening(backend, OPENING, pending())
    assert (exc.value.code, exc.value.where) == ("IMP-STOCK-LATER", {"list": "Stock", "rows": [1]})
    assert "COMMIT" not in f.db.log and "Journal Entry" not in f.submitted


def test_the_repost_check_reads_the_pairs_of_this_stock_document_only():
    seen = []
    f = SimpleNamespace(db=SimpleNamespace(sql=lambda q, v, as_dict=False: seen.append((q, v)) or []))
    live_check.check_item_reposts(f, ("Stock Reconciliation", "ST-001"), {})
    query, values = seen[0]
    assert values == ("Stock Reconciliation", "ST-001") and "sle.voucher_no=%s" in query
    assert "riv.based_on='Item and Warehouse'" in query and "riv.voucher_no" not in query


# -- item 2: the payment ledger per party -----------------------------------------------------------------
def two_buyers():
    rows = pending()
    rows["AR"] = [(1, {"customer": "C1", "account": "1100", "amount": "25.00", "posting_date": "2026-01-01",
                       "currency": "SAR"}),
                  (2, {"customer": "C2", "account": "1100", "amount": "35.00", "posting_date": "2026-01-01",
                       "currency": "SAR"})]
    return rows


def buyers_backend(monkeypatch, f):
    backend = posting_backend(monkeypatch, f)
    names = backend._docname
    backend._docname = lambda t, c, target, value: "Buyer Two" if value == "C2" else names(t, c, target, value)
    return backend


def test_an_amount_moved_between_two_parties_on_one_account_is_refused_with_its_row(monkeypatch):
    """The general ledger per account still matches; only the payment ledger per party sees it."""
    f = posting_engine()

    def move(row):
        if row["voucher_no"] == "SA-002":
            row["party"] = "Buyer One"
        return row

    f.ple_edit = move
    backend = buyers_backend(monkeypatch, f)
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            live_post.post_opening(backend, OPENING, two_buyers())
    assert (exc.value.code, exc.value.where) == ("IMP-RECONCILE", {"list": "AR", "rows": [1, 2], "field": "amount"})
    assert "COMMIT" not in f.db.log
    assert len(live_post.post_opening(buyers_backend(monkeypatch, posting_engine()), OPENING, two_buyers())) == 5


@pytest.mark.parametrize("doctype,where", [("Sales Invoice", {"list": "AR", "rows": [1], "field": "amount"}),
                                           ("Purchase Invoice", {"list": "AP", "rows": [1], "field": "amount"})])
def test_a_payment_ledger_off_by_a_cent_names_the_list_and_party_row(monkeypatch, doctype, where):
    f = posting_engine()
    f.ple_skew[doctype] = Decimal("0.01")
    with pytest.raises(ImportFailure) as exc:
        live_post.post_opening(posting_backend(monkeypatch, f), OPENING, pending())
    assert (exc.value.code, exc.value.where) == ("IMP-RECONCILE", where)
    assert "Buyer" not in json.dumps(exc.value.to_dict()) and "tab" not in json.dumps(exc.value.to_dict())


def test_delinked_and_other_vouchers_payment_rows_never_count(monkeypatch):
    f = posting_engine()
    f.db.ple.append({"company": "Co", "voucher_type": "Sales Invoice", "voucher_no": "SA-001", "party_type": "Customer",
                     "party": "Buyer One", "account": "1100 - Debtors", "delinked": 1, "amount": Decimal("9")})
    f.db.ple.append({"company": "Other Co", "voucher_type": "Sales Invoice", "voucher_no": "SA-001",
                     "party_type": "Customer", "party": "Buyer One", "account": "1100 - Debtors", "delinked": 0,
                     "amount": Decimal("9")})
    assert len(live_post.post_opening(posting_backend(monkeypatch, f), OPENING, pending())) == 4


# -- item 3: a field and a row, or an honest "not named" -------------------------------------------------
@pytest.mark.parametrize("doctype,listed", [("Stock Reconciliation", "Stock"), ("Journal Entry", "TrialBalance")])
def test_an_engine_refusal_of_a_whole_document_says_it_names_no_row_or_field(monkeypatch, doctype, listed):
    f = posting_engine()
    f.fail_submit.add(doctype)
    with pytest.raises(ImportFailure) as exc:
        live_post.post_opening(posting_backend(monkeypatch, f), OPENING, pending())
    shown = exc.value.to_dict()
    assert shown["where"] == {"list": listed, "not_named": ["rows", "field"]}
    assert "did not say which row or field" in shown["messages"]["en"] and "Row 3" not in json.dumps(shown)


def test_an_engine_refusal_of_one_invoice_names_the_row_and_says_the_field_is_not_named(monkeypatch):
    f = posting_engine()
    f.fail_submit.add("Purchase Invoice")
    shown = code_of(live_post.post_opening, posting_backend(monkeypatch, f), OPENING, pending()).to_dict()
    assert shown["where"] == {"list": "AP", "rows": [1], "not_named": ["field"]}
    assert "did not say which field" in shown["messages"]["en"] and shown["messages"]["ar"].endswith("راجع السطر كله.")


@pytest.mark.parametrize("missing,where", [("Customer", {"list": "AR", "rows": [1], "field": "customer"}),
                                           ("Warehouse", {"list": "Stock", "rows": [1], "field": "warehouse"}),
                                           ("Item", {"list": "Stock", "rows": [1], "field": "item_code"})])
def test_a_master_missing_at_posting_names_list_row_and_field(monkeypatch, missing, where):
    f = posting_engine()
    backend = posting_backend(monkeypatch, f)
    names = backend._docname

    def docname(t, c, target, value):
        if target == missing:
            raise ImportFailure("IMP-REFERENCE")
        return names(t, c, target, value)

    backend._docname = docname
    error = code_of(live_post.post_opening, backend, OPENING, pending())
    assert (error.code, error.where) == ("IMP-REFERENCE", where)


def test_a_posting_refusal_in_a_claim_in_parts_names_part_and_row(store):
    """Posting counts rows over all parts; the refusal gives the part and its own row, like the overall check."""
    from change_engine.tests.test_erp_013_opening_parts import CLAIM, post, small

    seen = []

    def write(tenant, company, entity, key, row):
        if entity == "AR":
            seen.append(row)
            if len(seen) == 2:
                raise ImportFailure("IMP-WRITE", where={"list": "AR", "rows": [2], "not_named": ["field"]})
        return SQLiteImportBackend.write(store, tenant, company, entity, key, row)

    store.write = write
    parts = small()
    parts[2] = part({"AR": [parts[2]["datasets"]["AR"][0]]}, 3, 4)
    parts.append(part({"AR": [small()[2]["datasets"]["AR"][1]]}, 4, 4))
    for p in parts[:2]:
        p["part"]["of"] = 4
    importer = OpeningImporter(store)
    for p in parts:
        importer.stage(p)
    error = code_of(post, importer)
    assert (error.code, error.where) == ("IMP-WRITE", {"list": "AR", "rows": [1], "parts": [4], "not_named": ["field"]})
    assert store.journal(CLAIM["tenant_id"], CLAIM["batch_id"]) is None


# -- item 4: the audit's prior value from the engine document, and cleared fields ------------------------
class EngineDoc(SimpleNamespace):
    def get(self, field):
        return getattr(self, field, None)

    def update(self, values):
        self.updates.append(dict(values))
        for k, v in values.items():
            setattr(self, k, v)

    def save(self):
        return self


KEY = business_key("Customer", {"customer_code": "C1", "customer_name": "Alpha"})
OURS = {"customer_code": "C1", "customer_name": "Alpha", "tax_id": "7"}


def updating(live, doc, ours=OURS):
    """The real `_master_values`; every link exists and every default is "Default"."""
    live.frappe.db.answers["FROM `ce_import_records`"] = [{"docname": doc.name, "row_json": json.dumps(ours)}]
    live.frappe.get_doc = lambda *a: doc
    live.frappe.db.exists = lambda *a: True
    live.frappe.db.get_single_value = lambda *a: "Default"


def test_the_audit_prior_value_is_the_engine_document_as_read_before_our_write(live):
    doc = EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="9", customer_group="Hand Group", updates=[])
    updating(live, doc)
    after = {**OURS, "tax_id": "8"}
    plan = {"tenant_id": "t_erp013a", "batch_id": "b1", "company": "Co", "source_digest": "s" * 64,
            "pending_plan_hash": None, "master_changes": [{"entity": "Customer", "key": KEY, "before": OURS,
                                                           "after": after}]}
    with live.transaction():
        live._write_master("t_erp013a", "Co", "Customer", KEY, after, {"list": "Customer", "rows": [1]})
        live._journal_rows(plan, "h" * 64, "u", [])
    audit = [v for q, v in live.frappe.db.calls if q.startswith("INSERT INTO `ce_import_master_changes`")]
    before = json.loads(audit[0][5])
    assert before["tax_id"] == "9" and before["customer_group"] == "Hand Group"  # the engine's, edited by hand
    assert before["customer_code"] == "C1"  # our own key, which the engine does not hold
    assert plan["master_changes"][0]["before"] == OURS  # the hashed plan is never changed


def test_a_master_made_in_this_batch_has_no_prior_value(live):
    assert live._audit_before({"entity": "Customer", "key": KEY, "before": None, "after": OURS}) is None


def test_a_field_the_update_clears_is_cleared_in_the_engine_too(live):
    doc = EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="7", updates=[])
    updating(live, doc)
    live._write_master("t_erp013a", "Co", "Customer", KEY, {"customer_code": "C1", "customer_name": "Alpha"},
                       {"list": "Customer", "rows": [1]})
    assert doc.updates == [{"customer_name": "Alpha", "tax_id": None}] and doc.tax_id is None


def test_an_update_leaves_fields_it_never_gave_as_the_engine_has_them(live):
    """Group, territory and type set by hand stay; only a field the row gives or clears is written."""
    doc = EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="7", customer_group="Hand Group", updates=[])
    updating(live, doc)
    live._write_master("t_erp013a", "Co", "Customer", KEY, {**OURS, "tax_id": "8"}, {"list": "Customer", "rows": [1]})
    assert doc.updates == [{"customer_name": "Alpha", "tax_id": "8"}] and doc.customer_group == "Hand Group"
    with_group = {**OURS, "customer_group": "Retail"}
    doc2 = EngineDoc(name="CUST-0001", customer_name="Alpha", tax_id="7", customer_group="Retail", updates=[])
    updating(live, doc2, ours=with_group)
    live._write_master("t_erp013a", "Co", "Customer", KEY, OURS, {"list": "Customer", "rows": [1]})
    assert doc2.updates == [{"customer_name": "Alpha", "tax_id": "7", "customer_group": "Default"}]  # cleared
    made = live._master_values("Co", "Customer", OURS, {"list": "Customer", "rows": [1]})
    assert made == {"customer_name": "Alpha", "tax_id": "7", "customer_type": "Company",
                    "customer_group": "Default", "territory": "Default"}  # a new master takes the defaults


def test_an_account_update_audits_type_and_parent_as_the_engine_has_them(live):
    ours = {"account_number": "1100", "account_name": "Debtors", "account_type": "Receivable"}
    key = business_key("Account", ours)
    doc = EngineDoc(name="1100 - Debtors - CO", account_number="1100", account_name="Debtors",
                    account_type="Receivable", parent_account="Moved By Hand - CO", updates=[])
    updating(live, doc, ours=ours)
    plan = {"tenant_id": "t_erp013a", "batch_id": "b1", "company": "Co", "source_digest": "s" * 64,
            "pending_plan_hash": None, "master_changes": [{"entity": "Account", "key": key, "before": ours,
                                                           "after": ours}]}
    with live.transaction():
        live._write_master("t_erp013a", "Co", "Account", key, ours, {"list": "Account", "rows": [1]})
        live._journal_rows(plan, "h" * 64, "u", [])
    assert doc.updates == [{"account_number": "1100", "account_name": "Debtors", "company": "Co",
                            "account_type": "Receivable"}]  # the parent set by hand is not moved back
    audit = [v for q, v in live.frappe.db.calls if q.startswith("INSERT INTO `ce_import_master_changes`")]
    before = json.loads(audit[0][5])
    assert before["parent_account"] == "Moved By Hand - CO" and before["account_type"] == "Receivable"


# -- item 5: nothing of a refused opening is findable; what was committed is -----------------------------
def searching(live):
    queued = []
    live._search_entry = lambda doc: queued.append((doc.doctype, doc.name))
    live.frappe.get_doc = lambda doctype, name=None: (SimpleNamespace(doctype=doctype, name=name) if name else
                                                      SimpleNamespace(insert=lambda: SimpleNamespace(name="CUST-9")))
    live._master_values = lambda *a, **k: {}
    live.frappe.db.exists = lambda *a: False
    return queued


@pytest.mark.parametrize("refused", [True, False])
def test_search_entries_are_queued_only_after_a_commit(live, refused):
    queued = searching(live)
    conf = live.frappe.local.conf
    seen = []
    with pytest.raises(ImportFailure) if refused else _nothing():
        with live.transaction():
            live._write_master("t_erp013a", "Co", "Customer", KEY, OURS, {"list": "Customer", "rows": [1]})
            seen.append(live.frappe.local.conf.get("disable_global_search"))
            assert queued == []
            if refused:
                raise ImportFailure("IMP-RECONCILE")
    assert seen == [1] and live.frappe.local.conf is conf and "disable_global_search" not in conf
    assert queued == ([] if refused else [("Customer", "CUST-9")])


def test_search_entries_follow_a_commit_that_raised_after_booking(live):
    queued = searching(live)
    db = live.frappe.db
    db.answers["FROM `ce_import_batches`"] = lambda: (
        [{"tenant_id": "t_erp013a", "batch_id": "b1", "company": "Co", "plan_hash": "h" * 64, "confirmed_by": "u",
          "status": "applied", "source_digest": "s" * 64, "distinct_confirmed_by": None, "pending_plan_hash": None}]
        if "COMMIT" in db.log else [])
    plan = {"tenant_id": "t_erp013a", "batch_id": "b1", "company": "Co", "source_digest": "s" * 64,
            "pending_plan_hash": None, "master_changes": []}

    def cache_down():
        raise RuntimeError("engine text")

    with live.transaction():
        live._write_master("t_erp013a", "Co", "Customer", KEY, OURS, {"list": "Customer", "rows": [1]})
        live._journal_rows(plan, "h" * 64, "u", [])
        db.after_commit.add(cache_down)
    assert queued == [("Customer", "CUST-9")]


class _nothing:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# -- item 6: an opening entered by hand, drafts included, is refused before any write --------------------
@pytest.mark.parametrize("doctype", ["Journal Entry", "Sales Invoice", "Purchase Invoice", "Stock Reconciliation",
                                     "GL Entry"])
def test_an_opening_entered_by_hand_refuses_before_any_write_with_a_plain_reason(live, doctype):
    live.frappe.db.answers[f"FROM `tab{doctype}`"] = [(1,)]
    error = code_of(live.claim_opening, "t_erp013a", "Co", "b1")
    assert error.code == "IMP-OPENING-MANUAL" and "drafts included" in error.to_dict()["messages"]["en"]
    assert not [q for q, _ in live.frappe.db.calls if q.startswith(("INSERT", "UPDATE", "DELETE"))]
    reads = [q for q, _ in live.frappe.db.calls if "`tab" in q and "GL Entry" not in q]
    assert all("docstatus<2" in q for q in reads)  # drafts count
    assert "voucher_type='Opening Entry'" in reads[0]


def test_our_own_opening_keeps_its_own_answer(live):
    live.frappe.db.answers["FROM `ce_import_openings`"] = [{"x": 1}]
    live.frappe.db.answers["FROM `tabJournal Entry`"] = [(1,)]
    assert code_of(live.claim_opening, "t_erp013a", "Co", "b2").code == "IMP-OPENING-CONFLICT"


# -- item 7: the preview says where a line written by name goes ------------------------------------------
CASH = {"Customer": [{"customer_code": "C1", "customer_name": "Cash Store"}, {"customer_name": "Cash Store"}],
        "Account": [{"account_number": "1100", "account_type": "Receivable"},
                    {"account_number": "3000", "account_type": "Other"}],
        "TrialBalance": [{"account": "1100", "account_type": "Receivable", "debit": "3.00", "credit": "0"},
                         {"account": "3000", "account_type": "Other", "debit": "0", "credit": "3.00"}],
        "AR": [{"customer": "C1", "account": "1100", "amount": "1.00"},
               {"customer": "Cash Store", "account": "1100", "amount": "2.00"}]}


def test_name_routes_names_list_row_and_field_of_lines_written_by_a_shared_name():
    assert name_routes(CASH) == [{"list": "AR", "rows": [2], "field": "customer"}]
    accounts = {"Account": [{"account_number": "1100", "account_name": "Cash"}, {"account_name": "Cash"}],
                "TrialBalance": [{"account": "Cash"}, {"account": "1100"}]}
    assert name_routes(accounts) == [{"list": "TrialBalance", "rows": [1], "field": "account"}]
    assert name_routes({**CASH, "Customer": CASH["Customer"][1:]}) == []  # no coded twin: nothing to say


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    made = SQLiteImportBackend(session=lambda: {"user_id": "reviewer", "human": True, "tenant_id": "tenant-a",
                                                "companies": ["Synthetic Trading"], "roles": ["Accounts Manager"]},
                               company_currencies={("tenant-a", "Synthetic Trading"): "SAR"})
    yield made
    made.close()


def test_the_preview_of_one_file_carries_the_note_and_the_plan_hash_does_not_change(store):
    importer = OpeningImporter(store)
    source = batch(CASH)
    shown = importer.preview(source)  # the same name twice: the owner confirms them first (Eldon 38)
    result = importer.confirm(source, confirmed_by="reviewer", plan_hash=shown["plan_hash"],
                              owner_confirmed_distinct=[g["id"] for g in shown["name_groups"]])
    note = result["notes"][0]
    assert note["where"] == {"list": "AR", "rows": [2], "field": "customer"} and note["ar_review"] == "unreviewed_arabic"
    assert "without a code" in note["messages"]["en"] and "Cash Store" not in json.dumps(result)
    assert "notes" not in importer.preview(batch())


def test_parts_give_the_note_per_part():
    parts = [part({k: CASH[k] for k in ("Account", "TrialBalance", "Customer")}, 1, 2),
             part({"AR": CASH["AR"]}, 2, 2)]
    groups = [g["id"] for g in stage_part(parts[0], 10_000, lambda t, c: "SAR")["groups"]]
    _, result = prepare_parts(parts, 10_000, lambda e, k: None, lambda t, c: "SAR",
                              confirmations=[{"groups": groups, "confirmed_by": "reviewer"}, None])
    assert result["notes"][0]["where"] == {"list": "AR", "rows": [2], "field": "customer", "parts": [2]}


# -- item 8: the store's version ------------------------------------------------------------------------
@pytest.mark.parametrize("meta", [[], [{"name": "schema", "value": "0"}, {"name": "key_rules", "value": "1"}],
                                  [{"name": "schema", "value": "1"}], "error"])
def test_a_store_of_an_older_or_unknown_version_is_refused_before_it_is_read(monkeypatch, meta):
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    f = fake_frappe()

    def gone():
        raise RuntimeError("engine text: no such table")

    f.db.answers["FROM `ce_import_meta`"] = gone if meta == "error" else meta
    with pytest.raises(ImportFailure) as exc:
        FrappeImportBackend(lambda: dict(SESSION), bench_evidence=True, frappe_module=f)
    assert exc.value.code == "IMP-RECOVERY" and f.db.log == ["SELECT name, value FROM `ce_import_meta`"]


@pytest.mark.parametrize("state,stamps", [("empty", True), ("rows", False), ("stamped", False)])
def test_ensure_tables_stamps_only_an_empty_store(monkeypatch, state, stamps):
    db = RecordingDB()
    db.sql_ddl = lambda query: db.calls.append((query, ()))
    db.answers = {}
    if state == "rows":
        db.answers["FROM `ce_import_records`"] = [(1,)]
    elif state == "stamped":
        db.answers["SELECT 1 FROM `ce_import_meta`"] = [(1,)]
    monkeypatch.setitem(sys.modules, "frappe", SimpleNamespace(db=db))
    live_schema.ensure_tables()
    inserts = [v for q, v in db.calls if q.startswith("INSERT INTO `ce_import_meta`")]
    assert inserts == ([("schema", "1"), ("key_rules", "1")] if stamps else [])
    assert db.log[-1] == "COMMIT"


def test_the_live_key_rules_version_equals_the_importers():
    assert live_schema.KEY_RULES_VERSION == backend_module.KEY_RULES_VERSION
