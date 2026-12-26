"""Exercise the registered hooks and the outbox using separate transaction connections."""

import importlib
import json
import logging
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest

from change_engine import hooks
from change_engine.adapter import record_events as _record_events
from change_engine.adapter.record_events import (
    RECORD_ENTITIES,
    RECORD_HOOKS,
    _import_evstream,
    outbox_metrics,
    resolve_subject_id,
)

_evstream = _import_evstream()
_TEST_SINK = "change_engine.test_sink.append"
MemoryStore = _evstream.MemoryStore
validate_event = _evstream.validate_event


class Database:
    """Use SQLite for real commits and rollbacks with real per-DB threading locks."""

    _locks_guard = threading.Lock()
    _db_locks: dict[str, threading.Lock] = {}

    def __init__(self, path, *, create_tables: bool = True):
        self.path = str(path)
        self.connection = sqlite3.connect(self.path, check_same_thread=False, timeout=10.0)
        if create_tables:
            self.connection.executescript("""
                CREATE TABLE IF NOT EXISTS document (name TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS `tabChange Engine Event Outbox` (
                    position INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL UNIQUE,
                    payload TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT NULL,
                    dead_lettered_at TEXT NULL
                );
                CREATE TABLE IF NOT EXISTS `tabChange Engine Event Subject` (
                    subject_id TEXT PRIMARY KEY,
                    entity TEXT NOT NULL,
                    record_name TEXT NOT NULL,
                    live INTEGER NULL DEFAULT 1,
                    UNIQUE(entity, record_name, live)
                );
            """)
        with self._locks_guard:
            self._lock = self._db_locks.setdefault(self.path, threading.Lock())
        self.held_locks: set[str] = set()
        self.fail_commit = False

    def sql(self, query, params=()):
        if "GET_LOCK" in query:
            key = params[0]
            if self._lock.acquire(blocking=False):
                self.held_locks.add(key)
                return [(1,)]
            return [(0,)]
        if "RELEASE_LOCK" in query:
            key = params[0]
            if key in self.held_locks:
                self.held_locks.remove(key)
                self._lock.release()
            return [(1,)]
        return self.connection.execute(query.replace("%s", "?"), params).fetchall()

    def commit(self):
        if self.fail_commit:
            raise ConnectionError("database acknowledgment lost")
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()


class Document(dict):
    doctype = "Sales Order"
    name = "ERPNext-customer-private-key"

    def __init__(self, *args, prior=None, **fields):
        super().__init__(*args, **fields)
        self._prior = prior

    def get_doc_before_save(self):
        return self._prior


class FrappeLikeDocument:
    """A real engine document is not a dict: it offers get() and as_dict() only."""

    doctype = "Sales Order"

    def __init__(self, name, prior=None, **fields):
        self.name = name
        self._prior = prior
        self._fields = fields

    def get(self, key, default=None):
        return self._fields.get(key, default)

    def as_dict(self):
        return json.loads(json.dumps(self._fields))

    def get_doc_before_save(self):
        return self._prior


def invoke_hook(doc, method, *args):
    path = hooks.doc_events[doc.doctype][method]
    module, name = path.rsplit(".", 1)
    getattr(importlib.import_module(module), name)(doc, method, *args)


@pytest.fixture
def sites(tmp_path, monkeypatch):
    connections = []
    engine = SimpleNamespace(
        conf={},
        local=SimpleNamespace(),
        flags=SimpleNamespace(in_install=False, in_migrate=False, in_patch=False),
        session=SimpleNamespace(user="frappe-private@example.invalid"),
    )
    monkeypatch.setitem(sys.modules, "frappe", engine)
    # The shipped allow-list is empty (no reviewed sink yet); tests allow one fake test sink.
    monkeypatch.setattr(_record_events, "_REVIEWED_SINKS", frozenset({_TEST_SINK}))

    def select(tenant, *, worker=False, create_tables=True):
        # Each worker owns a separate connection to its site's database.
        database = Database(tmp_path / tenant, create_tables=create_tables)
        connections.append(database.connection)
        engine.conf = {"tenant_id": tenant, "db_name": tenant}
        if worker:
            engine.conf["record_event_sink"] = "change_engine.test_sink.append"
        engine.db = database
        return database

    yield engine, select
    for connection in connections:
        connection.close()


def run_publisher(engine, append, **kwargs):
    engine.get_attr = lambda path: {"change_engine.test_sink.append": append}[path]
    path, = hooks.scheduler_events["all"]
    module, name = path.rsplit(".", 1)
    return getattr(importlib.import_module(module), name)(**kwargs)


