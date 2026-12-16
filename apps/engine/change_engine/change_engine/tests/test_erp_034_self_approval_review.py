"""ERP-034: indexed self-approved report and the weekly owner review job (Q-41, Q-563)."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import json
import random
import sqlite3
import sys
from types import SimpleNamespace

import pytest

from change_engine.guarded_apply import action_policy_store as journal
from change_engine.guarded_apply import self_approval_review as review

NOW = datetime(2026, 11, 22, tzinfo=timezone.utc)  # a Sunday
GULF, WEST = timezone(timedelta(hours=3)), timezone(timedelta(hours=-5))
ODD = timezone(timedelta(hours=5, minutes=30, seconds=15))  # an offset SQLite cannot read: time column is NULL
OWNER = journal.Principal("owner-a", "human", frozenset({"owner"}))
OLD_SCHEMA = """
CREATE TABLE action_policy_audit (sequence INTEGER PRIMARY KEY, record TEXT NOT NULL);
CREATE TRIGGER action_policy_audit_no_update BEFORE UPDATE ON action_policy_audit
BEGIN SELECT RAISE(ABORT, 'Append-only audit'); END;
CREATE TRIGGER action_policy_audit_no_delete BEFORE DELETE ON action_policy_audit
BEGIN SELECT RAISE(ABORT, 'Append-only audit'); END;
"""


def audit(tenant, request, when, decision="allow", self_approved=True):
    return journal.ActionAudit(tenant, request, "AP-FIN-01", 1, "sec-019-v1", "hash", OWNER, OWNER, (OWNER,), when,
                               decision, "allowed" if decision == "allow" else "ineligible_approver",
                               self_approved=self_approved)


def put(store, record):
    store.record(record, f"key-{record.request_id}", (f"approval-{record.request_id}",), expires_at=None,
                 clock=lambda: record.timestamp)


def put_legacy(path, record):
    """A row written straight into the file, as code before ERP-034 (or an older worker) writes it."""
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO action_policy_audit (record) VALUES (?)",
                   (json.dumps(asdict(record), default=journal._serialize),))


def old_report(store, tenant, since, until):
    """The pre-ERP-034 algorithm: decode everything, then filter (the oracle)."""
    return tuple(sorted((r for r in store.audit_log() if r.tenant_id == tenant and r.decision == "allow"
                         and r.self_approved is True and since <= r.timestamp < until), key=lambda r: r.timestamp))


@pytest.fixture
def decodes(monkeypatch):
    calls = []
    original = journal._decode_audit
    monkeypatch.setattr(journal, "_decode_audit", lambda raw: calls.append(raw) or original(raw))
    return calls


def test_report_decodes_only_rows_the_index_selects(tmp_path, decodes):
    store = journal.ActionPolicyStore(tmp_path / "p.sqlite3")
    for i in range(30):
        put(store, audit("tenant-b", f"b-{i}", NOW))  # other tenant, same flag and time
        put(store, audit("tenant-a", f"deny-{i}", NOW, "deny", False))
        put(store, audit("tenant-a", f"plain-{i}", NOW, self_approved=False))
        put(store, audit("tenant-a", f"old-{i}", NOW - timedelta(days=30)))
    put(store, audit("tenant-a", "in-1", NOW + timedelta(hours=1)))
    put(store, audit("tenant-a", "in-2", NOW))
    assert [r.request_id for r in store.self_approved_report("tenant-a", NOW, NOW + timedelta(days=1))] \
        == ["in-2", "in-1"]
    assert len(decodes) == 2
    assert store.self_approved_report("tenant-c", NOW, NOW + timedelta(days=1)) == () and len(decodes) == 2


def test_report_query_plan_never_scans_the_journal(tmp_path):
    path = tmp_path / "p.sqlite3"
    journal.ActionPolicyStore(path)
    with closing(sqlite3.connect(path)) as db:
        plan = [row[-1] for row in db.execute("EXPLAIN QUERY PLAN " + journal._REPORT_SQL, ("tenant-a", 0, 1, "t"))]
    touching = [step for step in plan if "action_policy_audit" in step]
    assert len(touching) == 3, plan
    assert all(step.startswith("SEARCH") and "action_policy_audit_self_approved" in step for step in touching), plan


def test_report_returns_the_same_rows_as_the_old_path(tmp_path):
    path = tmp_path / "p.sqlite3"
    store, rng = journal.ActionPolicyStore(path), random.Random(34)
    for i in range(400):
        when = NOW + timedelta(minutes=rng.randrange(-3000, 3000), microseconds=rng.randrange(-1500, 1500))
        when = when.astimezone(rng.choice([timezone.utc, GULF, WEST, ODD]))
        record = audit(rng.choice(["tenant-a", "tenant-b", "tenant-a ", "Tenant-A"]), f"r-{i}", when,
                       rng.choice(["allow", "allow", "deny"]), rng.random() < 0.7)
        put_legacy(path, record) if i % 7 == 0 else put(store, record)
    windows = [(NOW - timedelta(days=3), NOW + timedelta(days=3)), (NOW.astimezone(GULF), NOW + timedelta(hours=5)),
               (NOW - timedelta(hours=9), NOW.astimezone(WEST))]
    for tenant in ("tenant-a", "tenant-b", "tenant-a ", "Tenant-A", "tenant-z"):
        for since, until in windows:
            assert store.self_approved_report(tenant, since, until) == old_report(store, tenant, since, until)
    with closing(sqlite3.connect(path)) as db:  # the unreadable-instant branch was exercised
        assert db.execute("SELECT COUNT(*) FROM action_policy_audit WHERE report_decided_ms IS NULL").fetchone()[0]


def test_tenant_a_never_sees_tenant_b(tmp_path):
    path = tmp_path / "p.sqlite3"
    store = journal.ActionPolicyStore(path)
    for tenant in ("tenant-b", "tenant-a ", "TENANT-A", "tenant-ab"):  # NUL: never stored (tests below)
        put(store, audit(tenant, f"{tenant}-new", NOW))
        put_legacy(path, audit(tenant, f"{tenant}-legacy", NOW))
    put(store, audit("tenant-a", "mine", NOW))
    report = store.self_approved_report("tenant-a", NOW, NOW + timedelta(days=1))
    assert [(r.tenant_id, r.request_id) for r in report] == [("tenant-a", "mine")]


def counts(path):
    with closing(sqlite3.connect(path)) as db:
        return [db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in (
            "action_policy_audit", "action_policy_claims", "action_policy_admission_keys", "action_policy_outcomes")]


def last_columns(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT report_tenant_id, report_self_approved FROM action_policy_audit "
                          "ORDER BY sequence DESC LIMIT 1").fetchone()


@pytest.mark.parametrize("decision, tenant", [("allow", "tenant-a\x00"), ("break_glass", "tenant-a\x00"),
                                              ("allow", None), ("allow", ""), ("break_glass", " ")])
def test_bad_tenant_admission_is_journaled_as_a_deny_without_the_id(tmp_path, decision, tenant):
    """Never relies on how SQLite's json_extract treats NUL: the id is dropped before SQL sees it."""
    path, week = tmp_path / "p.sqlite3", (NOW, NOW + timedelta(days=7))
    store = journal.ActionPolicyStore(path)
    put(store, audit("tenant-a", "mine", NOW))
    before, report = counts(path), store.self_approved_report("tenant-a", *week)
    record = replace(audit(tenant, "nul", NOW, self_approved=decision == "allow"), decision=decision,
                     break_glass=decision == "break_glass")
    result = store.record(record, "key-nul", ("approval-nul",), expires_at=NOW + timedelta(hours=1),
                          clock=lambda: NOW)
    assert (result.decision, result.reason, result.tenant_id, result.break_glass, result.self_approved) == (
        "deny", "invalid_tenant_id", None, False, False)
    assert counts(path) == [before[0] + 1, *before[1:]]  # one deny row; no claim, admission key or outcome
    assert store.audit_log()[-1] == result and last_columns(path) == (None, 0)
    assert store.self_approved_report("tenant-a", *week) == report and [r.request_id for r in report] == ["mine"]
    raw, delivery = path.read_bytes(), Delivery()
    review.deliver_reviews(path, ("tenant-a",), delivery, lambda: week[1])
    assert [[x.request_id for x in r.records] for r in delivery.received] == [["mine"]] and path.read_bytes() == raw


