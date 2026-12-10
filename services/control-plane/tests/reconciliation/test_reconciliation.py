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
def classify(*args, claims=None):
    return rc.classify(*args, claims=claims or {})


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
    got = {f["key"]: f["result"] for f in classify(T, A, facts, mappings, engine, now, grace)}
    assert got == {"capture:c1": "matched", "capture:c2": "mismatch", "capture:c3": "missing_in_engine",
                   "capture:c4": "pending", "capture:c5": "matched", "capture:c6": "mismatch",
                   "engine:rec_7": "missing_at_provider", "engine:rec_8": "pending"}


def test_currency_difference_is_a_mismatch():
    engine = {"rec_1": rc.EngineRecord("rec_1", 1000, "SAR", 0)}
    [f] = classify(T, A, [fact("c1", "r1")], {"r1": "rec_1"}, engine, 10, 0)
    assert f["result"] == "mismatch"


@pytest.mark.parametrize("bad", [dict(tenant="ten_2"), dict(account="acct_2"), dict(amount=10.5),
                                 dict(amount=True), dict(ccy="egp")])
def test_classify_fails_closed(bad):
    with pytest.raises(rc.ReconcileError):
        classify(T, A, [fact("c1", "r1", **bad)], {}, {}, 10, 0)


def test_grace_and_age_have_no_defaults():
    with pytest.raises(rc.ReconcileError):
        classify(T, A, [], {}, {}, 10, None)
    with pytest.raises(rc.ReconcileError):
        rc.aged_discrepancies([], 10, None)


# --- job, journal, proposals, alerts --------------------------------------------------------------------------
def test_proposal_id_is_derived_and_runs_do_not_duplicate_it():
    journal, approvals, alerts = FakeJournal(), FakeApprovals(), []
    for now in (10_000, 20_000):
        findings = classify(T, A, [fact("c3", "r3")], {}, {}, now, 60)
        rc.run_job(T, A, "payments", findings, now, journal, approvals, lambda *a: alerts.append(a), 10**9)
    assert list(approvals.proposals) == [(T, rc.proposal_id(T, A, "capture", "c3"))]
    assert rc.proposal_id(T, A, "capture", "c3") != rc.proposal_id("ten_2", A, "capture", "c3")
    assert journal.verify(T, A) == 2 and alerts == []