def test_hooks_module_imports_no_adapter_at_load_and_matches_registry():
    assert set(hooks._RECORD_DOCTYPES) == set(RECORD_ENTITIES)
    assert set(hooks._RECORD_HOOK_METHODS) == set(RECORD_HOOKS)
    change_engine_root = str(Path(__file__).resolve().parents[2])
    env = {**os.environ, "PYTHONPATH": change_engine_root}
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, change_engine.hooks; "
            "assert not any(m.startswith('change_engine.adapter') for m in sys.modules)",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_lifecycle_hooks_deliver_contract_events_with_delete_and_rename(sites):
    engine, select = sites
    db = select("t_alpha")
    draft = Document(docstatus=0, tenant_id="t_foreign", customer="t_foreign")
    invoke_hook(draft, "after_insert")
    invoke_hook(draft, "on_update")  # The insert also runs on_update.
    invoke_hook(Document({**draft, "grand_total": 150}, prior=draft), "on_update")
    submitted = Document(prior=draft, docstatus=1)
    invoke_hook(submitted, "on_update")  # The submit also runs on_update.
    invoke_hook(submitted, "on_submit")
    invoke_hook(Document(prior=submitted, docstatus=1, notes="updated"), "on_update_after_submit")

    # Rename keeps the exact same surrogate subject.id and updates the reverse map.
    renamed = Document(docstatus=1)
    renamed.name = "ERPNext-renamed-key"
    invoke_hook(renamed, "after_rename", draft.name, renamed.name, False)

    invoke_hook(Document(prior=submitted, docstatus=2), "on_cancel")
    amended = Document(amended_from=renamed.name, docstatus=0)
    amended.name = "new-document-1"
    invoke_hook(amended, "after_insert")
    invoke_hook(amended, "on_trash")
    db.commit()

    select("t_alpha", worker=True)
    store = MemoryStore()
    assert run_publisher(engine, store.append) == 8
    events = store.read("t_alpha")
    assert [event["type"] for event in events] == [
        "sales_order.created",
        "sales_order.updated",
        "sales_order.submitted",
        "sales_order.updated",
        "sales_order.updated",
        "sales_order.cancelled",
        "sales_order.created",
        "sales_order.deleted",
    ]
    assert [event["sequence"] for event in events] == list(range(1, 9))
    assert all(validate_event(event).ok for event in events)
    assert all(event["actor"]["kind"] == "user" for event in events)

    orig_subject_id = events[0]["subject"]["id"]
    assert orig_subject_id.startswith("rec_")
    # Same surrogate ID across update, submit, rename, and amendment link.
    assert events[4]["subject"]["id"] == orig_subject_id
    assert events[4]["data"]["changed_fields"] == ["name"]
    assert events[1]["data"]["changed_fields"] == ["grand_total"]
    assert events[2]["data"]["changes"] == {"status": "submitted"}
    assert events[6]["data"]["amended_from_id"] == orig_subject_id
    assert events[6]["subject"]["id"] != orig_subject_id
    assert events[7]["subject"]["id"] == events[6]["subject"]["id"]
    assert events[7]["data"]["deleted"] is True
    # Bidirectional mapping resolves renamed and deleted records cleanly.
    assert resolve_subject_id(db, orig_subject_id) == ("sales_order", "ERPNext-renamed-key")
    assert resolve_subject_id(db, events[6]["subject"]["id"]) == ("sales_order", "new-document-1")

    visible = json.dumps(events).lower()
    for marker in ("frappe", "erpnext", "t_foreign", "private", "renamed"):
        assert marker not in visible


def test_rollback_and_uncommitted_changes_never_reach_the_stream(sites):
    engine, select = sites
    db = select("t_alpha")
    db.sql("INSERT INTO document VALUES (%s)", ("rolled_back",))
    invoke_hook(Document(), "after_insert")

    select("t_alpha", worker=True)
    store = MemoryStore()
    assert run_publisher(engine, store.append) == 0
    db.rollback()
    assert run_publisher(engine, store.append) == 0
    assert store.read("t_alpha") == []
    assert db.sql("SELECT * FROM document") == []


def test_duplicate_delivery_reuses_the_id_when_the_outbox_ack_fails(sites):
    engine, select = sites
    db = select("t_alpha")
    invoke_hook(Document(), "after_insert")
    invoke_hook(Document(prior=Document(docstatus=0), docstatus=0), "on_update")
    db.commit()

    worker = select("t_alpha", worker=True)
    store = MemoryStore()
    worker.fail_commit = True
    with pytest.raises(ConnectionError):
        run_publisher(engine, store.append)
    delivered = store.read("t_alpha")
    assert len(delivered) == 1
    assert delivered[0]["type"] == "sales_order.created"
    worker.fail_commit = False
    assert run_publisher(engine, store.append) == 2
    first, second = store.read("t_alpha")
    assert first == delivered[0]
    assert second["type"] == "sales_order.updated"
    assert run_publisher(engine, store.append) == 0


def test_events_stay_with_the_site_database_and_its_trusted_tenant(sites):
    engine, select = sites
    alpha = select("t_alpha")
    invoke_hook(Document(tenant_id="t_bravo"), "after_insert")
    alpha.commit()
    bravo = select("t_bravo")
    invoke_hook(Document(tenant_id="t_alpha"), "after_insert")
    bravo.commit()

    store = MemoryStore()
    select("t_alpha", worker=True)
    engine.conf["tenant_id"] = "t_bravo"
    with pytest.raises(RuntimeError, match="tenant mismatch"):
        run_publisher(engine, store.append)
    assert store.read("t_alpha") == store.read("t_bravo") == []
    select("t_alpha", worker=True)
    assert run_publisher(engine, store.append) == 1
    assert store.read("t_bravo") == []
    select("t_bravo", worker=True)
    assert run_publisher(engine, store.append) == 1
    first, second = store.read("t_alpha")[0], store.read("t_bravo")[0]
    assert first["tenant_id"] == "t_alpha" and second["tenant_id"] == "t_bravo"
    assert first["event_id"] != second["event_id"]
    assert first["subject"]["id"] != second["subject"]["id"]


