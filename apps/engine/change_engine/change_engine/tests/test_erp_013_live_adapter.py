"""ERP-013 slice B offline: the live adapter's transaction, switch, refusals and posting arithmetic.

A small stand-in for the engine's database object records every statement; nothing here proves engine
behaviour (that is test_erp_013_live_bench.py on a real bench). Synthetic data only.
"""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from change_engine import hooks
from change_engine.importer import ImportFailure, live, live_post
from change_engine.importer.live import FrappeImportBackend
from change_engine.importer.live_schema import ensure_tables


class Callbacks:
    def __init__(self):
        self._functions = []

    def add(self, fn):
        self._functions.append(fn)

    def run(self):
        while self._functions:
            self._functions.pop(0)()

    def reset(self):
        self._functions.clear()


class FakeDB:
    def __init__(self):
        self.log, self.answers = [], {}
        self.before_commit, self.after_commit = Callbacks(), Callbacks()
        self.transaction_writes, self.auto_commit_on_many_writes = 0, False
        self.fail_rollback = False
        self.existing = set()

    def sql(self, query, values=(), as_dict=False):
        self.log.append(" ".join(query.split()))
        for marker, answer in self.answers.items():
            if marker in query:
                return answer
        return []

    def commit(self):
        self.before_commit.run()
        self.log.append("COMMIT")
        self.after_commit.reset()

    def rollback(self):
        if self.fail_rollback:
            raise RuntimeError("engine text: lost connection to tabGL Entry")
        self.before_commit.reset()
        self.after_commit.reset()
        self.log.append("ROLLBACK")

    def exists(self, doctype, name):
        return (doctype, name) in self.existing

    def get_value(self, *args, **kwargs):
        return "SAR"


class PermissionError_(Exception):
    pass


class DuplicateEntryError_(Exception):
    pass


def fake_frappe(user="owner@example.invalid"):
    return SimpleNamespace(db=FakeDB(), flags={}, local=SimpleNamespace(message_log=[]), conf={"tenant_id": "t_erp013a"},
                           session=SimpleNamespace(user=user), PermissionError=PermissionError_,
                           DuplicateEntryError=DuplicateEntryError_)


SESSION = {"user_id": "owner@example.invalid", "human": True, "tenant_id": "t_erp013a",
           "companies": ["Synthetic Trading"], "capabilities": ["opening_import"]}


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setenv("CHANGE_ENGINE_ENV", "test")
    return FrappeImportBackend(lambda: dict(SESSION), bench_evidence=True, frappe_module=fake_frappe())


# -- item 6: switched off -------------------------------------------------------------------------------
def test_live_posting_is_switched_off_by_default(monkeypatch):
    assert live.LIVE_POSTING_ALLOWED is False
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
    assert hooks.after_migrate == ["change_engine.importer.live_schema.ensure_tables"]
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
    assert shown["code"] == code and shown["where"] == where
    assert "tab" not in str(shown) and "Synthetic buyer" not in str(shown)


@pytest.mark.parametrize("entity,field", [("Item", "item_code"), ("Customer", "customer_name"),
                                          ("Supplier", "supplier_name")])
def test_a_site_wide_master_the_importer_did_not_make_for_this_company_is_refused(backend, entity, field):
    backend.frappe.db.exists = lambda doctype, filters: doctype == entity and filters == {field: "Delta"}
    backend._master_values = lambda *a: {}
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
    row = {"posting_date": "2026-01-01", "currency": "SAR", "amount": Decimal("12.34")}
    invoice = live_post._invoice("AR", "Co", row, "C1", "1100 - Debtors - CO", "Temp", "Main", "Nos")
    assert invoice["debit_to"] == "1100 - Debtors - CO" and invoice["is_opening"] == "Yes"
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