def test_nul_tenant_admission_through_the_enforcer_is_refused_and_journaled(tmp_path):
    from change_engine.guarded_apply import action_policy_enforcer as policy
    from change_engine.tests.test_erp_033_sole_owner_agent import admit_at, build, variant

    nul = "tenant-a\x00"  # request, context, approval and session all agree, so only the store can refuse it
    request, context, path = build(policy, tmp_path)
    assert admit_at(policy, path, *variant(policy, request, context, "mine"), NOW) is not None
    assert admit_at(policy, path, *variant(policy, request, context, "nul", tenant=nul), NOW, tenant=nul) is None
    store = journal.ActionPolicyStore(path)
    assert [(r.tenant_id, r.request_id, r.decision, r.reason) for r in store.audit_log()][1:] == [
        (None, "request-nul", "deny", "invalid_tenant_id")]
    assert counts(path)[1:3] == [3, 1]  # only "mine" holds claims (request, idempotency, approval) and a key
    assert [r.request_id for r in store.self_approved_report("tenant-a", NOW, NOW + timedelta(days=1))] == [
        "request-mine"]


def test_nul_tenant_id_is_never_stored_or_reported(tmp_path):
    path, nul = tmp_path / "p.sqlite3", "tenant-a\x00"
    store = journal.ActionPolicyStore(path)
    put(store, audit("tenant-a", "mine", NOW))
    denied = store.record(audit(nul, "nul-deny", NOW, "deny", False), None, (), expires_at=None, clock=lambda: NOW)
    assert (denied.decision, denied.reason, denied.tenant_id) == ("deny", "ineligible_approver", None)
    assert last_columns(path) == (None, 0)  # a caller-built deny keeps its reason, never the raw id
    with closing(sqlite3.connect(path)) as db, db:  # a claim as older code could have written it
        db.execute("INSERT INTO action_policy_claims VALUES (?, 'request', 'nul-old')", (nul,))
    before = counts(path)
    with pytest.raises(ValueError, match="NUL"):
        store.record_outcome(nul, "nul-old", "applied")
    assert counts(path) == before
    with pytest.raises(ValueError):
        store.self_approved_report(nul, NOW, NOW + timedelta(days=1))
    assert [r.request_id for r in store.self_approved_report("tenant-a", NOW, NOW + timedelta(days=1))] == ["mine"]