@pytest.mark.parametrize(("doctype", "event_type"), [
    ("Delivery Note", "delivery_note"),
    ("Stock Entry", "stock_entry"),
    ("Stock Reconciliation", "stock_reconciliation"),
    ("Journal Entry", "journal_entry"),
    ("Item Price", "item_price"),
    ("Warehouse", "warehouse"),
])
def test_trading_documents_are_tracked(sites, doctype, event_type):
    engine, select = sites
    db = select("t_alpha")
    doc = Document()
    doc.doctype = doctype
    invoke_hook(doc, "after_insert")
    db.commit()

    select("t_alpha", worker=True)
    store = MemoryStore()
    assert run_publisher(engine, store.append) == 1
    assert store.read("t_alpha")[0]["type"] == f"{event_type}.created"


def test_missing_or_invalid_tenant_rejects_the_write(sites):
    engine, select = sites
    db = select("t_alpha")
    del engine.conf["tenant_id"]
    with pytest.raises(RuntimeError, match="missing or invalid"):
        invoke_hook(Document(tenant_id="t_alpha"), "after_insert")
    engine.conf["tenant_id"] = "invalid-tenant"
    with pytest.raises(RuntimeError, match="missing or invalid"):
        invoke_hook(Document(), "after_insert")
    assert db.sql("SELECT * FROM `tabChange Engine Event Outbox`") == []


@pytest.mark.parametrize("acknowledge", [
    lambda event: {**event, "sequence": 1, "tenant_id": "t_bravo"},
    lambda event: event,
])
def test_invalid_sink_acknowledgment_keeps_the_event_pending(sites, acknowledge):
    engine, select = sites
    db = select("t_alpha")
    invoke_hook(Document(), "after_insert")
    db.commit()

    select("t_alpha", worker=True)
    with pytest.raises(RuntimeError, match="invalid acknowledgment"):
        run_publisher(engine, acknowledge)
    store = MemoryStore()
    assert run_publisher(engine, store.append) == 1
    assert store.read("t_alpha")[0]["type"] == "sales_order.created"


def test_poison_row_quarantined_and_does_not_block_valid_events(sites):
    engine, select = sites
    db = select("t_alpha")
    db.sql(
        "INSERT INTO `tabChange Engine Event Outbox` (event_id, payload) VALUES (%s, %s)",
        ("01J8ZK30000000000000000000", "{corrupt-json"),
    )
    bad_ack_doc = Document()
    bad_ack_doc.name = "bad-ack-doc"
    invoke_hook(bad_ack_doc, "after_insert")
    good_doc = Document()
    good_doc.name = "good-doc"
    invoke_hook(good_doc, "after_insert")
    db.commit()

    select("t_alpha", worker=True)
    store = MemoryStore()
    # Corrupt JSON row dead-letters automatically, bad-ack fails on attempt 1..1 until max_attempts=2,
    # then dead-letters on attempt 2 so good_doc delivers immediately.
    def flaky_append(ev):
        if "bad" in str(resolve_subject_id(db, ev["subject"]["id"])):
            raise _evstream.EventError("EVS-ENV-002", "sink rejected poison payload")
        return store.append(ev)

    with pytest.raises(_evstream.EventError, match="sink rejected"):
        run_publisher(engine, flaky_append, max_attempts=2)
    assert run_publisher(engine, flaky_append, max_attempts=2) == 1
    assert len(store.read("t_alpha")) == 1
    assert resolve_subject_id(db, store.read("t_alpha")[0]["subject"]["id"]) == ("sales_order", "good-doc")
    dead = db.sql(
        "SELECT event_id, dead_lettered_at FROM `tabChange Engine Event Outbox` WHERE dead_lettered_at IS NOT NULL"
    )
    assert len(dead) == 2


def test_changed_fields_work_on_real_non_dict_documents(sites):
    engine, select = sites
    db = select("t_alpha")
    row = {"name": "r1", "item_code": "A", "qty": 1, "modified": "2026-01-01 09:00:00", "idx": 1}
    before = FrappeLikeDocument(
        "SO-1", docstatus=0, grand_total=100, modified="2026-01-01 09:00:00", items=[row],
    )
    invoke_hook(FrappeLikeDocument("SO-1", docstatus=0), "after_insert")
    # Saving stamps every child row with a new modified time; that alone is not a change.
    stamped = {**row, "modified": "2026-01-02 09:00:00"}
    invoke_hook(FrappeLikeDocument(
        "SO-1", prior=before, docstatus=0, grand_total=150, notes="x",
        modified="2026-01-02 09:00:00", items=[stamped],
    ), "on_update")
    invoke_hook(FrappeLikeDocument(
        "SO-1", prior=before, docstatus=0, grand_total=100, modified="2026-01-02 09:00:00",
        items=[{**stamped, "qty": 2}],
    ), "on_update")
    db.commit()

    select("t_alpha", worker=True)
    store = MemoryStore()
    assert run_publisher(engine, store.append) == 3
    events = store.read("t_alpha")
    assert events[1]["data"]["changed_fields"] == ["grand_total", "notes"]
    assert events[2]["data"]["changed_fields"] == ["items"]


