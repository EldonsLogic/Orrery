"""ERP-013 slice B offline: the live adapter's transaction, switch, refusals and posting arithmetic.

A small stand-in for the engine's database object records every statement; nothing here proves engine
behaviour (that is test_erp_013_live_bench.py on a real bench). Synthetic data only.
"""
from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from change_engine import hooks
from change_engine.importer import ImportFailure, live, live_post, live_store
from change_engine.importer.live import FrappeImportBackend
from change_engine.importer.live_schema import STORE_VERSIONS, ensure_tables
from change_engine.importer.live_store import LiveStateStore


class Callbacks:
    """The engine's CallbackManager (utils/__init__.py:1240-1279), with one change: its run loop has no bound,
    so a callback that puts itself back without raising would hang; here that fails by an assertion."""

    def __init__(self):
        self._functions = []

    def add(self, fn):
        self._functions.append(fn)

    def run(self):
        calls = 0
        while self._functions:
            calls += 1
            assert calls < 1000, "a callback keeps putting itself back without raising (the engine would hang)"
            self._functions.pop(0)()

    def reset(self):
        self._functions.clear()


STAMP = "2026-01-01 09:00:00.000001"  # #1024 M1: the `creation` of the engine document our record names
KEPT = json.dumps({"_creation": STAMP})  # engine_json of a record of ours that holds only that
CREATION_READ = "SELECT creation, name FROM `tab"  # #1024 N1: an answer of (creation,) gets the asked name added


class FakeDB:
    """commit and rollback in the order of the pinned database.py:1188-1216."""

    def __init__(self):
        self.log, self.answers = [], {"FROM `ce_import_meta`": [{"name": k, "value": v}
                                                                for k, v in STORE_VERSIONS.items()],
                                      "FROM `ce_import_lock`": [{"name": "importer"}],
                                      CREATION_READ: [(STAMP,)]}  # #1024 M1: one engine document
        self.before_commit, self.after_commit = Callbacks(), Callbacks()
        self.before_rollback, self.after_rollback = Callbacks(), Callbacks()
        self.transaction_writes, self.auto_commit_on_many_writes = 0, False
        self.fail_rollback = False
        self.fail_commit_sql = False
        self.existing = set()

    def sql(self, query, values=(), as_dict=False):
        self.log.append(" ".join(query.split()))
        for marker, answer in self.answers.items():
            if marker in query:
                found = answer() if callable(answer) else answer
                return [(*r, values[0]) if len(r) == 1 else r for r in found] if marker == CREATION_READ else found
        return []

    def commit(self):
        self.before_rollback.reset()
        self.after_rollback.reset()
        self.before_commit.run()
        if self.fail_commit_sql:
            raise RuntimeError("engine text: lost connection during COMMIT")
        self.log.append("COMMIT")
        self.after_commit.run()

    def rollback(self):
        self.before_commit.reset()
        self.after_commit.reset()
        self.before_rollback.run()
        if self.fail_rollback:
            raise RuntimeError("engine text: lost connection to tabGL Entry")
        self.log.append("ROLLBACK")
        self.after_rollback.run()

    def exists(self, doctype, name):
        return (doctype, name) in self.existing

    def get_value(self, *args, **kwargs):
        return "SAR"

    def queues(self):
        return {name: list(getattr(self, name)._functions)
                for name in ("before_commit", "after_commit", "before_rollback", "after_rollback")}


class PermissionError_(Exception):
    pass


class DuplicateEntryError_(Exception):
    pass


def fake_frappe(user="owner@example.invalid"):
    return SimpleNamespace(db=FakeDB(), flags={}, local=SimpleNamespace(message_log=[], conf={}),
                           conf={"tenant_id": "t_erp013a"},
                           session=SimpleNamespace(user=user), PermissionError=PermissionError_,
                           DuplicateEntryError=DuplicateEntryError_)


SESSION = {"user_id": "owner@example.invalid", "human": True, "tenant_id": "t_erp013a",
           "companies": ["Synthetic Trading"], "capabilities": ["opening_import"]}


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    made = FrappeImportBackend(lambda: dict(SESSION), bench_evidence=True, frappe_module=fake_frappe())
    made.frappe.db.log.clear()  # the store version read at construction (B2 item 8)
    return made


# -- item 6: switched off -------------------------------------------------------------------------------
def test_live_posting_is_switched_off_by_default(monkeypatch):
    assert live_store.LIVE_POSTING_ALLOWED is False and live.LIVE_POSTING_ALLOWED is False
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    with pytest.raises(RuntimeError):
        FrappeImportBackend(lambda: dict(SESSION), frappe_module=fake_frappe())
    for env in (None, "production", "staging"):
        if env is None:
            monkeypatch.delenv("CHANGE_ENGINE_ENV", raising=False)
        else:
            monkeypatch.setenv("CHANGE_ENGINE_ENV", env)
        with pytest.raises(RuntimeError):
            FrappeImportBackend(lambda: dict(SESSION), bench_evidence=True, frappe_module=fake_frappe())


def test_identity_is_the_signed_in_user_only_and_never_maps_roles(backend):
    assert backend.identity()["user_id"] == "owner@example.invalid"
    backend.frappe.session.user = "someone.else@example.invalid"
    assert backend.identity() == {}
    backend.frappe.session.user = "owner@example.invalid"
    backend._session = lambda: {"user_id": "owner@example.invalid", "tenant_id": "t_erp013a",
                                "roles": ["Accounts Manager", "System Manager"]}
    assert backend.identity()["capabilities"] == []