def test_window_bounds_are_half_open_to_the_microsecond_across_offsets(tmp_path):
    path, tick = tmp_path / "p.sqlite3", timedelta(microseconds=1)
    store, until = journal.ActionPolicyStore(path), NOW + timedelta(hours=2, microseconds=1900)  # rounds up a ms
    for name, when in {"before": NOW - tick, "at-since": NOW, "last": until - tick, "at-until": until}.items():
        put(store, audit("tenant-a", name, when.astimezone(GULF)))
        put_legacy(path, audit("tenant-a", f"legacy-{name}", when.astimezone(WEST)))
    report = store.self_approved_report("tenant-a", NOW.astimezone(WEST), until.astimezone(GULF))
    assert [r.request_id for r in report] == ["at-since", "legacy-at-since", "last", "legacy-last"]


def test_rows_from_before_the_columns_are_reported_and_stay_append_only(tmp_path, decodes):
    path = tmp_path / "p.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        db.executescript(OLD_SCHEMA)
    put_legacy(path, audit("tenant-a", "legacy-in", NOW + timedelta(hours=2)))
    put_legacy(path, audit("tenant-b", "legacy-other", NOW))
    with ThreadPoolExecutor(8) as pool:  # workers opening an old file at once all migrate it safely
        stores = list(pool.map(lambda _: journal.ActionPolicyStore(path), range(8)))
    put(stores[0], audit("tenant-a", "new-in", NOW + timedelta(hours=1)))
    put(stores[0], audit("tenant-b", "new-other", NOW))
    report = stores[0].self_approved_report("tenant-a", NOW, NOW + timedelta(days=1))
    assert [r.request_id for r in report] == ["new-in", "legacy-in"]
    assert len(decodes) == 2  # old rows are indexed too: only this tenant's matches are decoded
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT report_tenant_id, report_self_approved FROM action_policy_audit WHERE sequence < 3 "
                          "ORDER BY sequence").fetchall() == [("tenant-a", 1), ("tenant-b", 1)]
        for statement in ("UPDATE action_policy_audit SET record = '{}'", "DELETE FROM action_policy_audit",
                          "INSERT OR REPLACE INTO action_policy_audit VALUES (1, '{}')"):
            with pytest.raises(sqlite3.IntegrityError, match="Append-only"):
                db.execute(statement)
        with pytest.raises(sqlite3.OperationalError, match="generated column"):
            db.execute("INSERT INTO action_policy_audit (record, report_tenant_id) VALUES ('{}', 'tenant-a')")