def test_recreating_a_deleted_name_gets_a_new_subject_id(sites):
    engine, select = sites
    db = select("t_alpha")
    doc = Document()
    doc.name = "CUST-1"
    invoke_hook(doc, "after_insert")
    invoke_hook(doc, "on_trash")
    invoke_hook(doc, "after_insert")  # The same name is created again later.
    edited = Document(prior=Document(docstatus=0), docstatus=0, notes="x")
    edited.name = "CUST-1"
    invoke_hook(edited, "on_update")
    db.commit()

    select("t_alpha", worker=True)
    store = MemoryStore()
    assert run_publisher(engine, store.append) == 4
    created, deleted, recreated, updated = store.read("t_alpha")
    assert created["subject"]["id"] == deleted["subject"]["id"]
    assert recreated["subject"]["id"] != deleted["subject"]["id"]
    assert updated["subject"]["id"] == recreated["subject"]["id"]
    assert resolve_subject_id(db, deleted["subject"]["id"]) == ("sales_order", "CUST-1")
    assert resolve_subject_id(db, recreated["subject"]["id"]) == ("sales_order", "CUST-1")
    live = db.sql("SELECT subject_id FROM `tabChange Engine Event Subject` WHERE live = 1")
    assert live == [(recreated["subject"]["id"],)]


def test_transient_sink_failures_never_dead_letter_an_event(sites):
    engine, select = sites
    db = select("t_alpha")
    for name in ("first", "second"):
        doc = Document()
        doc.name = name
        invoke_hook(doc, "after_insert")
    db.commit()

    select("t_alpha", worker=True)

    def down(_event):
        raise ConnectionError("sink unavailable")

    for _ in range(4):  # Far past max_attempts: an outage must not lose events.
        with pytest.raises(ConnectionError):
            run_publisher(engine, down, max_attempts=2)
    assert db.sql("SELECT COUNT(*) FROM `tabChange Engine Event Outbox` WHERE dead_lettered_at IS NOT NULL") == [(0,)]
    assert db.sql("SELECT attempts, last_error FROM `tabChange Engine Event Outbox` ORDER BY position")[0] == (
        4, "sink unavailable",
    )

    store = MemoryStore()
    assert run_publisher(engine, store.append, max_attempts=2) == 2
    names = [resolve_subject_id(db, e["subject"]["id"])[1] for e in store.read("t_alpha")]
    assert names == ["first", "second"]


def test_outbox_patch_does_not_swallow_ddl_errors():
    patch = importlib.import_module("change_engine.patches.erp_009_create_event_outbox")
    statements = []

    class Db:
        def sql_ddl(self, statement):
            statements.append(statement)
            if "ADD COLUMN" in statement:
                raise RuntimeError("ddl failed")

    sys.modules["frappe"] = SimpleNamespace(db=Db())
    try:
        with pytest.raises(RuntimeError, match="ddl failed"):
            patch.execute()
    finally:
        del sys.modules["frappe"]

    statements.clear()
    Db.sql_ddl = lambda self, statement: statements.append(statement)
    sys.modules["frappe"] = SimpleNamespace(db=Db())
    try:
        patch.execute()
    finally:
        del sys.modules["frappe"]
    assert any("live TINYINT" in statement for statement in statements)


def test_drains_more_than_100_rows_in_single_tick(sites):
    engine, select = sites
    db = select("t_alpha")
    for idx in range(150):
        doc = Document()
        doc.name = f"SO-{idx:04d}"
        invoke_hook(doc, "after_insert")
    db.commit()

    select("t_alpha", worker=True)
    store = MemoryStore()
    assert run_publisher(engine, store.append) == 150
    assert len(store.read("t_alpha", limit=200)) == 150


def test_pre_migrate_skips_during_migration_and_fails_closed_otherwise(sites):
    engine, select = sites
    select("t_unmigrated", worker=True, create_tables=False)
    assert run_publisher(engine, MemoryStore().append) == 0

    engine.flags.in_migrate = True
    invoke_hook(Document(), "after_insert")
    engine.flags.in_migrate = False

    with pytest.raises(RuntimeError, match="missing; run bench migrate"):
        invoke_hook(Document(), "after_insert")


def test_concurrent_publishers_serialize_with_advisory_lock_without_duplicates(sites, monkeypatch):
    engine, select = sites
    db = select("t_alpha")
    for idx in range(40):
        doc = Document()
        doc.name = f"CONC-{idx:03d}"
        invoke_hook(doc, "after_insert")
    db.commit()

    store = MemoryStore()
    store_lock = threading.Lock()
    entered = threading.Event()
    proceed = threading.Event()
    results: list[int] = []
    errors: list[BaseException] = []

    def synchronized_append(event):
        entered.set()
        proceed.wait(timeout=5.0)
        with store_lock:
            return store.append(event)

    def make_worker_frappe():
        wdb = Database(db.path)
        return SimpleNamespace(
            conf={"tenant_id": "t_alpha", "db_name": "t_alpha", "record_event_sink": "change_engine.test_sink.append"},
            local=SimpleNamespace(),
            flags=SimpleNamespace(in_install=False, in_migrate=False, in_patch=False),
            session=SimpleNamespace(user="frappe-private@example.invalid"),
            db=wdb,
            get_attr=lambda p: synchronized_append,
        )

    from change_engine.adapter import record_events

    worker_one = make_worker_frappe()
    worker_two = make_worker_frappe()

    # Start worker 1, wait until it holds GET_LOCK inside append, then launch worker 2.
    def run_w1():
        sys.modules["frappe"] = worker_one
        try:
            results.append(record_events.publish_pending())
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)
        finally:
            worker_one.db.connection.close()

    t1 = threading.Thread(target=run_w1)
    t1.start()
    assert entered.wait(timeout=5.0)
    # While worker 1 holds the DB advisory lock, worker 2 skips immediately with 0.
    sys.modules["frappe"] = worker_two
    try:
        second_count = record_events.publish_pending()
    finally:
        worker_two.db.connection.close()
        proceed.set()
        t1.join(timeout=10.0)

    assert not errors
    assert second_count == 0
    assert results == [40]
    assert len(store.read("t_alpha")) == 40
    assert [e["sequence"] for e in store.read("t_alpha")] == list(range(1, 41))


