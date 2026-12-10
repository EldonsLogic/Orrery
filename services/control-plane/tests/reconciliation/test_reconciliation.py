import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "services" / "control-plane"))

from reconciliation import outbox, owners, reconcile as rc  # noqa: E402
from reconciliation.fakes import FakeApprovals, FakeJournal  # noqa: E402

T, A = "ten_1", "acct_1"


# --- record-owner table ---------------------------------------------------------------------------------------
def _doc_rows():
    text = (ROOT / "docs/architecture/record-ownership.md").read_text()
    rows = {}
    for line in text.splitlines():
        m = re.match(r"^\| ([EPASH]\d+[ab]?) \|", line)
        if m:
            job_col = line.rstrip("|").rsplit("|", 1)[1]
            rows[m.group(1)] = frozenset(re.findall(r"R-[A-Z]+|ERP-029", job_col))
    return rows


def test_table_matches_doc_ids_and_jobs():
    doc = _doc_rows()
    assert set(doc) == set(owners.FACTS)
    assert {f: js for f, (_, js) in owners.FACTS.items()} == doc


def test_table_is_sound_and_guard_refuses_non_owner():
    assert owners.validate_table() == []
    owners.check_write("S4", "seshna.mappings")
    for fact, system in [("E1", "seshna.payroll"), ("P1", "engine"), ("A1", "seshna.submission_service"),
                         ("Z9", "engine")]:
        with pytest.raises(owners.NotOwner):
            owners.check_write(fact, system)


# --- outbox, relay, dedup -------------------------------------------------------------------------------------
class Sink:
    def __init__(self, fail=0):
        self.events, self.fail = {}, fail

    def append(self, event):
        if self.fail:
            self.fail -= 1
            raise ConnectionError
        return self.events.setdefault(event["event_id"], event)  # idempotent on event_id


def test_record_and_event_commit_together_or_not_at_all():
    store = outbox.ServiceStore("seshna.mappings")
    with store.transaction() as tx:
        tx.put("S4", "m1", {"engine": "rec_1"})
        tx.emit({"event_id": "ev1"})
    with pytest.raises(RuntimeError):
        with store.transaction() as tx:
            tx.put("S4", "m2", {"engine": "rec_2"})
            tx.emit({"event_id": "ev2"})
            raise RuntimeError("crash before commit")
    assert list(store.records) == [("S4", "m1")]
    assert [r["event"]["event_id"] for r in store.outbox] == ["ev1"]


def test_write_of_a_fact_the_service_does_not_own_is_refused():
    store = outbox.ServiceStore("seshna.mappings")
    with pytest.raises(owners.NotOwner):
        with store.transaction() as tx:
            tx.put("E6", "pe1", {})
    assert store.records == {} and store.outbox == []


def test_relay_keeps_failed_rows_pending_and_resend_is_idempotent():
    store, alerts = outbox.ServiceStore("seshna.mappings"), []
    for i in (1, 2):
        with store.transaction() as tx:
            tx.emit({"event_id": f"ev{i}"})
    sink = Sink(fail=1)
    assert outbox.relay(store, sink, lambda *a: alerts.append(a)) == 0  # never skips ahead of a failed row
    assert alerts == [("outbox_send_failed", "ConnectionError")]
    assert [r["event"]["event_id"] for r in store.pending()] == ["ev1", "ev2"]
    assert outbox.relay(store, sink, lambda *a: None) == 2 and store.pending() == []
    sink.append({"event_id": "ev1"})  # a crash after append and before mark re-sends: no second event
    assert list(sink.events) == ["ev1", "ev2"]


def test_consumer_handles_each_event_once():
    handled = []
    dedup = outbox.Deduplicator(handled.append)
    assert dedup({"event_id": "e"}) and not dedup({"event_id": "e"})
    assert handled == [{"event_id": "e"}]


# --- classification -------------------------------------------------------------------------------------------
def fact(fid, ref, amount=1000, ccy="EGP", ok=True, at=0, tenant=T, account=A):
    return rc.ProviderFact(tenant, account, "capture", fid, ref, amount, ccy, ok, at)


def test_classify_every_result():
    now, grace = 10_000, 3_600
    facts = [fact("c1", "r1"), fact("c2", "r2", amount=999), fact("c3", "r3"), fact("c4", "r4", at=now - 10),
             fact("c5", "r5", ok=False), fact("c6", "r6")]
    mappings = {"r1": "rec_1", "r2": "rec_2", "r6": "rec_gone", "r7": "rec_7", "r8": "rec_8"}
    engine = {"rec_1": rc.EngineRecord("rec_1", 1000, "EGP", 0), "rec_2": rc.EngineRecord("rec_2", 1000, "EGP", 0),
              "rec_7": rc.EngineRecord("rec_7", 500, "EGP", 0),
              "rec_8": rc.EngineRecord("rec_8", 500, "EGP", now - 5)}
    got = {f["key"]: f["result"] for f in rc.classify(T, A, facts, mappings, engine, now, grace)}
    assert got == {"capture:c1": "matched", "capture:c2": "mismatch", "capture:c3": "missing_in_engine",
                   "capture:c4": "pending", "capture:c5": "matched", "capture:c6": "mismatch",
                   "engine:rec_7": "missing_at_provider", "engine:rec_8": "pending"}