def test_unreadable_old_row_fails_the_report_but_not_the_store(tmp_path):
    path = tmp_path / "p.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(OLD_SCHEMA)
        db.execute("INSERT INTO action_policy_audit (record) VALUES ('not json')")
    store = journal.ActionPolicyStore(path)  # opening (and so admitting) still works
    put(store, audit("tenant-a", "after", NOW))
    with pytest.raises(ValueError):
        store.self_approved_report("tenant-b", NOW, NOW + timedelta(days=1))


def test_indexed_row_that_disagrees_with_its_record_fails_closed(tmp_path):
    path = tmp_path / "p.sqlite3"
    journal.ActionPolicyStore(path)
    put_legacy(path, audit(7, "numeric-tenant", NOW))  # the TEXT column reads '7', the record holds the number 7
    with pytest.raises(ValueError, match="disagree"):
        journal.ActionPolicyStore(path).self_approved_report("7", NOW, NOW + timedelta(days=1))


class Delivery:
    """In-memory fake owner channel; `answer` is what deliver() returns (or raises) per tenant."""

    def __init__(self, answers=None):
        self.answers, self.received = answers or {}, []

    def deliver(self, review_):
        self.received.append(review_)
        answer = self.answers.get(review_.tenant_id, True)
        if isinstance(answer, Exception):
            raise answer
        return answer


def snapshot(path):
    with closing(sqlite3.connect(path)) as db:
        schema = db.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
        return schema, {name: db.execute(f"SELECT * FROM {name} ORDER BY 1").fetchall()
                        for kind, name, _ in schema if kind == "table"}


def test_review_window_is_the_last_full_utc_week():
    week = (NOW - timedelta(days=7), NOW)
    for now in (NOW, NOW + timedelta(days=6, hours=23), (NOW + timedelta(days=3)).astimezone(GULF)):
        assert review.review_window(now) == week
    assert review.review_window(NOW - timedelta(microseconds=1)) == (NOW - timedelta(days=14), NOW - timedelta(days=7))
    with pytest.raises(ValueError):
        review.review_window(datetime(2026, 11, 22))


def test_job_delivers_one_review_per_tenant_and_writes_nothing(tmp_path):
    path = tmp_path / "p.sqlite3"
    store = journal.ActionPolicyStore(path)
    put(store, audit("tenant-a", "a-in", NOW - timedelta(days=1)))
    put(store, audit("tenant-a", "a-late", NOW))  # next week's window
    put(store, audit("tenant-b", "b-in", NOW - timedelta(days=2)))
    before, raw, delivery = snapshot(path), path.read_bytes(), Delivery()
    delivered = review.deliver_reviews(path, ["tenant-c", "tenant-b", "tenant-a", "tenant-a"], delivery,
                                       lambda: NOW + timedelta(hours=1))
    assert path.read_bytes() == raw
    assert delivered == tuple(delivery.received)
    assert [(r.tenant_id, r.since, r.until, [x.request_id for x in r.records]) for r in delivery.received] == [
        ("tenant-a", NOW - timedelta(days=7), NOW, ["a-in"]), ("tenant-b", NOW - timedelta(days=7), NOW, ["b-in"]),
        ("tenant-c", NOW - timedelta(days=7), NOW, [])]
    assert snapshot(path) == before


@pytest.mark.parametrize("answer", [RuntimeError("channel down"), None, False, "accepted", 1])
def test_port_failure_fails_the_job_after_trying_every_tenant(tmp_path, answer):
    path = tmp_path / "p.sqlite3"
    put(journal.ActionPolicyStore(path), audit("tenant-a", "a-in", NOW - timedelta(days=1)))
    delivery = Delivery({"tenant-a": answer})
    with pytest.raises(review.ReviewDeliveryError, match="tenant-a"):
        review.deliver_reviews(path, ("tenant-a", "tenant-b"), delivery, lambda: NOW)
    assert [r.tenant_id for r in delivery.received] == ["tenant-a", "tenant-b"]


@pytest.mark.parametrize("tenants, error", [(("tenant-a",), FileNotFoundError), ((), ValueError),
                                            ("tenant-a", TypeError)])