def test_hooks_and_outbox_work_when_evstream_is_absent_from_sys_modules_and_path(sites, monkeypatch):
    """Simulate a Frappe bench container where evstream is neither installed nor on sys.path."""
    engine, select = sites
    db = select("t_bench")

    # Block evstream in sys.modules and strip any services/blueprint/events paths.
    for mod_name in list(sys.modules):
        if mod_name == "evstream" or mod_name.startswith("evstream."):
            monkeypatch.setitem(sys.modules, mod_name, None)
    monkeypatch.setitem(sys.modules, "evstream", None)
    monkeypatch.delenv("ORRERY_EVSTREAM_DIR", raising=False)
    monkeypatch.setattr(
        sys,
        "path",
        [p for p in sys.path if "services/blueprint/events" not in p.replace("\\", "/")],
    )

    cust = FrappeLikeDocument("CUST-BENCH-1", docstatus=0, customer_name="Bench Co")
    cust.doctype = "Customer"
    invoke_hook(cust, "after_insert")
    updated = FrappeLikeDocument("CUST-BENCH-1", prior=cust, docstatus=0, customer_name="Bench Co Ltd")
    updated.doctype = "Customer"
    invoke_hook(updated, "on_update")
    invoke_hook(updated, "on_trash")
    db.commit()

    select("t_bench", worker=True)
    received: list[dict] = []

    def standalone_sink(event):
        received.append(event)
        return {"event_id": event["event_id"], "tenant_id": event["tenant_id"], "sequence": len(received)}

    assert run_publisher(engine, standalone_sink) == 3
    assert [e["type"] for e in received] == ["customer.created", "customer.updated", "customer.deleted"]
    assert received[1]["data"]["changed_fields"] == ["customer_name"]
    assert received[2]["data"]["deleted"] is True

    # Verify every event emitted without evstream validates cleanly against the evstream contract.
    for idx, ev in enumerate(received, start=1):
        stamped = {**ev, "sequence": idx}
        res = validate_event(stamped)
        assert res.ok, res.as_dict()


def test_subprocess_without_evstream_runs_hooks_and_quarantines_rejections(tmp_path):
    """Run in an isolated subprocess with a meta_path blocker rejecting every evstream import."""
    change_engine_root = str(Path(__file__).resolve().parents[2])
    db_file = str(tmp_path / "isolated.sqlite")
    script = f"""
import importlib, importlib.abc, json, sqlite3, sys
from types import SimpleNamespace

class BlockEvstream(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname == "evstream" or fullname.startswith("evstream."):
            raise ModuleNotFoundError("blocked evstream import in bench simulation")
        return None

sys.meta_path.insert(0, BlockEvstream())

import change_engine.hooks as hooks
import change_engine.adapter.record_events as record_events
from change_engine.adapter.record_events import RecordEventError, publish_pending

record_events._REVIEWED_SINKS = frozenset({{"change_engine.test_sink.sink"}})

conn = sqlite3.connect({db_file!r})
conn.executescript('''
    CREATE TABLE `tabChange Engine Event Outbox` (
        position INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id TEXT NOT NULL UNIQUE,
        payload TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        last_error TEXT NULL,
        dead_lettered_at TEXT NULL
    );
    CREATE TABLE `tabChange Engine Event Subject` (
        subject_id TEXT PRIMARY KEY,
        entity TEXT NOT NULL,
        record_name TEXT NOT NULL,
        live INTEGER NULL DEFAULT 1,
        UNIQUE(entity, record_name, live)
    );
''')

class Db:
    def sql(self, query, params=()):
        if "GET_LOCK" in query or "RELEASE_LOCK" in query:
            return [(1,)]
        return conn.execute(query.replace("%s", "?"), params).fetchall()
    def commit(self):
        conn.commit()
    def rollback(self):
        conn.rollback()

delivered = []
def sink(ev):
    if ev["type"] == "sales_order.created":
        raise RecordEventError("EVS-ENV-002", "rejected")
    delivered.append(ev)
    return {{"event_id": ev["event_id"], "tenant_id": ev["tenant_id"], "sequence": len(delivered)}}

engine = SimpleNamespace(
    conf={{"tenant_id": "t_iso", "db_name": "t_iso", "record_event_sink": "change_engine.test_sink.sink"}},
    local=SimpleNamespace(),
    flags=SimpleNamespace(in_install=False, in_migrate=False, in_patch=False),
    session=SimpleNamespace(user="Administrator"),
    db=Db(),
    get_attr=lambda p: sink,
)
sys.modules["frappe"] = engine

def call_hook(doctype, name, method):
    path = hooks.doc_events[doctype][method]
    mod, fn = path.rsplit(".", 1)
    doc = SimpleNamespace(doctype=doctype, name=name, get=lambda k, d=None: d, get_doc_before_save=lambda: None)
    getattr(importlib.import_module(mod), fn)(doc, method)

call_hook("Sales Order", "SO-BAD", "after_insert")
call_hook("Customer", "CUST-OK", "after_insert")
conn.commit()

# First tick fails on poison Sales Order; second tick quarantines it and delivers Customer.
try:
    publish_pending(max_attempts=2)
    raise AssertionError("expected RecordEventError")
except RecordEventError:
    pass
assert publish_pending(max_attempts=2) == 1
assert len(delivered) == 1 and delivered[0]["type"] == "customer.created"
assert "evstream" not in sys.modules
print(json.dumps(delivered[0]))
"""
    env = {k: v for k, v in os.environ.items() if k != "ORRERY_EVSTREAM_DIR"}
    env["PYTHONPATH"] = change_engine_root
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, check=False)
    assert proc.returncode == 0, proc.stderr
    emitted = json.loads(proc.stdout.strip().splitlines()[-1])
    res = validate_event({**emitted, "sequence": 1})
    assert res.ok, res.as_dict()