def test_currency_difference_is_a_mismatch():
    engine = {"rec_1": rc.EngineRecord("rec_1", 1000, "SAR", 0)}
    [f] = rc.classify(T, A, [fact("c1", "r1")], {"r1": "rec_1"}, engine, 10, 0)
    assert f["result"] == "mismatch"


@pytest.mark.parametrize("bad", [dict(tenant="ten_2"), dict(account="acct_2"), dict(amount=10.5),
                                 dict(amount=True), dict(ccy="egp")])
def test_classify_fails_closed(bad):
    with pytest.raises(rc.ReconcileError):
        rc.classify(T, A, [fact("c1", "r1", **bad)], {}, {}, 10, 0)


def test_grace_and_age_have_no_defaults():
    with pytest.raises(rc.ReconcileError):
        rc.classify(T, A, [], {}, {}, 10, None)
    with pytest.raises(rc.ReconcileError):
        rc.aged_discrepancies([], 10, None)


# --- job, journal, proposals, alerts --------------------------------------------------------------------------
def test_proposal_id_is_derived_and_runs_do_not_duplicate_it():
    journal, approvals, alerts = FakeJournal(), FakeApprovals(), []
    for now in (10_000, 20_000):
        findings = rc.classify(T, A, [fact("c3", "r3")], {}, {}, now, 60)
        rc.run_job(T, A, "payments", findings, now, journal, approvals, lambda *a: alerts.append(a), 10**9)
    assert list(approvals.proposals) == [(T, rc.proposal_id(T, A, "capture", "c3"))]
    assert rc.proposal_id(T, A, "capture", "c3") != rc.proposal_id("ten_2", A, "capture", "c3")
    assert journal.verify(T, A) == 2 and alerts == []


def test_broken_chain_or_moved_head_stops_the_run():
    journal, approvals = FakeJournal(), FakeApprovals()
    findings = rc.classify(T, A, [fact("c1", "r1", amount=1)], {"r1": "rec_1"},
                           {"rec_1": rc.EngineRecord("rec_1", 2, "EGP", 0)}, 10, 0)
    rc.run_job(T, A, "payments", findings, 10, journal, approvals, lambda *a: None, 0)
    with pytest.raises(rc.ReconcileError):
        journal.append(T, A, 0, {"key": "x"})  # a racing run with a stale head
    journal.rows[(T, A)][0]["entry"]["result"] = "matched"  # tampering
    with pytest.raises(rc.ReconcileError):
        rc.run_job(T, A, "payments", findings, 20, journal, approvals, lambda *a: None, 0)
    assert len(journal.rows[(T, A)]) == 1


def test_unknown_operations_and_aged_alerts():
    journal, approvals, alerts = FakeJournal(), FakeApprovals(), []
    answers = {"k1": "completed", "k2": "unknown", "k3": "not_applied"}
    for now in (0, 86_400, 172_800):
        if now == 172_800:
            answers["k2"] = "completed"
        findings = rc.unknown_outcome_findings(sorted(answers), answers.get)
        rc.run_job(T, A, "business_operations", findings, now, journal, approvals, lambda *a: alerts.append(a),
                   86_400)
    entries = journal.entries(T, A)
    assert rc.aged_discrepancies(entries[:6], 86_400 + 1, 86_400) == [
        {"key": "op:k2", "result": "unknown_outcome", "since": 0, "age": 86_401}]
    assert rc.aged_discrepancies(entries[:6], 86_400, 86_400) == []
    assert rc.aged_discrepancies(entries, 400_000, 0) == []  # settled on the third run
    assert [a[0] for a in alerts] == ["unknown_outcome", "unknown_outcome"]  # 86_400 is not past the age
    late = []
    rc.run_job(T, A, "business_operations", rc.unknown_outcome_findings(["k9"], lambda k: "unknown"), 200_000,
               journal, approvals, lambda *a: late.append(a), 100)
    assert late[-1][0] == "unknown_outcome"  # fresh: no aged alert yet
    rc.run_job(T, A, "business_operations", rc.unknown_outcome_findings(["k9"], lambda k: "unknown"), 200_101,
               journal, approvals, lambda *a: late.append(a), 100)
    assert late[-1] == ("aged_discrepancy", {"tenant_id": T, "account": A, "key": "op:k9",
                                             "result": "unknown_outcome", "since": 200_000, "age": 101})


@pytest.mark.parametrize("status,result", [("completed", "settled"), ("not_applied", "settled"),
                                           ("in_progress", "pending"), ("unknown", "unknown_outcome")])
def test_unknown_outcome_status_map(status, result):
    assert rc.unknown_outcome_findings(["k"], lambda k: status)[0]["result"] == result


@pytest.mark.parametrize("status", [None, "not_found", "Completed", "done"])
def test_unexpected_reconcile_status_fails_closed(status):
    with pytest.raises(rc.ReconcileError):
        rc.unknown_outcome_findings(["k"], lambda k: status)


def test_nightly_isolates_a_failing_job():
    alerts = []

    def boom():
        raise rc.ReconcileError("journal chain broken")
    status = rc.run_nightly([(T, A, "payments", boom), (T, "bank_1", "bank", lambda: 0)],
                            lambda *a: alerts.append(a))
    assert status == {(T, A, "payments"): "failed", (T, "bank_1", "bank"): "ok"}
    assert alerts[0][1]["error"] == "ReconcileError"