def test_job_refuses_a_missing_journal_or_no_tenants(tmp_path, tenants, error):
    path, delivery = tmp_path / "missing.sqlite3", Delivery()
    with pytest.raises(error):
        review.deliver_reviews(path, tenants, delivery, lambda: NOW)
    assert not path.exists() and delivery.received == []  # never a fresh, empty journal reported as clean


@pytest.mark.parametrize("kind", ["empty", "foreign", "old_schema", "not_sqlite"])
def test_job_refuses_a_file_that_is_not_a_current_journal_and_leaves_it_unchanged(tmp_path, kind):
    path, delivery = tmp_path / "p.sqlite3", Delivery()
    if kind in ("empty", "not_sqlite"):
        path.write_bytes(b"" if kind == "empty" else b"not a database " * 300)
    else:  # an unrelated database, or a journal from before ERP-034 that no worker has opened since
        with closing(sqlite3.connect(path)) as db:
            db.executescript(OLD_SCHEMA if kind == "old_schema" else "CREATE TABLE ledger (id INTEGER PRIMARY KEY);")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="journal"):
        review.deliver_reviews(path, ("tenant-a",), delivery, lambda: NOW)
    assert path.read_bytes() == before and delivery.received == []
    assert [p.name for p in tmp_path.iterdir()] == ["p.sqlite3"]  # no journal side files either


def scheduled(monkeypatch, conf, request=None):
    delivery = Delivery()
    frappe = SimpleNamespace(local=SimpleNamespace(request=request), conf=conf,
                             get_attr=lambda name: {"reviewed.owner_delivery": lambda: delivery}[name])
    monkeypatch.setitem(sys.modules, "frappe", frappe)
    monkeypatch.setattr(review, "_REVIEWED_DELIVERIES", frozenset({"reviewed.owner_delivery"}))
    return delivery


def test_scheduled_entry_is_registered_weekly_and_runnable():
    from change_engine import hooks
    from change_engine.rq_job_scope import scheduled_methods

    name = "change_engine.guarded_apply.self_approval_review.deliver_scheduled_reviews"
    assert hooks.scheduler_events["weekly"] == [name] and name in scheduled_methods(hooks.scheduler_events)


def test_scheduled_entry_reports_only_the_site_tenant(monkeypatch, tmp_path):
    path = tmp_path / "p.sqlite3"
    store = journal.ActionPolicyStore(path)
    since, _ = review.review_window(datetime.now(timezone.utc))
    put(store, audit("t_tenant_a", "mine", since))
    put(store, audit("t_tenant_b", "other", since))
    delivery = scheduled(monkeypatch, {"tenant_id": "t_tenant_a", "action_policy_store": str(path),
                                       "self_approval_review_delivery": "reviewed.owner_delivery"})
    assert review.deliver_scheduled_reviews() == 1
    assert [(r.tenant_id, [x.request_id for x in r.records]) for r in delivery.received] == [("t_tenant_a", ["mine"])]


@pytest.mark.parametrize("conf, request_, error", [
    ({"action_policy_store": "p"}, None, "not a reviewed delivery"),
    ({"action_policy_store": "p", "self_approval_review_delivery": "tests.fake"}, None, "not a reviewed delivery"),
    ({"action_policy_store": "p", "self_approval_review_delivery": "reviewed.owner_delivery"}, None, "tenant"),
    ({"action_policy_store": "p", "self_approval_review_delivery": "reviewed.owner_delivery",
      "tenant_id": "t_tenant_a"}, None, "journal not found"),
    # ERP-039: an id outside the shared tenant id rule (no `t_` prefix) is refused before any journal read.
    ({"action_policy_store": "p", "self_approval_review_delivery": "reviewed.owner_delivery",
      "tenant_id": "tenant_a"}, None, "tenant"),
    ({}, object(), "background job"),
])
def test_scheduled_entry_fails_closed(monkeypatch, tmp_path, conf, request_, error):
    if "action_policy_store" in conf:
        conf = {**conf, "action_policy_store": str(tmp_path / "p.sqlite3")}
    delivery = scheduled(monkeypatch, conf, request_)
    with pytest.raises((RuntimeError, FileNotFoundError), match=error):
        review.deliver_scheduled_reviews()
    assert delivery.received == []


def test_scheduled_entry_skips_a_site_without_a_journal(monkeypatch, tmp_path):
    delivery = scheduled(monkeypatch, {"tenant_id": "t_tenant_a"})
    assert review.deliver_scheduled_reviews() == 0 and delivery.received == []