def test_dead_letter_and_unset_sink_emit_operator_warnings_and_metrics(sites, caplog):
    """Quarantined rows and unconfigured-sink backlogs expose counts and warning logs."""
    engine, select = sites
    unmigrated = select("t_empty", create_tables=False)
    assert outbox_metrics(unmigrated) == {"pending": 0, "dead_lettered": 0}

    db = select("t_ops")
    doc = Document()
    doc.name = "CUST-BACKLOG-1"
    invoke_hook(doc, "after_insert")
    db.commit()
    assert outbox_metrics(db) == {"pending": 1, "dead_lettered": 0}

    # Publishing with record_event_sink unset must warn instead of returning 0 silently.
    from change_engine.adapter import record_events
    with caplog.at_level(logging.WARNING, logger="change_engine.adapter.record_events"):
        assert record_events.publish_pending() == 0
    assert any("record_event_sink is unset; 1 record event(s) remain pending" in r.message for r in caplog.records)

    # Dead-lettering a corrupt payload must log a warning and increment dead_lettered count.
    db.sql(
        "INSERT INTO `tabChange Engine Event Outbox` (event_id, payload) VALUES (%s, %s)",
        ("01J8ZK30000000000000000099", "{corrupt"),
    )
    db.commit()
    caplog.clear()
    select("t_ops", worker=True)
    store = MemoryStore()
    with caplog.at_level(logging.WARNING, logger="change_engine.adapter.record_events"):
        assert run_publisher(engine, store.append) == 1
    assert outbox_metrics() == {"pending": 0, "dead_lettered": 1}
    assert any("01J8ZK30000000000000000099 dead-lettered" in r.message for r in caplog.records)
    assert not any("CUST-BACKLOG-1" in r.message for r in caplog.records)


# ERP-045: the configured sink path is checked before anything is imported or called.
_REFUSED_SINK_PATHS = [
    "erpnext.accounts.utils.append",
    "hrms.hr.utils.append",
    "frappe.get_attr",
    "change_engine_evil.append",
    "erpnext.change_engine.append",
    "change_engine",
    "change_engine.",
    ".change_engine.append",
    "change_engine..append",
    "change_engine.__init__.append",
    "change_engine.adapter.__builtins__",
    " change_engine.append",
    "change_engine.append\n",
    "Change_Engine.append",
    "change_engine.app/end",
    ["change_engine.append"],
    # In-package callables that are not reviewed sinks: the proof imports ERPNext when called.
    "change_engine.proofs.phase0_bench_proof.proof_2_reconciled_trading_transaction",
    "change_engine.adapter.record_events.outbox_metrics",
    "change_engine.adapter.sinks.record_store.append",
    # Near misses of the allow-listed test sink: Cyrillic a, whitespace, case.
    "change_engine.test_sink.\u0430ppend",
    _TEST_SINK + " ",
    _TEST_SINK.upper(),
    # Set but falsy or not a string: refused, never treated as unset.
    "",
    0,
    False,
    [],
    {},
]


@pytest.mark.parametrize("sink_path", _REFUSED_SINK_PATHS, ids=repr)
def test_sink_path_not_allow_listed_is_refused_and_never_loaded(sites, sink_path):
    engine, select = sites
    db = select("t_alpha")
    invoke_hook(Document(), "after_insert")
    db.commit()

    worker_db = select("t_alpha", worker=True)
    engine.conf["record_event_sink"] = sink_path
    loaded = []
    engine.get_attr = loaded.append
    queries = []
    run_sql = worker_db.sql

    def recording_sql(query, params=()):
        queries.append(query)
        return run_sql(query, params)

    worker_db.sql = recording_sql
    with pytest.raises(RuntimeError, match="refused") as refused:
        _record_events.publish_pending()
    assert repr(sink_path) in str(refused.value)
    assert loaded == []
    # A refused path never takes (or releases) the outbox advisory lock.
    assert not any("GET_LOCK" in q or "RELEASE_LOCK" in q for q in queries)
    assert outbox_metrics() == {"pending": 1, "dead_lettered": 0}


def test_shipped_sink_allow_list_is_empty():
    """No reviewed durable sink exists yet; adding one is a reviewed code change."""
    assert _record_events._REVIEWED_SINKS == frozenset()


def test_allow_listed_sink_path_is_called(sites):
    engine, select = sites
    db = select("t_alpha")
    invoke_hook(Document(), "after_insert")
    db.commit()

    select("t_alpha", worker=True)
    assert engine.conf["record_event_sink"] == _TEST_SINK
    store = MemoryStore()
    loaded = []

    def get_attr(path):
        loaded.append(path)
        return store.append

    engine.get_attr = get_attr
    assert _record_events.publish_pending() == 1
    assert loaded == [_TEST_SINK]
    assert store.read("t_alpha")[0]["type"] == "sales_order.created"