@pytest.mark.parametrize("site_tenant", ["t_other_site", None, "tenant-a"])
def test_a_session_for_another_tenant_than_the_site_gets_nothing(backend, site_tenant):
    backend.frappe.conf = {} if site_tenant is None else {"tenant_id": site_tenant}
    assert backend.identity() == {}


def test_a_swallowed_commit_refusal_or_an_engine_rollback_still_stops_the_commit(backend):
    db = backend.frappe.db
    with pytest.raises(ImportFailure):
        with backend.transaction():
            for _ in range(2):  # an engine path that catches the refusal and goes on, then commits again
                try:
                    db.commit()
                except ImportFailure:
                    pass
            assert "COMMIT" not in db.log
    assert "COMMIT" not in db.log
    db.log.clear()
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            db.rollback()  # an engine rollback mid-posting drops our writes and the guard
    assert exc.value.code == "IMP-RECOVERY" and "COMMIT" not in db.log


# -- items 2 and 5: the one transaction -----------------------------------------------------------------
def test_transaction_locks_first_and_commits_once(backend):
    db = backend.frappe.db
    with backend.transaction():
        backend.journal("tenant-a", "opening-1")
    assert db.log[0] == "ROLLBACK"  # nothing pending: only a fresh read view
    assert db.log[1] == "SELECT name FROM `ce_import_lock` WHERE name='importer' FOR UPDATE"
    assert db.log[2].endswith("FOR UPDATE") and "ce_import_batches" in db.log[2]
    assert db.log.count("COMMIT") == 1 and db.log[-1] == "COMMIT"


@pytest.mark.parametrize("unsafe", ["auto_commit", "writes", "in_import", "in_test", "in_patch", "nested"])
def test_transaction_refuses_a_start_where_the_engine_would_commit_or_skip_checks(backend, unsafe):
    db = backend.frappe.db
    if unsafe == "auto_commit":
        db.auto_commit_on_many_writes = True
    elif unsafe == "writes":
        db.transaction_writes = 3
    elif unsafe == "nested":
        backend._depth = 1
    else:
        backend.frappe.flags[unsafe] = True
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            pytest.fail("must not run")
    assert exc.value.code == "IMP-RECOVERY"
    assert db.log == []  # not even a rollback of what the caller holds


def test_a_commit_in_the_middle_is_refused_and_everything_rolls_back(backend):
    db = backend.frappe.db
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            db.commit()  # what an engine path that commits would do
    assert exc.value.code == "IMP-RECOVERY"
    assert "COMMIT" not in db.log and db.log[-1] == "ROLLBACK"


def test_a_failed_rollback_gives_recovery_and_no_engine_text(backend):
    backend.frappe.db.fail_rollback = False
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            backend.frappe.db.fail_rollback = True
            raise ValueError("boom")
    assert exc.value.code == "IMP-RECOVERY"
    assert "tabGL" not in str(exc.value.to_dict())


def test_a_background_job_left_for_after_the_commit_is_refused(backend):
    db = backend.frappe.db

    def enqueue():
        def enqueue_call():
            return None
        return enqueue_call

    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            db.after_commit.add(enqueue())
    assert exc.value.code == "IMP-RECOVERY" and "COMMIT" not in db.log


def test_engine_messages_and_held_lines_never_outlive_the_transaction(backend):
    with pytest.raises(ImportFailure):
        with backend.transaction():
            backend.frappe.local.message_log.append("Journal Entry ACC-JV-0001 against tabAccount")
            backend.write("tenant-a", "Synthetic Trading", "AR", "k", {"amount": "1"})
            raise ImportFailure("IMP-WRITE")
    assert backend.frappe.local.message_log == [] and backend._pending == {}


def test_state_rows_take_their_times_from_the_database_clock(backend):
    db = backend.frappe.db
    with backend.transaction():
        backend.record_distinct_confirmation("tenant-a", "Co", "b", "d" * 64, "p" * 64, ["g2", "g1"], "u")
        backend.stage_part("tenant-a", "Co", "b", {}, 1, 2, "d" * 64, {}, user_id="u", confirmed_groups=["g"])
        backend.withdraw_parts("tenant-a", "Co", "b", "u")
    inserts = [q for q in db.log if q.startswith("INSERT")]
    assert inserts and all("UTC_TIMESTAMP(6)" in q for q in inserts if "claims`" not in q)


def test_record_failure_runs_in_its_own_transaction(backend):
    backend.record_failure("tenant-a", "b", "", "IMP-WRITE", user_id="u")
    log = backend.frappe.db.log
    assert log[1].endswith("FOR UPDATE") and log[2].startswith("INSERT INTO `ce_import_failures`") and log[-1] == "COMMIT"


def test_tables_are_made_at_install_and_migrate_only():
    assert "change_engine.importer.live_schema.ensure_tables" in hooks.after_install
    assert hooks.after_migrate == ["change_engine.importer.live_schema.ensure_tables", "change_engine.outgoing_mail.enforce_settings"]
    assert callable(ensure_tables)


# -- item 3: refusals of the engine become ours ----------------------------------------------------------
@pytest.mark.parametrize("error,code", [(PermissionError_, "IMP-AUTH"), (DuplicateEntryError_, "IMP-DUPLICATE"),
                                        (KeyError, "IMP-WRITE")])
def test_an_engine_refusal_names_list_and_row_never_engine_text(backend, error, code):
    where = {"list": "Customer", "rows": [3]}

    def call():
        raise error("Customer 'Synthetic buyer' tabCustomer frappe")

    with pytest.raises(ImportFailure) as exc:
        backend._engine_call(where, call)
    shown = exc.value.to_dict()
    assert shown["code"] == code and shown["where"] == {**where, "not_named": ["field"]}  # B2 item 3
    assert "tab" not in str(shown) and "Synthetic buyer" not in str(shown)