def test_broken_chain_or_moved_head_stops_the_run():
    journal, approvals = FakeJournal(), FakeApprovals()
    findings = classify(T, A, [fact("c1", "r1", amount=1)], {"r1": "rec_1"},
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
        findings = rc.unknown_outcome_findings(T, A, sorted(answers), answers.get)
        rc.run_job(T, A, "business_operations", findings, now, journal, approvals, lambda *a: alerts.append(a),
                   86_400)
    entries = journal.entries(T, A)
    assert rc.aged_discrepancies(entries[:6], 86_400 + 1, 86_400) == [
        {"key": "op:k2", "result": "unknown_outcome", "since": 0, "age": 86_401}]
    assert rc.aged_discrepancies(entries[:6], 86_400, 86_400) == []
    assert rc.aged_discrepancies(entries, 400_000, 0) == []  # settled on the third run
    assert [a[0] for a in alerts] == ["unknown_outcome", "unknown_outcome"]  # 86_400 is not past the age
    late = []
    rc.run_job(T, A, "business_operations", rc.unknown_outcome_findings(T, A, ["k9"], lambda k: "unknown"), 200_000,
               journal, approvals, lambda *a: late.append(a), 100)
    assert late[-1][0] == "unknown_outcome"  # fresh: no aged alert yet
    rc.run_job(T, A, "business_operations", rc.unknown_outcome_findings(T, A, ["k9"], lambda k: "unknown"), 200_101,
               journal, approvals, lambda *a: late.append(a), 100)
    assert late[-1] == ("aged_discrepancy", {"tenant_id": T, "account": A, "key": "op:k9",
                                             "result": "unknown_outcome", "since": 200_000, "age": 101})


@pytest.mark.parametrize("status,result", [("completed", "settled"), ("not_applied", "settled"),
                                           ("in_progress", "pending"), ("unknown", "unknown_outcome")])
def test_unknown_outcome_status_map(status, result):
    assert rc.unknown_outcome_findings(T, A, ["k"], lambda k: status)[0]["result"] == result


@pytest.mark.parametrize("status", [None, "not_found", "Completed", "done", ConnectionError])
def test_unexpected_reconcile_status_is_a_discrepancy_for_that_key_only(status):  # review M3
    def answer(k):
        if k == "ok":
            return "completed"
        if status is ConnectionError:
            raise ConnectionError
        return status
    got = {f["key"]: f["result"] for f in rc.unknown_outcome_findings(T, A, ["bad", "ok"], answer)}
    assert got == {"op:bad": "unknown_outcome", "op:ok": "settled"}


def test_nightly_isolates_a_failing_job():
    alerts = []

    def boom():
        raise rc.ReconcileError("journal chain broken")
    status = rc.run_nightly([(T, A, "payments", boom), (T, "bank_1", "bank", lambda: 0)],
                            lambda *a: alerts.append(a))
    assert status == {(T, A, "payments"): "failed", (T, "bank_1", "bank"): "ok"}
    assert alerts[0][1]["error"] == "ReconcileError"


def test_failing_alert_channel_does_not_stop_later_jobs():  # review M6
    def boom():
        raise rc.ReconcileError("x")

    def bad_alert(*a):
        raise ConnectionError
    ran = []
    status = rc.run_nightly([(T, A, "payments", boom), (T, "b", "bank", lambda: ran.append(1))], bad_alert)
    assert status == {(T, A, "payments"): "failed_alert_lost", (T, "b", "bank"): "ok"} and ran == [1]


# --- security review fixes (PR #692) --------------------------------------------------------------------------
REC1 = {"rec_1": rc.EngineRecord("rec_1", 1000, "EGP", 0)}


def test_one_engine_record_is_matched_by_one_fact_only():  # H1
    double = classify(T, A, [fact("c1", "r1"), fact("c2", "r1")], {"r1": "rec_1"}, REC1, 10, 0)
    assert [f["result"] for f in double] == ["matched", "mismatch"]
    shared = classify(T, A, [fact("c1", "r1"), fact("c2", "r2")], {"r1": "rec_1", "r2": "rec_1"}, REC1, 10, 0)
    assert [f["result"] for f in shared] == ["matched", "mismatch"]


def test_fact_type_without_a_rule_is_a_mismatch():  # H1
    refund = rc.ProviderFact(T, A, "refund", "re1", "r1", 1000, "EGP", True, 0)
    for mappings, engine in (({"r1": "rec_1"}, REC1), ({}, {})):
        [f] = classify(T, A, [refund], mappings, engine, 10, 0)
        assert f["result"] == "mismatch" and "proposal_id" not in f


def test_run_job_refuses_findings_of_another_tenant_or_a_forged_proposal():  # M1
    findings = classify(T, A, [fact("c3", "r3")], {}, {}, 10_000, 0)
    for args in (("OTHER", A), (T, "acctX")):
        journal, approvals = FakeJournal(), FakeApprovals()
        with pytest.raises(rc.ReconcileError):
            rc.run_job(*args, "payments", findings, 10_000, journal, approvals, lambda *a: None, 0)
        assert journal.rows == {} and approvals.proposals == {}
    forged = [{**findings[0], "proposal_id": rc.proposal_id(T, A, "capture", "other")}]
    with pytest.raises(rc.ReconcileError):
        rc.run_job(T, A, "payments", forged, 10_000, FakeJournal(), FakeApprovals(), lambda *a: None, 0)


def test_mapping_to_missing_record_without_fact_is_a_mismatch():  # M2
    [f] = classify(T, A, [], {"r9": "gone"}, {}, 10, 0)
    assert (f["key"], f["result"]) == ("engine:gone", "mismatch")


@pytest.mark.parametrize("bad", [dict(ccy="EGP\n"), dict(ok="false"), dict(ok=1), dict(amount=-1),
                                 dict(at="0"), dict(at=1.5)])
def test_provider_fields_are_type_checked(bad):  # M4
    with pytest.raises(rc.ReconcileError):
        classify(T, A, [fact("c1", "r1", **bad)], {}, {}, 10, 0)


def test_future_provider_time_is_a_mismatch_not_pending_for_ever():  # M4
    [f] = classify(T, A, [fact("c1", "r1", at=10**12)], {}, {}, 10, 60)
    assert f["result"] == "mismatch"


def test_engine_side_discrepancy_clears_once_the_fact_matches():  # M5
    journal = FakeJournal()
    for now, facts in ((100, []), (200, [fact("c1", "r1")])):
        findings = classify(T, A, facts, {"r1": "rec_1"}, REC1, now, 0)
        rc.run_job(T, A, "payments", findings, now, journal, FakeApprovals(), lambda *a: None, 10**9)
    assert rc.aged_discrepancies(journal.entries(T, A), 10**6, 0) == []


def test_surrogate_in_fact_id_does_not_raise_an_encode_error():  # L1
    [f] = classify(T, A, [fact("c\ud800", "r1")], {}, {}, 10_000, 0)
    assert f["proposal_id"].startswith("prop_")


def test_in_progress_does_not_reset_the_age_clock():  # L2
    entries = [{"key": "op:k", "result": r, "at": t}
               for r, t in (("unknown_outcome", 0), ("pending", 50), ("unknown_outcome", 100))]
    assert rc.aged_discrepancies(entries, 200, 150)[0]["since"] == 0


def test_repeated_event_id_is_refused_and_nothing_commits():  # L3
    store = outbox.ServiceStore("seshna.mappings")
    with store.transaction() as tx:
        tx.emit({"event_id": "ev1"})
    with pytest.raises(ValueError):
        with store.transaction() as tx:
            tx.put("S4", "m1", {})
            tx.emit({"event_id": "ev1", "other": 1})
    assert store.records == {} and len(store.outbox) == 1


def test_fact_with_no_chosen_writer_cannot_be_written():  # L5
    for system in ("unassigned", "employee_master", "hrms"):
        with pytest.raises(owners.NotOwner):
            owners.check_write("H1", system)


# --- security re-check fixes (PR #692, head 86a0203d) ---------------------------------------------------------
def test_second_capture_in_a_later_window_stays_a_mismatch():  # R1
    journal = FakeJournal()
    for now, facts in ((100, [fact("c1", "r1")]), (200, [fact("c2", "r1")]), (300, [fact("c2", "r1")])):
        claims = rc.claims_from_journal(journal.entries(T, A))
        findings = rc.classify(T, A, facts, {"r1": "rec_1"}, REC1, now, 0, claims)
        rc.run_job(T, A, "payments", findings, now, journal, FakeApprovals(), lambda *a: None, 10**9)
    results = [(e["key"], e["result"]) for e in journal.entries(T, A)]
    assert results == [("capture:c1", "matched"), ("capture:c2", "mismatch"), ("capture:c2", "mismatch")]
    assert [a["key"] for a in rc.aged_discrepancies(journal.entries(T, A), 10**6, 0)] == ["capture:c2"]
    # the claimed record is not reported missing at the provider in a window without its capture
    assert classify(T, A, [], {"r1": "rec_1"}, REC1, 10**6, 0, claims={"rec_1": "capture:c1"}) == []


def test_failed_capture_refund_or_repeat_does_not_take_the_record():  # R2
    failed = fact("c0", "r1", ok=False)
    refund = rc.ProviderFact(T, A, "refund", "re1", "r1", 1000, "EGP", True, 0)
    for first in (failed, refund):
        got = {f["key"]: f["result"]
               for f in classify(T, A, [first, fact("c1", "r1")], {"r1": "rec_1"}, REC1, 10, 0)}
        assert got["capture:c1"] == "matched"
    twice = classify(T, A, [fact("c1", "r1"), fact("c1", "r1")], {"r1": "rec_1"}, REC1, 10, 0)
    assert [f["result"] for f in twice] == ["matched"]
    changed = classify(T, A, [fact("c1", "r1"), fact("c1", "r1", amount=5)], {"r1": "rec_1"}, REC1, 10, 0)
    assert [f["result"] for f in changed] == ["matched", "mismatch"]


def test_one_bad_fact_or_record_does_not_stop_the_run():  # R3
    got = classify(T, A, [fact("c0", ""), fact("c1", "r1")], {"r1": "rec_1", "r2": "rec_2"},
                   {**REC1, "rec_2": rc.EngineRecord("rec_2", -5, "EGP", 0)}, 10, 0)
    assert {f["key"]: f["result"] for f in got} == {"capture:c0": "mismatch", "capture:c1": "matched",
                                                     "engine:rec_2": "mismatch"}
    bad = classify(T, A, [fact("c1", "r1")], {"r1": "rec_1"}, {"rec_1": rc.EngineRecord("rec_1", -1, "EGP", 0)},
                   10, 0)
    assert bad[0]["result"] == "mismatch"