def test_missing_or_null_sink_keeps_rows_pending_without_loading(sites):
    engine, select = sites
    db = select("t_alpha")
    invoke_hook(Document(), "after_insert")
    db.commit()

    loaded = []
    engine.get_attr = loaded.append
    assert "record_event_sink" not in engine.conf
    assert _record_events.publish_pending() == 0
    engine.conf["record_event_sink"] = None
    assert _record_events.publish_pending() == 0
    assert loaded == []
    assert outbox_metrics() == {"pending": 1, "dead_lettered": 0}


# ERP-039 (Q-311, ADR-0099 item 1): provisioning and the emitter take one tenant id rule from one file.
def _load_provisioning():
    path = Path(__file__).resolve().parents[5] / "scripts" / "provision_tenant_site.py"
    spec = importlib.util.spec_from_file_location("_erp039_provision_tenant_site", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


_PROVISIONING = _load_provisioning()
_ERP039_VALID = ["t_abc", "t_" + "a" * 61, "t_a__b", "t_acme_trading", "t_0rg_9"]
_ERP039_INVALID = [
    "", "t_", "t_ab", "platform", "acme-corp", "t-acme-corp",  # empty, too short, not a tenant, old provisioning form
    "TENANT_A", "tenant_a", "t_acme_", "t_" + "a" * 62, "a" * 64,  # old emitter-only forms, trailing `_`, too long
    "T_ACME", "t_Acme",  # uppercase is refused, never lower-cased
    "t_acme\n", " t_acme", "t_acme ", "t_acme\x00", "t_acme\t",  # whitespace and control characters
    "t_acme/../x", "t_acme';DROP TABLE x;--", "t_acme.evil", "t_acme:x",  # path, SQL and separator input
    "t_аcme", "t_acme１", "t_İacme",  # Cyrillic a, fullwidth digit, dotted capital I
    "t_frappe_co", "t_my_erpnext",  # engine markers (ADR-0016)
    None, b"t_acme", 12345,
]


def _provisioning_accepts(tenant_id) -> bool:
    try:
        _PROVISIONING.TenantConfig(tenant_id=tenant_id, country="SA")
    except _PROVISIONING.ProvisioningError:
        return False
    return True


def _envelope_accepts(tenant_id) -> bool:
    try:
        _record_events._build_record_event(
            tenant_id=tenant_id, actor_kind="system", actor_id="a1", entity="sales_order", verb="created",
            data={}, event_id=_record_events._new_ulid(), subject_id="s1")
    except _record_events.RecordEventError as exc:
        assert exc.code == "EVS-TENANT-002"
        return False
    return True


def _site_config_accepts(tenant_id) -> bool:
    try:
        _record_events._site_tenant(SimpleNamespace(conf={"tenant_id": tenant_id}))
    except RuntimeError:
        return False
    return True


def _backend_resolve_accepts(tenant_id) -> bool:
    from change_engine.adapter.frappe_backend import FrappeBackendError, FrappeSiteResolver
    try:
        FrappeSiteResolver().resolve(tenant_id)
    except FrappeBackendError:
        return False
    return True


def _backend_site_map_accepts(tenant_id) -> bool:
    from change_engine.adapter.frappe_backend import FrappeBackendError, FrappeSiteResolver
    try:
        FrappeSiteResolver(site_map={tenant_id: "custom.example.com"})
    except (FrappeBackendError, TypeError):  # TypeError: an unhashable key never reaches the check
        return False
    return True


def _site_maps_back(tenant_id) -> bool:
    """The backend's `tenant_of` and the endpoints' `_tenant_of_site` (with and without the resolver) map the
    tenant's default site back to exactly this id; for anything else they return None or another id, never raise."""
    from change_engine.adapter.frappe_backend import FrappeSiteResolver
    from change_engine.api.endpoints import _tenant_of_site
    if not isinstance(tenant_id, str):
        return False
    site = tenant_id.replace("_", "-") + ".localhost"
    resolver = FrappeSiteResolver()
    verdicts = {resolver.tenant_of(site) == tenant_id, _tenant_of_site(site) == tenant_id,
                _tenant_of_site(site, resolver) == tenant_id}
    assert len(verdicts) == 1, (tenant_id, site)
    return verdicts.pop()


@pytest.mark.parametrize("tenant_id", _ERP039_VALID + _ERP039_INVALID)
def test_erp_039_provisioning_and_emitter_agree_on_every_tenant_id(tenant_id):
    expected = tenant_id in _ERP039_VALID
    assert _provisioning_accepts(tenant_id) is expected
    assert _envelope_accepts(tenant_id) is expected
    assert _site_config_accepts(tenant_id) is expected
    # The runtime backend and the endpoints take the same rule (ERP-039 r2).
    assert _backend_resolve_accepts(tenant_id) is expected
    assert _backend_site_map_accepts(tenant_id) is expected
    assert _site_maps_back(tenant_id) is expected


@pytest.mark.parametrize("site", ["t-frappe-co.localhost", "t-my-erpnext.localhost", "T-ACME.localhost",
                                  "t-acme-.localhost", "t-ab.localhost", "localhost", ""])
def test_erp_039_a_site_named_for_a_refused_id_is_no_tenant_and_never_raises(site):
    from change_engine.adapter.frappe_backend import FrappeSiteResolver
    from change_engine.api.endpoints import _tenant_of_site
    resolver = FrappeSiteResolver()
    assert resolver.tenant_of(site) is None
    assert _tenant_of_site(site) is None
    assert _tenant_of_site(site, resolver) is None


_TWIN_A = ("t_sec004_tenant_a", "t-sec004-tenant-a.localhost", "t-sec004-tenant-a.localhost.sa")


@pytest.mark.parametrize("site, expected", [
    (_TWIN_A[1], _TWIN_A[0]), ("t-alpha.localhost", "t_alpha"),  # the exact default site still maps
    (_TWIN_A[2], None), ("t-alpha.localhost.", None), ("T-ALPHA.localhost", None), ("t-alpha.LOCALHOST", None),
    ("t-alpha.example.test", None), ("t-alpha.localhost.localhost", None), ("t-alpha", None),
    ("t-frappe-co.localhost", None), ("t_alpha.localhost", None), ("t-al_pha.localhost", None)])
def test_erp_039_without_a_resolver_only_the_exact_default_site_maps(site, expected):
    """The endpoints' no-resolver fallback is exactly the backend's default resolver: another domain, a suffix (the
    R-032 prefix twin), a trailing dot or other case is no tenant site (ERP-039 round 3)."""
    from change_engine.adapter.frappe_backend import FrappeSiteResolver
    from change_engine.api import endpoints
    assert endpoints._DEFAULT_SITE_DOMAIN == FrappeSiteResolver().default_domain
    assert endpoints._tenant_of_site(site) == expected
    assert FrappeSiteResolver().tenant_of(site) == expected


def test_erp_039_the_prefix_twin_never_takes_tenant_a_identity_or_locks(monkeypatch):
    """On the twin site the identity is its own host name: tenant A's id is refused as another site's, no alias is
    read, and its lock keys differ from tenant A's (ERP-039 round 3, R-032)."""
    from change_engine.api import endpoints
    from change_engine.guarded_apply.schema_reconciler import make_bounded_lock_key, make_idempotency_lock_key
    tenant, a_site, twin = _TWIN_A
    monkeypatch.setattr(endpoints, "frappe", SimpleNamespace(local=SimpleNamespace(site=twin)))
    assert endpoints._resolve_site_id(None, "dep_1", 0.0) == (twin, None)
    site, rejection = endpoints._resolve_site_id(tenant, "dep_1", 0.0)
    assert site is None and rejection["reason_code"] == "site_mismatch"
    assert endpoints._read_site_ids(tenant) == (tenant,)
    assert endpoints.canonical_site_id(twin) == twin
    assert make_bounded_lock_key(twin, "Item") != make_bounded_lock_key(tenant, "Item")
    assert make_idempotency_lock_key(twin, "k") != make_idempotency_lock_key(tenant, "k")
    monkeypatch.setattr(endpoints, "frappe", SimpleNamespace(local=SimpleNamespace(site=a_site)))
    assert endpoints._resolve_site_id(None, "dep_1", 0.0) == (tenant, None)  # tenant A keeps its own identity
    assert endpoints._resolve_site_id(twin, "dep_1", 0.0)[1]["reason_code"] == "site_mismatch"


def test_erp_039_collision_and_identity_guards_keep_the_wider_grammar():
    """The site_map collision guard and `has_other_tenant_identity` still treat a grammar-shaped id with an engine
    marker as a tenant: narrowing them would refuse less."""
    from change_engine.adapter.frappe_backend import FrappeBackendError, FrappeSiteResolver
    from change_engine.api.endpoints import FrappeDeploymentAdapter
    with pytest.raises(FrappeBackendError):
        FrappeSiteResolver(site_map={"t_acme": "t-frappe-co.localhost"})

    class AuditDb:  # the site database holds one audit row under another, grammar-shaped tenant id
        def sql(self, query, args=()):
            if "information_schema" in query:
                return [("tabChange Engine Audit",)]
            assert "DISTINCT site_id" in query
            return [("t_frappe_co",)]

    adapter = FrappeDeploymentAdapter(frappe_module=SimpleNamespace(db=AuditDb()), in_memory=False)
    assert adapter.has_other_tenant_identity("t-acme.localhost") is True


def test_erp_039_both_sides_load_the_rule_from_one_file():
    from change_engine import tenant_id as rule
    from change_engine.adapter import frappe_backend
    from change_engine.api import endpoints
    assert Path(_PROVISIONING._TENANT_ID_RULE.__file__).resolve() == Path(rule.__file__).resolve()
    assert _record_events.is_valid_tenant_id is rule.is_valid_tenant_id
    assert frappe_backend.is_valid_tenant_id is rule.is_valid_tenant_id
    assert endpoints.is_valid_tenant_id is rule.is_valid_tenant_id
    assert frappe_backend._SAFE_TENANT_RE.pattern == endpoints._TENANT_ID_RE.pattern == rule.TENANT_ID_PATTERN


def test_erp_039_a_provisioned_tenant_id_is_written_and_published(sites):
    engine, select = sites
    config = _PROVISIONING.TenantConfig(tenant_id="t_acme_trading", country="SA")
    site_config = _PROVISIONING.TenantProvisioner(config)._site_config_overrides()
    assert config.site_name == "t-acme-trading.localhost"
    db = select(site_config["tenant_id"])
    invoke_hook(Document(), "after_insert")
    db.commit()
    select(site_config["tenant_id"], worker=True)
    store = MemoryStore()
    assert run_publisher(engine, store.append) == 1
    event, = store.read("t_acme_trading")
    assert event["tenant_id"] == "t_acme_trading" and validate_event(event).errors == []