@pytest.mark.parametrize("entity,field", [("Item", "item_code"), ("Customer", "customer_name"),
                                          ("Supplier", "supplier_name")])
def test_a_site_wide_master_the_importer_did_not_make_for_this_company_is_refused(backend, entity, field):
    backend.frappe.db.answers[f"SELECT name, creation FROM `tab{entity}` WHERE `{field}`=%s"] = [("Delta", STAMP)]
    backend._master_values = lambda *a, **k: {}
    with pytest.raises(ImportFailure) as exc:
        backend._write_master("t_erp013a", "Co", entity, "k", {field: "Delta"}, {"list": entity, "rows": [1]})
    assert exc.value.code == "IMP-DUPLICATE" and exc.value.where == {"list": entity, "rows": [1], "field": field}


def test_a_missing_link_names_the_field(backend):
    with pytest.raises(ImportFailure) as exc:
        backend._link("Customer", "customer_group", "Nowhere", {"list": "Customer", "rows": [2]})
    assert exc.value.where == {"list": "Customer", "rows": [2], "field": "customer_group"}


# -- item 4: what is posted and what is compared ---------------------------------------------------------
TB = [(1, {"account": "1100", "account_type": "Receivable", "debit": "0.10", "credit": "0"}),
      (2, {"account": "1300", "account_type": "Stock", "debit": "100.00", "credit": "0"}),
      (3, {"account": "2100", "account_type": "Payable", "debit": "0", "credit": "40.00"}),
      (4, {"account": "3000", "account_type": "Other", "debit": "0", "credit": "70.10"}),
      (5, {"account": "3100", "account_type": "Other", "debit": "10.00", "credit": "0"})]


def test_journal_lines_leave_control_accounts_to_their_subledgers():
    lines = live_post.journal_lines(TB, lambda v: f"acct {v}", "Temporary Opening")
    assert [line["account"] for line in lines] == ["acct 3000", "acct 3100", "Temporary Opening"]
    assert lines[-1] == {"account": "Temporary Opening", "debit_in_account_currency": "60.10",
                         "credit_in_account_currency": "0"}
    total = sum(Decimal(x["debit_in_account_currency"]) - Decimal(x["credit_in_account_currency"]) for x in lines)
    assert total == 0


def test_the_temporary_account_nets_to_zero_once_the_subledgers_post():
    lines = live_post.journal_lines(TB, str, "T")
    temp = Decimal(lines[-1]["debit_in_account_currency"]) - Decimal(lines[-1]["credit_in_account_currency"])
    # invoices credit T by receivables, purchase invoices debit it by payables, stock credits it by its value
    assert temp - Decimal("0.10") + Decimal("40.00") - Decimal("100.00") == 0


def test_the_ledger_must_equal_the_approved_trial_balance_exactly():
    expected = live_post.expected_ledger(TB, str, "T")
    good = {"1100": Decimal("0.10"), "1300": Decimal("100.00"), "2100": Decimal("-40.00"),
            "3000": Decimal("-70.10"), "3100": Decimal("10.00"), "T": Decimal("0")}
    assert live_post.compare_ledger(expected, good) == []
    assert live_post.compare_ledger(expected, {**good, "1300": Decimal("99.99")}) == ["1300"]
    assert live_post.compare_ledger(expected, {**good, "T": Decimal("0.01")}) == ["T"]
    assert live_post.compare_ledger(expected, {**good, "Round Off": Decimal("0.01")}) == ["Round Off"]


def test_one_invoice_per_row_with_its_own_control_account():
    row = {"posting_date": "2026-01-01", "currency": "SAR", "amount": Decimal("12.34"), "due_date": "2026-04-30"}
    invoice = live_post._invoice("AR", "Co", row, "C1", "1100 - Debtors - CO", "Temp", "Main", "Nos")
    assert invoice["debit_to"] == "1100 - Debtors - CO" and invoice["is_opening"] == "Yes"
    assert invoice["due_date"] == "2026-04-30" and invoice["posting_date"] == "2026-01-01"  # point 6: the line's date
    assert invoice["items"][0]["rate"] == "12.34" and invoice["items"][0]["income_account"] == "Temp"
    bill = live_post._invoice("AP", "Co", row, "S1", "2100 - Creditors - CO", "Temp", "Main", "Nos")
    assert bill["credit_to"] == "2100 - Creditors - CO" and bill["items"][0]["expense_account"] == "Temp"


def test_the_install_hook_imports_without_the_discovery_package():
    """The engine image has no `services/`: install and migrate must still import the hook (found on the bench)."""
    import subprocess
    import sys

    code = ("import sys; sys.modules['services'] = None\n"
            "from change_engine.importer.live_schema import ensure_tables, TABLES\n"
            "assert 'services.discovery.prevalidate' not in sys.modules and 'lock' in TABLES\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-400:]


def test_payables_above_the_other_controls_give_a_credit_offset():
    rows = [(1, {"account": "2100", "account_type": "Payable", "debit": "0", "credit": "40.00"}),
            (2, {"account": "3000", "account_type": "Other", "debit": "40.00", "credit": "0"})]
    lines = live_post.journal_lines(rows, str, "T")
    assert lines[-1] == {"account": "T", "debit_in_account_currency": "0", "credit_in_account_currency": "40.00"}


class WarehouseDB:
    """Warehouses as (account, parent, lft, rgt, company); the nearest-holder query as the engine writes it."""

    def __init__(self, warehouses, default=None):
        self.warehouses, self.default = warehouses, default

    def sql(self, query, values=(), as_dict=False):
        if "WHERE name=%s" in query:
            w = self.warehouses.get(values[0])
            return [dict(zip(("account", "parent_warehouse", "lft", "rgt", "company"), w))] if w else []
        lft, rgt, company = values
        holders = sorted((w for w in self.warehouses.values()
                          if w[2] <= lft and w[3] >= rgt and w[4] == company and w[0]),
                         key=lambda w: -w[2] if "ORDER BY lft DESC" in query else w[2])
        return [(holders[0][0],)] if holders else []

    def get_value(self, doctype, name, field):
        return self.default


def _wh(warehouses, default=None):
    return live_post._warehouse_account(SimpleNamespace(db=WarehouseDB(warehouses, default)), "W")


def test_the_warehouse_account_follows_the_engines_order_and_refuses_a_guess():
    own = {"W": ("Own", None, 2, 3, "Co"), "G": ("Group", None, 1, 4, "Co")}
    assert _wh(own, "Default") == "Own"  # step 1
    nested = {"W": (None, "G2", 3, 4, "Co"), "G2": ("Near", "G1", 2, 5, "Co"), "G1": ("Far", None, 1, 6, "Co"),
              "X": ("Other company", None, 1, 6, "Co2")}
    assert _wh(nested, "Default") == "Near"  # step 2: the nearest holder of the same company
    bare = {"W": (None, "G", 2, 3, "Co"), "G": (None, None, 1, 4, "Co")}
    assert _wh(bare, "Default") == "Default"  # step 3
    assert _wh(bare, None) is None  # the engine's last guess (the only stock account) is not taken
    assert _wh({}, "Default") is None  # an unknown warehouse


# -- fix round 1 of #952 ---------------------------------------------------------------------------------
def test_the_state_store_built_directly_is_switched_off_too(monkeypatch):
    """L2: the switch sits in the base class, so no state row is written by a store built without it."""
    monkeypatch.delenv("CHANGE_ENGINE_ENV", raising=False)
    with pytest.raises(RuntimeError):
        LiveStateStore(fake_frappe())
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    with pytest.raises(RuntimeError):
        LiveStateStore(fake_frappe())
    with pytest.raises(RuntimeError):
        FrappeImportBackend(lambda: dict(SESSION), frappe_module=None)  # refused before the engine is imported
    assert LiveStateStore(fake_frappe(), bench_evidence=True).frappe is not None


def test_the_guard_itself_raises_on_a_commit_while_posting(backend):
    """B2: the refusal comes from the commit call itself (an assertion, never a hang)."""
    db = backend.frappe.db
    with pytest.raises(ImportFailure):
        with backend.transaction():
            with pytest.raises(ImportFailure) as exc:
                db.commit()
            assert exc.value.code == "IMP-RECOVERY"
            assert backend._no_commit_inside in db.before_commit._functions
            assert backend._rolled_back_by_other in db.before_rollback._functions  # commit emptied it: put back
    assert "COMMIT" not in db.log


@pytest.mark.parametrize("steps", [["rollback"], ["rollback", "rollback"], ["commit", "rollback"],
                                   ["rollback", "commit"], ["commit", "rollback", "rollback"]])
def test_a_full_rollback_by_someone_else_spoils_the_transaction_for_every_later_commit(backend, steps):
    """M1: after another caller's full rollback our lock and rows are gone; no commit may persist the rest."""
    db = backend.frappe.db
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            for step in steps:
                if step == "rollback":
                    db.rollback()  # e.g. another app's handler, inside the posting
                else:
                    with pytest.raises(ImportFailure):
                        db.commit()
            with pytest.raises(ImportFailure):
                db.commit()  # an engine commit after it
    assert exc.value.code == "IMP-RECOVERY" and "COMMIT" not in db.log


@pytest.mark.parametrize("fail", [False, True])
def test_no_callback_of_ours_outlives_the_transaction(backend, fail):
    db = backend.frappe.db
    if fail:
        with pytest.raises(ImportFailure):
            with backend.transaction():
                db.rollback()
    else:
        with backend.transaction():
            pass
    assert db.queues() == {"before_commit": [], "after_commit": [], "before_rollback": [], "after_rollback": []}
    db.rollback()
    db.commit()  # an engine commit and rollback after us: nothing of ours runs or refuses
    assert db.log[-1] == "COMMIT"


def test_an_opening_row_lost_on_the_server_stops_the_commit(backend):
    """A deadlock rolls back on the server with no engine rollback call (no callback sees it)."""
    db = backend.frappe.db
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            backend.claim_opening("t_erp013a", "Co", "b1")
    assert exc.value.code == "IMP-RECOVERY" and "COMMIT" not in db.log
    db.log.clear()
    db.answers["FROM `ce_import_openings` WHERE tenant_id=%s AND company=%s AND batch_id=%s"] = [{"x": 1}]
    with backend.transaction():
        backend.claim_opening("t_erp013a", "Co", "b1")
    assert db.log[-1] == "COMMIT"


def test_an_opening_posted_in_the_engine_by_hand_holds_the_company(backend):
    """B8: an opening in the ledger that the importer did not post: never a second opening."""
    db = backend.frappe.db
    db.answers["is_opening='Yes'"] = [{"x": 1}]
    with pytest.raises(ImportFailure) as exc:
        backend.claim_opening("t_erp013a", "Co", "b1")
    assert exc.value.code == "IMP-OPENING-MANUAL"  # B2 item 6: its own plain reason
    with pytest.raises(ImportFailure) as exc:
        backend.stage_part("t_erp013a", "Co", "b1", {}, 1, 2, "d" * 64, {}, user_id="u")
    assert exc.value.code == "IMP-OPENING-MANUAL"
    del db.answers["is_opening='Yes'"]
    backend.claim_opening("t_erp013a", "Co", "b1")
    assert any(q.startswith("INSERT INTO `ce_import_openings`") for q in db.log)


def test_a_site_and_session_with_the_same_invalid_tenant_id_get_nothing(backend):
    """B9: equal is not enough; the site's id must be a valid tenant id."""
    from change_engine.tenant_id import is_valid_tenant_id

    assert not is_valid_tenant_id("tenant-a")
    backend.frappe.conf = {"tenant_id": "tenant-a"}
    backend._session = lambda: {**SESSION, "tenant_id": "tenant-a"}
    assert backend.identity() == {}


# M2: an error from the engine's commit. The batch row, read again in a new transaction, gives the answer.
PLAN = {"tenant_id": "t_erp013a", "batch_id": "b1", "company": "Co", "source_digest": "s" * 64,
        "pending_plan_hash": None, "master_changes": []}


def _batch_row(db, plan_hash="h" * 64):
    db.answers["FROM `ce_import_batches`"] = lambda: (
        [{"tenant_id": "t_erp013a", "batch_id": "b1", "company": "Co", "plan_hash": plan_hash, "confirmed_by": "u",
          "status": "applied", "source_digest": "s" * 64, "distinct_confirmed_by": None, "pending_plan_hash": None}]
        if "COMMIT" in db.log else [])


def test_an_error_after_the_commit_answers_from_the_booked_batch_row(backend):
    db = backend.frappe.db
    _batch_row(db)

    def after_commit_fails():
        raise RuntimeError("engine text: cache server down")

    with backend.transaction():
        backend._journal_rows(PLAN, "h" * 64, "u", [])
        db.after_commit.add(after_commit_fails)
    assert "COMMIT" in db.log  # booked: no error, so apply answers applied and writes no failure row


def test_an_error_before_the_commit_is_a_true_rollback(backend):
    db = backend.frappe.db
    _batch_row(db)
    db.fail_commit_sql = True
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            backend._journal_rows(PLAN, "h" * 64, "u", [])
    assert exc.value.code == "IMP-WRITE" and "COMMIT" not in db.log


@pytest.mark.parametrize("case", ["unreadable", "no_batch", "other_plan"])
def test_a_commit_whose_outcome_cannot_be_read_is_not_known_never_rolled_back(backend, case):
    db = backend.frappe.db
    db.fail_commit_sql = True
    if case == "unreadable":
        def gone():
            raise RuntimeError("engine text: lost connection")
        db.answers["FROM `ce_import_batches`"] = gone
    elif case == "other_plan":
        db.log.append("COMMIT")  # the row is there, but with another plan hash
        _batch_row(db, plan_hash="o" * 64)
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            if case != "no_batch":
                backend._journal_rows(PLAN, "h" * 64, "u", [])
    assert exc.value.code == "IMP-RECOVERY"
    assert "tabGL" not in str(exc.value.to_dict()) and "connection" not in str(exc.value.to_dict())


# H2, M5, L1, L4: the opening through its public entry `post_opening`, on a small stand-in of the engine's
# documents. Each submitted document writes ledger rows the way the engine books it (debit_to / credit_to
# against the temporary account, warehouse account against it, journal lines as given); the stand-in's
# ledger query filters on company, voucher type and number as the SQL does.
class PostingDB(FakeDB):
    def __init__(self):
        super().__init__()
        self.gl, self.queued = [], {"Repost Item Valuation": set(), "Submission Queue": set()}
        self.warehouse_account = "1300 - Stock"
        self.ple, self.item_reposts = [], []  # B2: payment ledger rows; item-and-warehouse repost rows
        self.sle = []  # #967 M3: stock ledger rows of submitted stock reconciliations
        self.float_precision = None  # #952 M1: unset, as on our sites (Q-514 b)
        self.report_types = {}  # #952 M2: account -> report type; every other account is a balance sheet one
        # F1: stock ledger rows already in the books before the opening posts (item_code, warehouse, at, is_cancelled)
        self.history = []
        self.whole_units = {}  # F2: item -> its stock unit, for items whose unit must be a whole number
        self.invoices = {}  # point 6: (doctype, name) -> {"company", "due_date"} of submitted invoices

    def sql(self, query, values=(), as_dict=False):
        if "FROM `tabStock Ledger Entry`" in query and "posting_datetime" in query:
            self.log.append("SLE BEFORE READ")  # F1: only the filters the query states are applied
            rest = list(values)
            cutoff = rest.pop(0) if "posting_datetime <= %s" in query else None
            pairs = ({(rest[i], rest[i + 1]) for i in range(0, len(rest), 2)}
                     if "(item_code=%s AND warehouse=%s)" in query else None)
            return [{"item_code": r["item_code"], "warehouse": r["warehouse"]} for r in self.history
                    if (cutoff is None or r["at"] <= cutoff) and (pairs is None or (r["item_code"], r["warehouse"]) in pairs)
                    and not ("is_cancelled=0" in query and r["is_cancelled"])]
        if "FROM `tabItem`" in query and "must_be_whole_number" in query:
            self.log.append("WHOLE UNIT READ")  # F2: only the filters the query states are applied
            whole = "must_be_whole_number=1" in query
            return [{"name": n, "stock_uom": u} for n, u in self.whole_units.items() if whole and n in values]
        if "FROM `tabAccount` WHERE company=%s" in query and "report_type" in query:
            self.log.append("REPORT TYPE READ")  # #952 M2: filters the query leaves out are not applied
            company, *names = values
            wanted = "Balance Sheet" if "report_type='Balance Sheet'" in query else None
            return [{"name": n} for n in names if company == "Co"
                    and self.report_types.get(n, "Balance Sheet") == wanted]
        if "due_date" in query and ("FROM `tabSales Invoice`" in query or "FROM `tabPurchase Invoice`" in query):
            self.log.append("DUE DATE READ")  # point 6: only the filters the query states are applied
            doctype = "Sales Invoice" if "`tabSales Invoice`" in query else "Purchase Invoice"
            name, company = values
            row = self.invoices.get((doctype, name))
            return [(row["due_date"],)] if row and ("company=%s" not in query or row["company"] == company) else []
        if "FROM `tabPayment Ledger Entry`" in query and "due_date" in query:
            self.log.append("PLE DUE DATE READ")
            company, voucher_type, voucher_no = values
            return [(d,) for d in sorted({r["due_date"] for r in self.ple
                                         if r["company"] == company and r["voucher_type"] == voucher_type
                                         and r["voucher_no"] == voucher_no and not r["delinked"]})]
        if "FROM `tabPayment Ledger Entry`" in query:
            self.log.append("PLE READ")
            rest = list(values)
            company = rest.pop(0) if "company=%s" in query else None  # filters the query leaves out are not applied
            live_only = "delinked=0" in query
            pairs = {(rest[i], rest[i + 1]) for i in range(0, len(rest), 2)}
            net = {}
            for row in self.ple:
                if (company in (None, row["company"]) and not (live_only and row["delinked"])
                        and (row["voucher_type"], row["voucher_no"]) in pairs):
                    key = (row["voucher_type"], row["voucher_no"], row["party_type"], row["party"], row["account"])
                    net[key] = net.get(key, Decimal(0)) + row["amount"]
            return [dict(zip(("voucher_type", "voucher_no", "party_type", "party", "account"), k), net=str(n))
                    for k, n in net.items()]
        if "`tabRepost Item Valuation` riv" in query:
            return [dict(item_code=i, warehouse=w) for i, w, status in self.item_reposts
                    if f"'{status}'" in query]  # the statuses the query names
        if "FROM `tabStock Ledger Entry`" in query:
            self.log.append("SLE READ")
            rest = list(values)  # filters the query leaves out are not applied
            company = rest.pop(0) if "company=%s" in query else None
            pair = tuple(rest[:2]) if "voucher_type=%s AND voucher_no=%s" in query else None
            return [{"item_code": r["item_code"], "warehouse": r["warehouse"], "qty": str(r["qty"]),
                     "value": str(r["value"]), "difference": str(r["difference"])} for r in self.sle
                    if company in (None, r["company"]) and pair in (None, (r["voucher_type"], r["voucher_no"]))
                    and not ("is_cancelled=0" in query and r["is_cancelled"])]
        if "FROM `tabGL Entry`" in query and "voucher_no" in query:
            self.log.append("GL READ")
            values = list(values)
            company = values.pop(0) if "company=%s" in query else None  # a filter the query leaves out is not applied
            if "voucher_type=%s" in query:
                pairs = {(values[i], values[i + 1]) for i in range(0, len(values), 2)}
            else:  # by number only
                pairs = {(row["voucher_type"], row["voucher_no"]) for row in self.gl if row["voucher_no"] in values}
            net = {}
            live_only = "is_cancelled=0" in query  # #952 Low 9: applied only when the query says so
            for row in self.gl:
                if (company in (None, row["company"]) and (row["voucher_type"], row["voucher_no"]) in pairs
                        and not (live_only and row.get("is_cancelled"))):
                    net[row["account"]] = net.get(row["account"], Decimal(0)) + row["debit"] - row["credit"]
            return [{"account": a, "net": str(n.quantize(Decimal("0.000000001")))} for a, n in net.items()]
        for doctype, names in self.queued.items():
            if f"`tab{doctype}`" in query:
                return [(1,)] if names & set(values) else []
        if "FROM `tabWarehouse` WHERE name=%s" in query:
            return [{"account": self.warehouse_account, "parent_warehouse": None, "lft": 1, "rgt": 2, "company": "Co"}]
        return super().sql(query, values, as_dict)

    def get_single_value(self, *args):
        return "Nos"

    def get_default(self, key):
        assert key == "float_precision"
        return self.float_precision


class Doc(SimpleNamespace):
    numbers = {}

    def insert(self):
        if self.doctype == "Stock Reconciliation":
            self.engine_checks()
        if self.doctype in ("Sales Invoice", "Purchase Invoice") and self.due_date < self.posting_date:
            # point 6: the pinned engine refuses a due date before the posting date (party.py:758-760)
            raise ValueError("Due Date cannot be before Posting / Supplier Invoice Date")
        Doc.numbers[self.doctype] = Doc.numbers.get(self.doctype, 0) + 1
        self.name = f"{self.doctype[:2].upper()}-{Doc.numbers[self.doctype]:03d}"
        return self

    def engine_checks(self):
        """The pinned engine's own checks of an opening stock document at insert (erpnext 15.129.2): any stock ledger
        entry of the pair up to the opening's date and time (stock_reconciliation.py:1097-1144), and a fraction on a
        whole-number stock unit (:95, transaction_base.py:452-517)."""
        db, cutoff = self.engine.db, f"{self.posting_date} {self.posting_time}"
        for row in self.items:
            pair = (row["item_code"], row["warehouse"])
            if any((r["item_code"], r["warehouse"]) == pair and r["at"] <= cutoff and not r["is_cancelled"]
                   for r in db.history):
                raise ValueError("Rows 1: the items already have stock transactions in these warehouses")
            qty = Decimal(row["qty"])
            if row["item_code"] in db.whole_units and qty != qty.to_integral_value():
                raise ValueError("Row 1: Quantity cannot be a fraction")

    def submit(self):
        raise AssertionError("submit() queues entries over 100 lines; the adapter must call _submit()")

    def _submit(self):
        engine = self.engine
        if self.doctype in engine.fail_submit:
            raise ValueError("Row 3: engine text tabJournal Entry Account")
        engine.submitted.append(self.doctype)
        def book(account, debit, credit):
            engine.db.gl.append({"company": self.company, "voucher_type": self.doctype, "voucher_no": self.name,
                                 "account": account, "debit": Decimal(debit), "credit": Decimal(credit)})
        if self.doctype in ("Sales Invoice", "Purchase Invoice"):
            item = self.items[0]
            amount = Decimal(item["rate"]) + engine.skew.get(self.doctype, Decimal(0))
            if self.doctype == "Sales Invoice":
                book(self.debit_to, amount, 0), book(item["income_account"], 0, amount)
            else:
                book(self.credit_to, 0, amount), book(item["expense_account"], amount, 0)
            sales = self.doctype == "Sales Invoice"
            due = engine.due_edit.get(("invoice", self.doctype), self.due_date)
            engine.db.invoices[(self.doctype, self.name)] = {"company": self.company, "due_date": due}
            party = engine.ple_party.get(self.doctype) or (self.customer if sales else self.supplier)
            engine.db.ple.append(engine.ple_edit({
                "company": self.company, "voucher_type": self.doctype, "voucher_no": self.name,
                "party_type": "Customer" if sales else "Supplier", "party": party,
                "account": self.debit_to if sales else self.credit_to, "delinked": 0,
                "amount": amount + engine.ple_skew.get(self.doctype, Decimal(0)),
                "due_date": engine.due_edit.get(("ledger", self.doctype), self.due_date)}))
        elif self.doctype == "Stock Reconciliation":
            for item in self.items:
                value = (Decimal(item["qty"]) * Decimal(item["valuation_rate"])).quantize(Decimal("0.01"))
                book(engine.db.warehouse_account, value, 0), book(self.expense_account, 0, value)
                engine.db.sle.extend(engine.sle_edit([{
                    "company": self.company, "voucher_type": self.doctype, "voucher_no": self.name,
                    "item_code": item["item_code"], "warehouse": item["warehouse"], "is_cancelled": 0,
                    "qty": Decimal(item["qty"]), "value": value, "difference": value}]))
        else:
            for line in self.accounts:
                book(line["account"], line["debit_in_account_currency"], line["credit_in_account_currency"])
        for doctype in engine.queue_after_submit:
            engine.db.queued[doctype].add(self.name)


class Precision:
    def __init__(self, places):
        self.places = places

    def precision(self, field):
        assert field == "qty"
        return self.places


def posting_engine(qty_places=3):
    Doc.numbers = {}
    f = fake_frappe()
    f.db = PostingDB()
    f.submitted, f.skew, f.queue_after_submit, f.made = [], {}, [], []
    f.ple_skew, f.ple_party, f.ple_edit, f.fail_submit = {}, {}, (lambda row: row), set()
    f.sle_edit = lambda rows: rows  # #967 M3: change, add or drop the stock ledger rows a submit makes
    f.due_edit = {}  # point 6: ("invoice" or "ledger", doctype) -> the due date the engine keeps instead

    def get_doc(values):
        doc = Doc(engine=f, flags=SimpleNamespace(), **values)
        f.made.append(doc)
        return doc

    f.get_doc = get_doc
    f.get_all = lambda *a, **k: ["Temporary Opening - Co"]
    f.new_doc = lambda doctype: Precision(qty_places)
    f._ = lambda text: text
    return f


def posting_backend(monkeypatch, f):
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    backend = FrappeImportBackend(lambda: dict(SESSION), bench_evidence=True, frappe_module=f)
    f.db.log.clear()
    names = {"Account": {"1100": "1100 - Debtors", "2100": "2100 - Creditors", "1300": "1300 - Stock",
                         "3000": "3000 - Equity"},
             "Customer": {"C1": "Buyer One"}, "Supplier": {"S1": "Vendor"}, "Warehouse": {"Main": "Main - Co"},
             "Item": {"SKU": "SKU"}}
    backend._docname = lambda tenant, company, target, value: names[target][value]
    return backend


OPENING = {"tenant_id": "t_erp013a", "company": "Co", "posting_date": "2026-01-01", "currency_precision": 2}


def pending(qty="3", ar="60.00", ap="40.00", stock="100.00"):
    return {
        "TrialBalance": [(1, {"account": "1100", "account_type": "Receivable", "debit": ar, "credit": "0"}),
                         (2, {"account": "2100", "account_type": "Payable", "debit": "0", "credit": ap}),
                         (3, {"account": "1300", "account_type": "Stock", "debit": stock, "credit": "0"}),
                         (4, {"account": "3000", "account_type": "Other", "debit": "0", "credit": "120.00"})],
        "AR": [(1, {"customer": "C1", "account": "1100", "amount": ar, "posting_date": "2026-01-01",
                    "currency": "SAR", "due_date": "2026-03-31"})],
        "AP": [(1, {"supplier": "S1", "account": "2100", "amount": ap, "posting_date": "2026-01-01",
                    "currency": "SAR", "due_date": "2026-03-31"})],
        "Stock": [(1, {"item_code": "SKU", "warehouse": "Main", "account": "1300", "qty": qty, "amount": stock})]}


def test_an_opening_posts_through_submit_and_its_ledger_equals_the_trial_balance(monkeypatch):
    f = posting_engine()
    backend = posting_backend(monkeypatch, f)
    vouchers = live_post.post_opening(backend, OPENING, pending())
    assert [v[0] for v in vouchers] == ["Sales Invoice", "Purchase Invoice", "Stock Reconciliation", "Journal Entry"]
    assert f.submitted == [v[0] for v in vouchers]  # B7: every document through _submit, never submit()
    invoice = f.made[0]
    # point 6 (partner's A, 2026-12-31): each line's own due date, never the batch date filled in for it
    assert invoice.posting_date == "2026-01-01" and invoice.due_date == "2026-03-31"


def test_a_ledger_one_cent_off_the_approved_balance_is_refused_and_rolled_back(monkeypatch):
    f = posting_engine()
    f.skew["Sales Invoice"] = Decimal("-0.01")
    backend = posting_backend(monkeypatch, f)
    with pytest.raises(ImportFailure) as exc:
        with backend.transaction():
            live_post.post_opening(backend, OPENING, pending())
    # B2 item 3: the approved row of the account that differs (the temporary account has none)
    assert (exc.value.code, exc.value.where) == ("IMP-RECONCILE", {"list": "TrialBalance", "rows": [1],
                                                                   "not_named": ["field"]})
    assert "COMMIT" not in f.db.log and f.db.log[-1] == "ROLLBACK"


def test_another_documents_ledger_rows_never_count_for_this_opening(monkeypatch):
    """L1 and the voucher filter: the same number under another type or company, and another voucher."""
    f = posting_engine()
    backend = posting_backend(monkeypatch, f)
    for row in ({"company": "Co", "voucher_type": "Journal Entry", "voucher_no": "JE-OTHER"},
                {"company": "Co", "voucher_type": "Payment Entry", "voucher_no": "SA-001"},
                {"company": "Other Co", "voucher_type": "Sales Invoice", "voucher_no": "SA-001"}):
        f.db.gl.append({**row, "account": "1100 - Debtors", "debit": Decimal("5.00"), "credit": Decimal(0)})
    assert len(live_post.post_opening(backend, OPENING, pending())) == 4
    # A short posting is not made up by another document's rows on the same account.
    f2 = posting_engine()
    f2.skew["Sales Invoice"] = Decimal("-5.00")
    f2.db.gl.append({"company": "Co", "voucher_type": "Journal Entry", "voucher_no": "JE-OTHER",
                     "account": "1100 - Debtors", "debit": Decimal("5.00"), "credit": Decimal(0)})
    f2.db.gl.append({"company": "Co", "voucher_type": "Journal Entry", "voucher_no": "JE-OTHER",
                     "account": "Temporary Opening - Co", "debit": Decimal(0), "credit": Decimal("5.00")})
    with pytest.raises(ImportFailure) as exc:
        live_post.post_opening(posting_backend(monkeypatch, f2), OPENING, pending())
    assert exc.value.code == "IMP-RECONCILE"


@pytest.mark.parametrize("doctype", ["Repost Item Valuation", "Submission Queue"])
def test_a_voucher_the_engine_would_finish_later_is_refused(monkeypatch, doctype):
    f = posting_engine()
    f.queue_after_submit.append(doctype)
    with pytest.raises(ImportFailure) as exc:
        live_post.post_opening(posting_backend(monkeypatch, f), OPENING, pending())
    assert exc.value.code == "IMP-RECOVERY"


def test_stock_on_a_warehouse_booked_to_another_account_is_refused_before_it_posts(monkeypatch):
    """B6: the engine books the warehouse's account, not the row's; they must be the same."""
    f = posting_engine()
    f.db.warehouse_account = "1310 - Other Stock"
    with pytest.raises(ImportFailure) as exc:
        live_post.post_opening(posting_backend(monkeypatch, f), OPENING, pending())
    assert (exc.value.code, exc.value.where) == ("IMP-RECONCILE", {"list": "Stock", "rows": [1], "field": "account"})
    assert "Stock Reconciliation" not in f.submitted


@pytest.mark.parametrize("qty,places,site,refused", [
    ("1.2345", 3, "3", True), ("1.2340", 3, "3", False), ("2", 3, None, False), ("1.23456", 5, "5", False),
    ("1.5", 0, "3", True), ("1", None, "3", True),
    # #952 M1: the stock ledger keeps `cint(float_precision) or 2` (stock_ledger.py:792): unset on our sites
    ("12.345", 3, None, True), ("12.345", 3, "", True), ("12.345", 3, "0", True), ("12.34", 3, None, False),
    ("12.345", 3, "3", False), ("12.345", 5, "2", True), ("1.5", 3, "not a number", True), ("1.5", 3, "-1", True)])
def test_a_quantity_finer_than_the_engine_keeps_is_refused_with_its_row(monkeypatch, qty, places, site, refused):
    """L4: the engine rounds a quantity to the field's precision (stock_reconciliation.py:979); #952 M1: the
    smaller of that and the stock ledger's precision counts."""
    f = posting_engine(qty_places=places)
    f.db.float_precision = site
    backend = posting_backend(monkeypatch, f)
    amount = str((Decimal(qty) * 10).quantize(Decimal("0.01")))
    if refused:
        with pytest.raises(ImportFailure) as exc:
            live_post.post_opening(backend, OPENING, pending(qty=qty, stock=amount))
        assert (exc.value.code, exc.value.where) == ("IMP-NUMBER", {"list": "Stock", "rows": [1], "field": "qty"})
        # F1/F2 round: every stock line is checked before any opening document is made, invoices included
        assert f.submitted == [] and "IMP-PRECISION" != exc.value.code
    else:
        assert len(live_post.post_opening(backend, OPENING, pending(qty=qty, stock=amount))) == 4
